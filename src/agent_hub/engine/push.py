"""Web push notifications (approval cards, finished runs, reminders) for browsers and the iPhone web app
(installed to the home screen, iOS 16.4+).

* VAPID keys (P-256) are generated on first run and stay on this engine (``engine/vapid.pem``, mode 600).
* Subscriptions are stored per paired device; payloads are encrypted for the subscriber (RFC 8291, aes128gcm)
  so the push service cannot read them. A push service answering 404 / 410 removes the subscription.
* Needs the ``cryptography`` package; without it push is reported as unavailable (nothing else changes).
"""
from __future__ import annotations

import base64
import json
import os
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ..agents.security import atomic_json, private_dir

CONTACT = 'https://github.com/maxlpld/Mona'     # the product page (VAPID "sub"); never a personal address


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def b64u_decode(text: str) -> bytes:
    text = str(text)
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def available() -> bool:
    try:
        import cryptography  # noqa: F401
        return True
    except ImportError:
        return False


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    import hashlib
    import hmac
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    out, block, counter = b'', b'', 1
    while len(out) < length:
        block = hmac.new(prk, block + info + bytes([counter]), hashlib.sha256).digest()
        out += block
        counter += 1
    return out[:length]


def encrypt(payload: bytes, p256dh: str, auth: str, salt: bytes | None = None, private_key=None) -> bytes:
    """aes128gcm content encoding for one push message (RFC 8188 + RFC 8291)."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives import serialization
    ua_public = b64u_decode(p256dh)
    auth_secret = b64u_decode(auth)
    private_key = private_key or ec.generate_private_key(ec.SECP256R1())
    as_public = private_key.public_key().public_bytes(serialization.Encoding.X962,
                                                      serialization.PublicFormat.UncompressedPoint)
    peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    shared = private_key.exchange(ec.ECDH(), peer)
    ikm = _hkdf(auth_secret, shared, b'WebPush: info\x00' + ua_public + as_public, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b'Content-Encoding: aes128gcm\x00', 16)
    nonce = _hkdf(salt, ikm, b'Content-Encoding: nonce\x00', 12)
    body = AESGCM(cek).encrypt(nonce, payload + b'\x02', None)
    return salt + struct.pack('!I', 4096) + bytes([len(as_public)]) + as_public + body


class Push:
    def __init__(self, folder: Path):
        self.folder = private_dir(Path(folder))
        self.key_file = self.folder / 'vapid.pem'
        self.subs_file = self.folder / 'push.json'
        self._lock = threading.Lock()
        self._key = None
        self.sent: list[dict] = []                      # last results (for the settings page and tests)

    # ---- keys
    def key(self):
        if self._key is None:
            from cryptography.hazmat.primitives.asymmetric import ec
            from cryptography.hazmat.primitives import serialization
            if self.key_file.is_file():
                self._key = serialization.load_pem_private_key(self.key_file.read_bytes(), None)
            else:
                self._key = ec.generate_private_key(ec.SECP256R1())
                pem = self._key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                              serialization.NoEncryption())
                fd = os.open(self.key_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, 'wb') as f:
                    f.write(pem)
        return self._key

    def public_key(self) -> str:
        from cryptography.hazmat.primitives import serialization
        return b64u(self.key().public_key().public_bytes(serialization.Encoding.X962,
                                                         serialization.PublicFormat.UncompressedPoint))

    def vapid_header(self, endpoint: str, now: float | None = None) -> str:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
        parts = urllib.parse.urlsplit(endpoint)
        claims = {'aud': f'{parts.scheme}://{parts.netloc}', 'exp': int((now or time.time()) + 12 * 3600),
                  'sub': CONTACT}
        signing = b64u(json.dumps({'typ': 'JWT', 'alg': 'ES256'}).encode()) + '.' + b64u(json.dumps(claims).encode())
        r, s = decode_dss_signature(self.key().sign(signing.encode('ascii'), ec.ECDSA(hashes.SHA256())))
        token = signing + '.' + b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))
        return f'vapid t={token}, k={self.public_key()}'

    # ---- subscriptions
    def _subs(self) -> list[dict]:
        try:
            return json.loads(self.subs_file.read_text(encoding='utf8')).get('subscriptions', [])
        except (OSError, ValueError):
            return []

    def subscribe(self, device: str, subscription: dict, kinds=None) -> dict:
        endpoint = str(subscription.get('endpoint', ''))
        keys = subscription.get('keys') or {}
        if not endpoint.startswith('https://') or not keys.get('p256dh') or not keys.get('auth'):
            raise ValueError('not a push subscription')
        entry = {'device': device, 'endpoint': endpoint, 'keys': {'p256dh': keys['p256dh'], 'auth': keys['auth']},
                 'kinds': list(kinds or ['approval', 'run_finished', 'reminder', 'meeting']), 'created': time.time()}
        with self._lock:
            subs = [s for s in self._subs() if s['endpoint'] != endpoint]
            atomic_json(self.subs_file, {'subscriptions': subs + [entry]})
        return {k: v for k, v in entry.items() if k != 'keys'}

    def unsubscribe(self, device: str = '', endpoint: str = '') -> int:
        with self._lock:
            subs = self._subs()
            keep = [s for s in subs if not ((device and s['device'] == device) or (endpoint and s['endpoint'] == endpoint))]
            atomic_json(self.subs_file, {'subscriptions': keep})
            return len(subs) - len(keep)

    def devices(self) -> list[str]:
        return sorted({s['device'] for s in self._subs()})

    # ---- sending
    def send(self, kind: str, title: str, text: str, data: dict | None = None, opener=None) -> int:
        """Send to every subscription that wants ``kind``; returns how many were accepted."""
        payload = json.dumps({'kind': kind, 'title': title[:120], 'body': text[:300], 'data': data or {}}).encode()
        accepted = 0
        opener = opener or urllib.request.urlopen
        for sub in self._subs():
            wanted = sub.get('kinds', [])
            if kind not in wanted and not (kind == 'meeting' and 'reminder' in wanted):
                continue                                  # older subscriptions: meetings come with reminders
            body = encrypt(payload, sub['keys']['p256dh'], sub['keys']['auth'])
            req = urllib.request.Request(sub['endpoint'], data=body, method='POST', headers={
                'Authorization': self.vapid_header(sub['endpoint']), 'Content-Encoding': 'aes128gcm',
                'Content-Type': 'application/octet-stream', 'TTL': '86400',
                'Urgency': 'high' if kind in ('approval', 'meeting') else 'normal'})
            from .. import privacy
            privacy.record_url('Notifications', sub['endpoint'], 'a notification to your phone (encrypted: the push '
                               'service sees only its time and size)')
            try:
                with opener(req, timeout=15) as resp:
                    status = getattr(resp, 'status', 201)
            except urllib.error.HTTPError as exc:
                status = exc.code
            except (OSError, ValueError):
                status = 0
            self.sent = (self.sent + [{'kind': kind, 'status': status, 'time': time.time()}])[-20:]
            if status in (404, 410):
                self.unsubscribe(endpoint=sub['endpoint'])
            elif 200 <= status < 300:
                accepted += 1
        return accepted
