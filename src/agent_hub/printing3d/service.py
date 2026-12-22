"""The user's printers for the engine: several on the network and several accounts, their live status, actions, sliced
files and prints. Nothing here starts by itself: a print starts from a click, or from Mona after the user's yes."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from . import cloud, link, protocol, slicer
from .mqtt import Client, MqttError, explain

ACTIVE = ('printing', 'preparing', 'paused')


class PrinterError(RuntimeError):
    def __init__(self, message, needs_developer_mode=False):
        super().__init__(message)
        self.needs_developer_mode = needs_developer_mode


DEV_MODE = ('The printer only takes commands from its maker’s own apps right now. To let Mona control it, on the printer’s screen '
            'open Settings (or the network page), turn on “LAN only mode”, then “Developer mode”, and connect it here with its '
            'address and access code. Watching it works without this.')


def later(seconds, fn, *args):
    t = threading.Timer(seconds, fn, args=args)
    t.daemon = True                                      # never keeps a closing program alive
    t.start()


def _store():
    from ..agents.security import CredentialStore
    return CredentialStore()


class Service:
    def __init__(self, root: Path, publish=None, notify=None, conf=None):
        self.root = Path(root) / 'printing'
        self.file = self.root / 'printers.json'
        self.publish = publish or (lambda *a, **k: None)
        self.notify = notify or (lambda *a, **k: None)
        self.conf = conf or (lambda: {})
        self.lock = threading.RLock()
        self.links: dict[str, Client] = {}                 # one per printer on the network, one per account
        self.said: dict[str, dict] = {}                    # serial → everything the printer said, merged
        self.heard: dict[str, float] = {}
        self.waiting: dict[str, dict] = {}                 # number of a command → its reply
        self.reply = threading.Condition()
        self.cameras: dict[str, link.Camera] = {}
        self.seen_state: dict[str, str] = {}
        self.published: dict[str, float] = {}
        self.slices: dict[str, dict] = {}
        self.install = None
        self.helpers: dict[str, dict] = {}                 # devices (the desktop app) that can slice for this engine
        self.number = int(time.time()) % 100000
        self.started = False
        self.ports = {'mqtt': 8883, 'ftps': 990, 'camera': 0}    # changed by the tests only
        self.data = {'printers': [], 'accounts': []}
        try:
            self.data.update(json.loads(self.file.read_text(encoding='utf8')))
        except (OSError, ValueError):
            pass
        self._load_slices()

    # ================================================================ life
    def start(self):
        """Connect to everything (at the first use, or at the start of the engine when there are printers)."""
        with self.lock:
            if self.started:
                return
            self.started = True
            for p in self.data['printers']:
                if p['via'] == 'lan':
                    self._connect_lan(p)
            for a in self.data['accounts']:
                self._connect_account(a)

    def stop(self):
        with self.lock:
            for c in self.links.values():
                c.stop()
            self.links.clear()
            self.started = False

    def _save(self):
        from ..agents.security import atomic_json
        atomic_json(self.file, self.data)
        self.publish('printers.changed')

    def _connect_lan(self, p: dict):
        old = self.links.pop(p['id'], None)
        if old:
            old.stop()

        def check(der, p=p):
            seen = link.fingerprint(der)
            if not p.get('pin'):
                p['pin'] = seen
                self._save()
            elif p['pin'] != seen:
                raise MqttError('the printer at this address is not the one you connected before (or its certificate changed): connect it again')
        c = Client(p['host'], self.ports['mqtt'], link.USER, self._code(p), [f"device/{p['serial']}/report"], self._message,
                   lambda ok, why, p=p: self._state(p['serial'], ok), link.context(), p['serial'], check)
        self.links[p['id']] = c
        c.start()

    def _connect_account(self, a: dict):
        old = self.links.pop('account:' + a['id'], None)
        if old:
            old.stop()
        serials = [p['serial'] for p in self.data['printers'] if p['via'] == 'cloud' and p.get('account') == a['id']]
        token = _store().get('printer-account-' + a['id'])
        if not serials or not token:
            return
        import ssl
        c = Client(cloud.MQTT[a.get('region', 'global')], 8883, 'u_' + a['uid'], token, [f'device/{s}/report' for s in serials], self._message,
                   lambda ok, why, ss=serials: [self._state(s, ok) for s in ss], ssl.create_default_context())
        self.links['account:' + a['id']] = c
        c.start()

    def _state(self, serial: str, ok: bool):
        if ok:
            later(0.3, self._refresh, serial)
        p = self._by_serial(serial)
        if p:
            self.publish('printer.changed', printer=p['id'])

    def _refresh(self, serial: str):
        p = self._by_serial(serial)
        if p:
            try:
                self._publish_command(p, protocol.command('refresh'))
            except (OSError, PrinterError):
                pass

    # ================================================================ messages from printers
    def _by_serial(self, serial: str) -> dict | None:
        return next((p for p in self.data['printers'] if p['serial'] == serial), None)

    def _message(self, topic: str, payload: bytes):
        m = re.fullmatch(r'device/([^/]+)/report', topic)
        if not m:
            return
        serial = m.group(1)
        data = json.loads(payload)
        if not isinstance(data, dict):
            return
        self.heard[serial] = time.time()
        for part in data.values():
            if isinstance(part, dict) and str(part.get('sequence_id', '')) in self.waiting and part.get('command') not in ('push_status', None):
                with self.reply:
                    self.waiting[str(part['sequence_id'])] = part
                    self.reply.notify_all()
        said = data.get('print')
        if not isinstance(said, dict) or said.get('command') not in ('push_status', None):
            return
        with self.lock:
            self.said[serial] = protocol.merge(self.said.get(serial, {}), said)
        p = self._by_serial(serial)
        if p is None:
            return
        self._watch(p)
        now = time.time()
        if now - self.published.get(serial, 0) > 1.5:                    # printers talk every second: at most that often
            self.published[serial] = now
            self.publish('printer.changed', printer=p['id'])

    def _watch(self, p: dict):
        s = protocol.status(self.said.get(p['serial'], {}))
        before, now = self.seen_state.get(p['id']), s['state']
        self.seen_state[p['id']] = now
        if before in (None, now, 'unknown'):
            return
        if before in ACTIVE and now == 'finished':
            self.notify('print', f"{p['name']}: print finished", s['job'] or '', printer=p['id'])
        elif before in ACTIVE and now == 'failed':
            self.notify('print', f"{p['name']}: print stopped", s['job'] + (f" (error {s['error']})" if s['error'] else ''), printer=p['id'])
        elif now == 'paused':
            self.notify('print', f"{p['name']} is paused", s['stage'] or s['job'], printer=p['id'])

    # ================================================================ the list
    def printer(self, pid: str) -> dict:
        for p in self.data['printers']:
            if p['id'] == pid or p['name'].lower() == str(pid).lower() or p['serial'] == pid:
                return p
        raise KeyError('no such printer')

    def _link(self, p: dict) -> Client | None:
        return self.links.get(p['id'] if p['via'] == 'lan' else 'account:' + str(p.get('account')))

    def _code(self, p: dict) -> str:
        return _store().get('printer-' + p['id'])

    def public(self, p: dict) -> dict:
        c = self._link(p)
        raw = self.said.get(p['serial'], {})
        info = protocol.model_info(p.get('model', ''))
        s = protocol.status(raw)
        fresh = time.time() - self.heard.get(p['serial'], 0) < 90
        online = bool(c and c.connected and (fresh or p['via'] == 'lan') and raw)
        why = '' if online else (c.reason if c and c.reason else 'connecting…' if c else 'signed out' if p['via'] == 'cloud' else 'not connected')
        if c and c.connected and not raw:
            why = 'waiting for its first status' if p['via'] == 'lan' else 'switched off, or not on the internet'
        # Commands work on the network when the printer accepts them (older firmware, or its developer mode)
        control = online and not (s['needs_developer_mode'] or p.get('refuses'))
        return {'id': p['id'], 'name': p['name'], 'model': info['name'], 'model_code': p.get('model', ''), 'serial': p['serial'], 'via': p['via'], 'host': p.get('host', ''),
                'account': next((a['email'] for a in self.data['accounts'] if a['id'] == p.get('account')), ''), 'online': online, 'why': why,
                'camera': bool(p['via'] == 'lan' and info['camera']), 'nozzles': info['nozzles'], 'control': control, 'can_start': bool(control and p['via'] == 'lan'),
                'help': '' if control or not online else DEV_MODE, 'nozzle': p.get('nozzle') or s['nozzle_diameter'] or '0.4', **{'status': s}}

    def list(self) -> dict:
        self.start()
        return {'printers': [self.public(p) for p in self.data['printers']],
                'accounts': [{'id': a['id'], 'email': a['email'], 'region': a.get('region', 'global'), 'problem': (self.links.get('account:' + a['id']).reason if self.links.get('account:' + a['id']) else '')}
                             for a in self.data['accounts']],
                'models': [{'code': c, 'name': m[0]} for c, m in protocol.MODELS.items() if c not in ('O1C2',)], 'slicer': self.slicer_state()}

    # ---- adding
    def add_lan(self, host: str, code: str, serial: str = '', name: str = '', model: str = '') -> dict:
        host, code, serial = str(host).strip(), str(code).strip(), str(serial).strip().upper()
        if not re.fullmatch(r'[A-Za-z0-9.\-:]{3,120}', host):
            raise ValueError('give the address of the printer, as its network page shows it')
        if not re.fullmatch(r'[A-Za-z0-9]{4,16}', code):
            raise ValueError('the access code is the short code on the printer’s network page')
        serial = serial or self._serial_at(host)
        if not re.fullmatch(r'[0-9A-Z]{8,24}', serial):
            raise ValueError('give the serial number too (on the printer’s screen, or on the sticker at its back)')
        model = protocol.model_of(model, model, serial)
        # tried before it is kept
        got = threading.Event()
        first = {}

        def heard(topic, payload):
            try:
                first.update((json.loads(payload).get('print') or {}))
            except (ValueError, AttributeError):
                pass
            got.set()
        pin = []
        test = Client(host, self.ports['mqtt'], link.USER, code, [f'device/{serial}/report'], heard, None, link.context(), serial, lambda der: pin.append(link.fingerprint(der)))
        test.start()
        try:
            end = time.monotonic() + 14
            while time.monotonic() < end and not test.connected and not test.reason:
                time.sleep(0.05)
            if not test.connected:
                raise PrinterError(f'could not connect to {host}: ' + (test.reason or 'no answer'))
            test.publish(f'device/{serial}/request', json.dumps({'pushing': {'sequence_id': '0', 'command': 'pushall', 'version': 1, 'push_target': 1}}))
            if not got.wait(8):
                raise PrinterError('the printer answered, but not under this serial number: check it')
        finally:
            test.stop()
        with self.lock:
            p = self._by_serial(serial)
            if p is None:
                p = {'id': 'p' + uuid.uuid4().hex[:8], 'serial': serial, 'name': name or protocol.model_info(model)['name']}
                self.data['printers'].append(p)
            elif name:
                p['name'] = name
            p.update(via='lan', host=host, pin=pin[-1] if pin else '', model=model or p.get('model', ''))
            p.pop('refuses', None)
            _store().put('printer-' + p['id'], code)
            self.cameras.pop(p['id'], None)
            if first:
                self.said[serial] = protocol.merge(self.said.get(serial, {}), first)
                self.heard[serial] = time.time()
            self.started = True
            self._connect_lan(p)
            self._save()
        end = time.monotonic() + 6
        while time.monotonic() < end and not self.public(p)['online']:
            time.sleep(0.05)
        return self.public(p)

    def _serial_at(self, host: str) -> str:
        """The printer's own certificate carries its serial number."""
        import socket
        try:
            from cryptography import x509
            from cryptography.x509.oid import NameOID
            with socket.create_connection((host, self.ports['mqtt']), timeout=8) as raw, link.context().wrap_socket(raw, server_hostname=host) as s:
                cert = x509.load_der_x509_certificate(s.getpeercert(True))
            cn = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
            return str(cn[0].value).strip().upper() if cn else ''
        except OSError as exc:
            raise PrinterError(f'could not connect to {host}: {explain(exc)}') from exc
        except Exception:
            return ''

    def update(self, pid: str, fields: dict) -> dict:
        p = self.printer(pid)
        if str(fields.get('name') or '').strip():
            p['name'] = str(fields['name']).strip()[:60]
        if fields.get('model') in protocol.MODELS:
            p['model'] = fields['model']
        if str(fields.get('nozzle') or '') in ('0.2', '0.4', '0.6', '0.8'):
            p['nozzle'] = str(fields['nozzle'])
        self._save()
        return self.public(p)

    def remove(self, pid: str):
        with self.lock:
            p = self.printer(pid)
            self.data['printers'].remove(p)
            c = self.links.pop(p['id'], None)
            if c:
                c.stop()
            _store().clear('printer-' + p['id'])
            self.said.pop(p['serial'], None)
            for a in self.data['accounts']:
                if a['id'] == p.get('account'):
                    self._connect_account(a)
            self._save()

    # ---- accounts
    def account_code(self, email: str, region: str = 'global'):
        email = str(email).strip()
        if '@' not in email or region not in cloud.API:
            raise ValueError('give the e-mail address of the account')
        cloud.send_code(region, email)

    def account_add(self, email: str, code: str = '', token: str = '', region: str = 'global') -> dict:
        email = str(email).strip()
        if region not in cloud.API:
            raise ValueError('unknown region')
        token = str(token or '').strip() or cloud.login(region, email, str(code).strip())
        uid = cloud.user_id(region, token)
        with self.lock:
            a = next((x for x in self.data['accounts'] if x['uid'] == uid), None)
            if a is None:
                a = {'id': 'a' + uuid.uuid4().hex[:8], 'uid': uid}
                self.data['accounts'].append(a)
            a.update(email=email or 'Account ' + uid, region=region)
            _store().put('printer-account-' + a['id'], token)
        return {'account': a['id'], 'added': self.account_sync(a['id'])}

    def account_sync(self, aid: str) -> int:
        """Take over the printers of the account (those already connected on the network stay so)."""
        a = next((x for x in self.data['accounts'] if x['id'] == aid), None)
        if a is None:
            raise KeyError('no such account')
        found = cloud.printers(a.get('region', 'global'), _store().get('printer-account-' + aid))
        added = 0
        with self.lock:
            for d in found:
                p = self._by_serial(d['serial'])
                if p is None:
                    p = {'id': 'p' + uuid.uuid4().hex[:8], 'serial': d['serial'], 'name': d['name'], 'via': 'cloud',
                         'model': protocol.model_of(d['model_code'], d['model_name'], d['serial'])}
                    self.data['printers'].append(p)
                    added += 1
                p['account'] = aid
            keep = {d['serial'] for d in found}
            self.data['printers'] = [p for p in self.data['printers'] if not (p['via'] == 'cloud' and p.get('account') == aid and p['serial'] not in keep)]
            self.started = True
            self._connect_account(a)
            self._save()
        return added

    def account_remove(self, aid: str):
        with self.lock:
            c = self.links.pop('account:' + aid, None)
            if c:
                c.stop()
            _store().clear('printer-account-' + aid)
            self.data['accounts'] = [a for a in self.data['accounts'] if a['id'] != aid]
            self.data['printers'] = [p for p in self.data['printers'] if not (p['via'] == 'cloud' and p.get('account') == aid)]
            for p in self.data['printers']:
                if p.get('account') == aid:
                    p.pop('account')
            self._save()

    def discover(self, seconds: float = 6) -> list[dict]:
        try:
            found = link.discover(seconds)
        except OSError:
            found = []
        have = {p['serial'] for p in self.data['printers'] if p['via'] == 'lan'}
        return [dict(d, model=protocol.model_info(protocol.model_of(d['model_code'], '', d['serial']))['name'], connected=d['serial'] in have) for d in found]

    # ================================================================ actions
    def _publish_command(self, p: dict, message: dict) -> str:
        c = self._link(p)
        if c is None or not c.connected:
            raise PrinterError(f"{p['name']} is not connected" + (f': {c.reason}' if c and c.reason else ''))
        self.number += 1
        seq = str(self.number)
        for part in message.values():
            part['sequence_id'] = seq
        c.publish(f"device/{p['serial']}/request", json.dumps(message))
        return seq

    def _command(self, p: dict, message: dict, wait: float = 6.0) -> dict:
        """Send a command and read the printer's reply: {confirmed}; a refusal raises PrinterError."""
        self.number += 1
        seq = str(self.number)
        self.waiting[seq] = {}
        c = self._link(p)
        try:
            if c is None or not c.connected:
                raise PrinterError(f"{p['name']} is not connected" + (f': {c.reason}' if c and c.reason else ''))
            for part in message.values():
                part['sequence_id'] = seq
            c.publish(f"device/{p['serial']}/request", json.dumps(message))
            end = time.monotonic() + wait
            with self.reply:
                while not self.waiting[seq] and time.monotonic() < end:
                    self.reply.wait(end - time.monotonic())
            answer = self.waiting[seq]
        finally:
            self.waiting.pop(seq, None)
        if not answer:
            return {'confirmed': False}
        no = protocol.refusal(answer)
        if no:
            if no['needs_developer_mode']:
                p['refuses'] = True
                raise PrinterError(DEV_MODE, True)
            raise PrinterError(f"{p['name']} refused: {no['reason']}")
        p.pop('refuses', None)
        return {'confirmed': True}

    def act(self, pid: str, kind: str, value=None) -> dict:
        p = self.printer(pid)
        if kind == 'refresh':
            self._publish_command(p, protocol.command('refresh'))
            return {'confirmed': False}
        s = protocol.status(self.said.get(p['serial'], {}))
        if kind == 'pause' and s['state'] not in ('printing', 'preparing'):
            raise PrinterError(f"{p['name']} is not printing")
        if kind == 'resume' and s['state'] != 'paused':
            raise PrinterError(f"{p['name']} is not paused")
        if kind == 'stop' and s['state'] not in ACTIVE:
            raise PrinterError(f"{p['name']} is not printing")
        return self._command(p, protocol.command(kind, value))

    def camera(self, pid: str, after: float = 0.0, wait: float = 8.0) -> bytes:
        p = self.printer(pid)
        kind = protocol.model_info(p.get('model', ''))['camera']
        if p['via'] != 'lan':
            raise PrinterError('the camera only works when the printer is connected on your network (its address and access code)')
        if not kind:
            raise PrinterError('choose the model of this printer first (Set up)')
        cam = self.cameras.get(p['id'])
        if cam is None or cam.host != p['host']:
            cam = self.cameras[p['id']] = link.Camera(p['host'], self._code(p), kind, '', self.ports['camera'])
        try:
            return cam.frame(wait, after)
        except OSError as exc:
            raise PrinterError('Camera: ' + str(exc)) from exc

    # ================================================================ slicing
    def slicer_root(self) -> Path:
        return self.root / 'slicer'

    def find_slicer(self) -> dict | None:
        key = (str(self.conf().get('slicer_path') or ''), (self.slicer_root() / 'squashfs-root').is_dir(), self.install.state if self.install else '')
        cached = getattr(self, '_slicer', None)
        if cached is None or cached[0] != key or time.time() - cached[2] > 120:
            self._slicer = cached = (key, slicer.find(self.slicer_root(), key[0]), time.time())
        return cached[1]

    def slicer_state(self) -> dict:
        s = self.find_slicer()
        helper = next((h for h in self.helpers.values() if time.time() - h['at'] < 150), None)
        out = {'ready': bool(s or helper), 'name': s['name'] if s else helper['slicer'] if helper else '', 'where': 'here' if s else helper['name'] if helper else '',
               'installing': self.install.public() if self.install else None, 'appimages': [] if s else slicer.appimages(), 'missing': [], 'packages': [], 'cannot': '', 'size': 137}
        if s and s['command'][0].endswith('AppRun'):
            if not hasattr(self, '_missing') or self._missing[0] != s['path'] or time.time() - self._missing[2] > 60:
                self._missing = (s['path'], slicer.missing_libraries(s['path']), time.time())
            out['missing'] = self._missing[1]
            out['packages'] = slicer.packages_for(self._missing[1])
        if not s:
            out['cannot'] = slicer.cannot_run()
        return out

    def slicer_install(self, source: str = '') -> dict:
        if self.install is None or self.install.state != 'running':
            if source and source not in slicer.appimages():
                raise ValueError('choose one of the files that were found')
            self.install = slicer.Install(self.slicer_root(), source)
            self._slicer = None
        return self.install.public()

    def _load_slices(self):
        for f in sorted((self.root / 'jobs').glob('*/slice.json')):
            try:
                d = json.loads(f.read_text(encoding='utf8'))
                if d.get('state') in ('running', 'waiting'):
                    d.update(state='failed', error='the engine was restarted while it sliced')
                self.slices[d['id']] = d
            except (OSError, ValueError, KeyError):
                pass

    def _save_slice(self, d: dict):
        folder = self.root / 'jobs' / d['id']
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'slice.json').write_text(json.dumps(d), encoding='utf8')
        self.publish('slice.changed', slice=self.slice_public(d))

    def slice_public(self, d: dict) -> dict:
        return {k: v for k, v in d.items() if k not in ('job', 'file')} | {'options': {k: v for k, v in (d.get('job') or {}).items() if k in (
            'quality', 'infill', 'supports', 'brim', 'walls', 'plate', 'copies', 'orient', 'nozzle')}}

    def slice(self, title: str, parts: list[dict], printer: dict, options: dict, filaments: list[dict], min_z: float = 0, picture: bytes = b'', source: dict | None = None) -> dict:
        """Slice in the background; returns the slice at once (state 'running'), 'slice.changed' says when it is done.
        ``parts``: [{file, filament}] (one .stl per colour)."""
        if not parts:
            raise ValueError('there is no shape to print yet')
        info = protocol.model_info(printer.get('model', ''))
        if not printer.get('model'):
            raise PrinterError('choose the model of this printer first (Set up)')
        if info['nozzles'] > 1:
            raise PrinterError(f"{info['name']} has several nozzles: which filament goes to which nozzle is decided in its own slicer. Export the model as "
                               '3MF, slice it there, and send the sliced file from Mona or from there')
        here = self.find_slicer()
        helper = None if here else next((k for k, h in self.helpers.items() if time.time() - h['at'] < 150), None)
        if not here and not helper:
            raise PrinterError('no slicer on this computer yet: install it on the Printers page (one click)')
        sid = 's' + uuid.uuid4().hex[:10]
        folder = self.root / 'jobs' / sid
        (folder / 'parts').mkdir(parents=True)
        kept = []
        for i, x in enumerate(parts):
            target = folder / 'parts' / f'{i + 1}.stl'
            shutil.copy2(x['file'], target)
            kept.append({'file': str(target), 'filament': int(x['filament'])})
        job = {k: options.get(k) for k in ('quality', 'infill', 'infill_pattern', 'supports', 'support_plate_only', 'brim', 'walls', 'plate', 'copies', 'orient') if options.get(k) is not None}
        job.update(title=title, printer=info['name'], nozzle=str(options.get('nozzle') or printer.get('nozzle') or protocol.status(self.said.get(printer['serial'], {}))['nozzle_diameter'] or '0.4'),
                   filaments=filaments, parts=kept, min_z=min_z)
        d = {'id': sid, 'title': title, 'created': time.time(), 'state': 'running', 'error': '', 'model': printer.get('model', ''), 'model_name': info['name'], 'printer': printer['id'],
             'filaments': filaments, 'job': job, 'source': source or {}, 'made_here': True}
        self.slices[sid] = d
        if picture:
            (folder / 'picture.png').write_bytes(picture)
        self._trim()
        if here:
            self._save_slice(d)
            threading.Thread(target=self._slice_here, args=(d, here, folder), daemon=True, name='slice').start()
        else:
            d.update(state='waiting', device=helper)
            self._save_slice(d)
            self.publish('slice.ask', slice=sid, device=helper)
            later(1500, self._slice_expired, d)
        return self.slice_public(d)

    def _slice_expired(self, d):
        if d['state'] == 'waiting':
            d.update(state='failed', error='the desktop app did not answer')
            self._save_slice(d)

    def _slice_here(self, d: dict, tool: dict, folder: Path):
        d['_holder'] = holder = {}
        try:
            info = slicer.run(tool, d['job'], folder, holder=holder)
            self._sliced(d, info, folder)
        except Exception as exc:
            d.pop('_holder', None)
            d.update(state='failed', error=str(exc)[:600])
            self._save_slice(d)

    def _sliced(self, d: dict, info: dict, folder: Path):
        final = folder / 'print.gcode.3mf'
        shutil.move(info['file'], final)
        shutil.rmtree(folder / 'out', ignore_errors=True)
        shutil.rmtree(folder / 'in', ignore_errors=True)
        try:
            slicer.add_picture(final, (folder / 'picture.png').read_bytes())
        except OSError:
            pass
        d.pop('_holder', None)
        d.update(state='done', file=str(final), size=final.stat().st_size, result={k: v for k, v in info.items() if k != 'file'})
        self._save_slice(d)

    def slice_bundle(self, sid: str) -> dict:
        """For the device that slices for this engine: the job and its parts (base64)."""
        import base64
        d = self.get_slice(sid)
        return {'job': d['job'], 'parts': [base64.b64encode(Path(x['file']).read_bytes()).decode() for x in d['job']['parts']]}

    def slice_result(self, sid: str, data: bytes = b'', error: str = ''):
        d = self.get_slice(sid)
        if d['state'] != 'waiting':
            return
        folder = self.root / 'jobs' / sid
        try:
            if error:
                raise slicer.SliceError(error)
            f = folder / 'received.3mf'
            f.write_bytes(data)
            self._sliced(d, dict(slicer.describe(f), file=str(f)), folder)
        except (slicer.SliceError, OSError) as exc:
            d.update(state='failed', error=str(exc)[:600])
            self._save_slice(d)

    def add_sliced(self, name: str, data: bytes) -> dict:
        """A file sliced elsewhere (.gcode.3mf): kept like Mona's own, ready to send."""
        sid = 's' + uuid.uuid4().hex[:10]
        folder = self.root / 'jobs' / sid
        folder.mkdir(parents=True)
        f = folder / 'print.gcode.3mf'
        f.write_bytes(data)
        try:
            info = slicer.describe(f)
        except slicer.SliceError:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        d = {'id': sid, 'title': re.sub(r'(\.gcode)?\.3mf$', '', name, flags=re.I) or 'Print', 'created': time.time(), 'state': 'done', 'error': '', 'model': protocol.model_of(info.get('printer_code', '')),
             'model_name': protocol.model_info(protocol.model_of(info.get('printer_code', '')))['name'], 'printer': '', 'filaments': [{'type': x['type'], 'color': x['color'], 'profile': x['profile'], 'id': x['id']} for x in info['filaments']],
             'file': str(f), 'size': len(data), 'result': info, 'job': {}, 'source': {}, 'made_here': False}
        self.slices[sid] = d
        self._save_slice(d)
        return self.slice_public(d)

    def get_slice(self, sid: str) -> dict:
        d = self.slices.get(str(sid))
        if d is None:
            raise KeyError('no such print file')
        return d

    def slice_list(self) -> list[dict]:
        return [self.slice_public(d) for d in sorted(self.slices.values(), key=lambda d: -d['created'])]

    def slice_remove(self, sid: str):
        d = self.get_slice(sid)
        h = d.get('_holder')
        if h and h.get('proc'):
            h['stop'] = True
            h['proc'].kill()
        self.slices.pop(sid, None)
        shutil.rmtree(self.root / 'jobs' / sid, ignore_errors=True)
        self.publish('slice.changed', removed=sid)

    def picture(self, sid: str) -> bytes:
        d = self.get_slice(sid)
        own = self.root / 'jobs' / sid / 'picture.png'
        if own.is_file():
            return own.read_bytes()
        return slicer.thumbnail(d['file']) if d.get('file') else b''

    def _trim(self, keep: int = 40):
        done = sorted((d for d in self.slices.values() if d['state'] in ('done', 'failed')), key=lambda d: d['created'])
        for d in done[:-keep]:
            self.slices.pop(d['id'], None)
            shutil.rmtree(self.root / 'jobs' / d['id'], ignore_errors=True)

    # ================================================================ filaments and starting
    def match(self, pid: str, wanted: list[dict]) -> list[dict]:
        """For each wanted colour, the loaded slot that suits it best: same material, nearest colour."""
        p = self.printer(pid)
        loaded = [f for f in protocol.status(self.said.get(p['serial'], {}))['filaments'] if not f['empty']]
        out = []
        for w in wanted:
            kind = str(w.get('type') or '').upper()
            same = [f for f in loaded if not kind or f['type'].upper() == kind] or []
            best = min(same, key=lambda f: (distance(f['color'], w.get('color')), f['slot'])) if same else None
            out.append({'color': w.get('color'), 'type': kind or (best['type'] if best else ''), 'slot': best['slot'] if best else None, 'label': best['label'] if best else '',
                        'loaded': best['color'] if best else '', 'profile': best['profile'] if best else '', 'name': best['name'] if best else '',
                        'close': bool(best) and distance(best['color'], w.get('color')) < 30})
        return out

    def check_start(self, sid: str, pid: str, mapping: list | None = None) -> dict:
        """Everything that must be right before a print starts. Raises PrinterError; returns what will happen."""
        d, p = self.get_slice(sid), self.printer(pid)
        pub = self.public(p)
        if d['state'] != 'done':
            raise PrinterError('the file is not sliced yet' if d['state'] in ('running', 'waiting') else 'slicing failed: ' + d['error'])
        if not pub['online']:
            raise PrinterError(f"{p['name']} is not reachable: {pub['why']}")
        if p['via'] != 'lan':
            raise PrinterError(f"{p['name']} is only connected through its account, where only its maker’s apps may start prints. Connect it with its address and access code, "
                               'or download the sliced file and open it in the maker’s app')
        if not pub['control']:
            raise PrinterError(DEV_MODE, True)
        if pub['status']['state'] in ACTIVE:
            raise PrinterError(f"{p['name']} is busy with “{pub['status']['job']}”")
        if d['model'] and p.get('model') and d['model'] != p['model']:
            raise PrinterError(f"this file was sliced for the {d['model_name']}, not for the {pub['model']}: slice it for this printer")
        nozzle, made = pub['status']['nozzle_diameter'], str((d.get('result') or {}).get('nozzle') or (d.get('job') or {}).get('nozzle') or '')
        if nozzle and made and float(nozzle) != float(made):
            raise PrinterError(f'this file was sliced for a {made} mm nozzle, the printer has {nozzle} mm')
        if pub['nozzles'] > 1:
            raise PrinterError(f"{pub['model']} has several nozzles: start prints for it from its own slicer")
        used = (d.get('result') or {}).get('filaments') or [dict(f, id=i + 1) for i, f in enumerate(d['filaments'])]
        loaded = {f['slot']: f for f in pub['status']['filaments']}
        if mapping is None:
            planned = {i + 1: f.get('slot') for i, f in enumerate(d['filaments'])}
            auto = self.match(pid, used)
            mapping = {u['id']: planned.get(u['id']) if planned.get(u['id']) is not None and planned[u['id']] in loaded else auto[k]['slot'] for k, u in enumerate(used)}
        else:
            mapping = {u['id']: mapping[k] if k < len(mapping) else None for k, u in enumerate(used)}
        lines = []
        for u in used:
            slot = mapping.get(u['id'])
            if slot is None and not loaded:                            # a single spool the printer does not report
                slot = 254
            elif slot is None or (int(slot) not in loaded and int(slot) != 254):
                raise PrinterError(f"no loaded filament for {u['type']} {u['color']}: load it, or choose a slot")
            slot = int(slot)
            f = loaded.get(slot)
            if f and f['empty']:
                raise PrinterError(f"slot {f['label']} is empty")
            if f and u['type'] and f['type'].upper() != u['type'].upper():
                raise PrinterError(f"slot {f['label']} holds {f['type']}, but the file was sliced for {u['type']}: choose another slot or slice it again")
            mapping[u['id']] = slot
            lines.append({'id': u['id'], 'type': u['type'], 'color': u['color'], 'slot': slot, 'label': f['label'] if f else 'external spool', 'loaded': f['color'] if f else ''})
        size = max([u['id'] for u in used] + [len(d['filaments']), 1])
        return {'mapping': [mapping.get(i + 1, -1) if mapping.get(i + 1) is not None else -1 for i in range(size)], 'filaments': lines, 'printer': p['name'], 'title': d['title'],
                'seconds': (d.get('result') or {}).get('seconds'), 'grams': (d.get('result') or {}).get('grams'), 'layers': (d.get('result') or {}).get('layers')}

    def print(self, sid: str, pid: str, mapping: list | None = None, options: dict | None = None) -> dict:
        plan = self.check_start(sid, pid, mapping)
        d, p = self.get_slice(sid), self.printer(pid)
        o = options or {}
        data = Path(d['file']).read_bytes()
        safe = re.sub(r'[^A-Za-z0-9_\- ]+', '', d['title']).strip().replace(' ', '_')[:40] or 'print'
        name = f'mona_{safe}_{sid[1:5]}.gcode.3mf'
        d['sending'] = {'printer': p['id'], 'percent': 0}
        self.publish('slice.changed', slice=self.slice_public(d))
        shown = [0]

        def progress(sent, total):
            pct = int(100 * sent / total) if total else 100
            if pct >= shown[0] + 10 or pct == 100:
                shown[0] = pct
                d['sending']['percent'] = pct
                self.publish('slice.changed', slice=self.slice_public(d))
        try:
            try:
                link.upload(p['host'], self._code(p), name, data, '', progress, self.ports['ftps'])
            except (OSError, EOFError) as exc:
                raise PrinterError('the file could not be sent: ' + (str(exc) if isinstance(exc, PermissionError) or 'printer' in str(exc) else explain(exc))) from exc
            result = (d.get('result') or {})
            error = None
            for url in protocol.file_urls(p.get('model', ''), name):
                before = protocol.status(self.said.get(p['serial'], {}))['error']
                reply = self._command(p, protocol.start_command(p.get('model', ''), name, d['title'], url, plan['mapping'], plate=result.get('plate') or 1, leveling=o.get('leveling', True),
                                                                timelapse=o.get('timelapse', False), flow=o.get('flow', False), bed_type='auto', md5=hashlib.md5(data).hexdigest().upper()), 12)
                end = time.monotonic() + 20
                while time.monotonic() < end:
                    s = protocol.status(self.said.get(p['serial'], {}))
                    if s['state'] in ACTIVE:
                        d['printed'] = {'printer': p['id'], 'name': p['name'], 'at': time.time()}
                        return {'started': True, **plan}
                    if s['error'] and s['error'] != before:
                        error = s['error']
                        break
                    time.sleep(0.25)
                else:
                    if reply['confirmed']:
                        return {'started': True, 'note': 'the printer took the job but has not reported the start yet', **plan}
                    raise PrinterError('the file is on the printer, but it did not answer the start. Look at its screen')
                if not str(error).endswith('4002'):                      # 4002: “no such file”: the other place is tried
                    break
            raise PrinterError(f"{p['name']} did not start it (error {error}). Its screen says more")
        finally:
            d.pop('sending', None)
            self._save_slice(d)


def distance(a, b) -> float:
    """How different two colours look (CIE76): under about 10 nearly the same, over 50 clearly another."""
    def lab(c):
        c = str(c or '#808080').lstrip('#')
        try:
            rgb = [int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        except ValueError:
            rgb = [0.5] * 3
        r, g, b_ = [((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92 for v in rgb]
        xyz = [(0.4124 * r + 0.3576 * g + 0.1805 * b_) / 0.95047, 0.2126 * r + 0.7152 * g + 0.0722 * b_, (0.0193 * r + 0.1192 * g + 0.9505 * b_) / 1.08883]
        f = [v ** (1 / 3) if v > 0.008856 else 7.787 * v + 16 / 116 for v in xyz]
        return 116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])
    x, y = lab(a), lab(b)
    return sum((i - j) ** 2 for i, j in zip(x, y)) ** 0.5
