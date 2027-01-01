"""An account of the printers' maker: sign in with the code sent by e-mail (Mona never sees the password), the list of
its printers, and the address of its message server. The access token is kept in the keyring or the engine's vault."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

API = {'global': 'https://api.bambulab.com', 'china': 'https://api.bambulab.cn'}
MQTT = {'global': 'us.mqtt.bambulab.com', 'china': 'cn.mqtt.bambulab.com'}


class CloudError(RuntimeError):
    def __init__(self, message, signed_out=False):
        super().__init__(message)
        self.signed_out = signed_out


def call(region: str, method: str, path: str, body=None, token: str = '', timeout=20) -> dict:
    from .. import __version__
    headers = {'Content-Type': 'application/json', 'User-Agent': f'Mona/{__version__}'}         # says what it is
    if token:
        headers['Authorization'] = 'Bearer ' + token
    req = urllib.request.Request(API[region] + path, method=method, headers=headers,
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        from .. import privacy
        privacy.record_url('3D printers (account)', req.full_url, 'the printers of your account')
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
    except urllib.error.HTTPError as exc:
        try:
            info = json.loads(exc.read() or b'{}')
        except ValueError:
            info = {}
        text = info.get('error') or info.get('message') or ''
        if exc.code == 401:
            raise CloudError('signed out: sign in to this account again', True) from exc
        if exc.code == 403:
            raise CloudError('the service refused this request. Try again later, or use the access token instead') from exc
        if exc.code == 429:
            raise CloudError('too many tries: wait a few minutes') from exc
        raise CloudError(text or f'the account service answered {exc.code}') from exc
    except OSError as exc:
        raise CloudError(f'the account service cannot be reached: {getattr(exc, "reason", exc)}') from exc
    try:
        return json.loads(data or b'{}')
    except ValueError as exc:
        raise CloudError('unexpected answer of the account service') from exc


def send_code(region: str, email: str):
    call(region, 'POST', '/v1/user-service/user/sendemail/code', {'email': email, 'type': 'codeLogin'})


def login(region: str, email: str, code: str) -> str:
    r = call(region, 'POST', '/v1/user-service/user/login', {'account': email, 'code': code})
    token = str(r.get('accessToken') or '')
    if not token:
        kind = str(r.get('loginType') or '')
        raise CloudError('this account asks for its second factor, which only works with an access token here'
                         if kind == 'tfa' else 'wrong or expired code')
    return token


def user_id(region: str, token: str) -> str:
    uid = call(region, 'GET', '/v1/design-user-service/my/preference', token=token).get('uid')
    if not uid:
        raise CloudError('the account did not say who it is')
    return str(uid)


def printers(region: str, token: str) -> list[dict]:
    r = call(region, 'GET', '/v1/iot-service/api/user/bind', token=token)
    out = []
    for d in r.get('devices') or []:
        if d.get('dev_id'):
            out.append({'serial': str(d['dev_id']), 'name': str(d.get('name') or 'Printer'), 'online': bool(d.get('online')),
                        'model_code': str(d.get('dev_model_name') or ''), 'model_name': str(d.get('dev_product_name') or ''),
                        'access_code': str(d.get('dev_access_code') or '')})
    return out
