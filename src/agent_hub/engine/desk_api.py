"""Routes of the desk beside a chat and of the Workshop page (0.26): tabs, live apps, terminals, boards, printers and
slicing. Mixed into ``engine.api.Api``; documented in docs/API.md."""
from __future__ import annotations

import base64
import json
import re
import time
from pathlib import Path

from ..documents import versions
from ..printing3d import protocol
from ..printing3d.cloud import CloudError
from ..printing3d.slicer import SliceError
from .desk import DeskError


def _raw(q) -> bytes:
    b = q.body
    if isinstance(b, dict) and b.get('_raw') is not None:
        return b['_raw']
    raise ValueError('send the file as the request body')


def _plain(fn):
    """What went wrong with a printer or a slicer is said as it is (409), never as an internal error."""
    def run(q):
        try:
            return fn(q)
        except (CloudError, SliceError, DeskError) as exc:
            raise RuntimeError(str(exc)) from exc
        except OSError as exc:
            if isinstance(exc, (FileNotFoundError, PermissionError, FileExistsError)):
                raise
            raise RuntimeError(str(exc)) from exc
    return run


class DeskRoutes:
    def desk_routes(self, r_):
        d = lambda: self.engine.desk                      # noqa: E731
        p = lambda: self.engine.desk.printers             # noqa: E731
        r = lambda m, path, fn: r_(m, '/api/v1' + path, _plain(fn))      # noqa: E731
        # ---- the tabs beside a chat; Mona's tools
        r('PUT', '/chats/{id}/desk', lambda q: self.call(d().set_state, q.params['id'], q.body or {}, str(q.get('client') or '')))
        r('POST', '/desk/tool', self.desk_tool)
        # ---- live apps
        r('GET', '/live', lambda q: {'apps': d().app_list(), 'root': str(d().root('app'))})
        r('GET', '/live/{app}', lambda q: d().app_info(q.params['app']))
        r('PUT', '/live/{app}/state', lambda q: {'state': d().app_set_state(q.params['app'], q.get('state'), 'you', str(q.get('client') or ''))})
        r('POST', '/live/{app}/log', lambda q: d().app_report(q.params['app'], q.get('items') or []))
        r('POST', '/live/{app}/restore', self.desk_app_restore)
        # ---- terminals (devices that may use the Code page)
        r('POST', '/terminals', self.desk_term_open)
        r('GET', '/terminals', lambda q: self._c(q) or {'terminals': [t.public() for t in d().terminals.items.values()]})
        r('GET', '/terminals/{id}', lambda q: self._c(q) or d().terminals.get(q.params['id']).public(True))
        r('POST', '/terminals/{id}/input', lambda q: self._c(q) or d().terminals.get(q.params['id']).write(str(q.get('data') or '')))
        r('POST', '/terminals/{id}/size', lambda q: self._c(q) or d().terminals.get(q.params['id']).resize(q.get('cols') or 100, q.get('rows') or 28))
        r('DELETE', '/terminals/{id}', lambda q: self._c(q) or d().terminals.close(q.params['id']))
        # ---- boards
        r('GET', '/boards', lambda q: {'boards': d().board_list(), 'root': str(d().root('board'))})
        r('POST', '/boards', lambda q: {'board': d().board_create(str(q.get('title') or ''))})
        r('GET', '/boards/{board}', lambda q: d().board_get(self._name(q, 'board')))
        r('PUT', '/boards/{board}', lambda q: d().board_save(self._name(q, 'board'), q.get('data'), q.get('base_mtime'), str(q.get('client') or '')))
        r('PATCH', '/boards/{board}', self.desk_board_rename)
        r('DELETE', '/boards/{board}', lambda q: d().trash('board', self._name(q, 'board')))
        r('GET', '/boards/{board}/picture', self.desk_board_picture)
        r('PUT', '/boards/{board}/picture', self.desk_board_picture_save)
        # ---- printers and accounts
        r('GET', '/printers', lambda q: p().list())
        r('POST', '/printers', lambda q: p().add_lan(q.get('host') or '', q.get('code') or '', q.get('serial') or '', q.get('name') or '', q.get('model') or ''))
        r('POST', '/printers/find', lambda q: {'found': p().discover(min(12.0, float(q.get('seconds') or 6)))})
        r('POST', '/printers/accounts/code', lambda q: p().account_code(q.get('email') or '', q.get('region') or 'global'))
        r('POST', '/printers/accounts', lambda q: p().account_add(q.get('email') or '', q.get('code') or '', q.get('token') or '', q.get('region') or 'global'))
        r('POST', '/printers/accounts/{id}/refresh', lambda q: {'added': p().account_sync(q.params['id'])})
        r('DELETE', '/printers/accounts/{id}', lambda q: p().account_remove(q.params['id']))
        r('PATCH', '/printers/{id}', lambda q: p().update(q.params['id'], q.body or {}))
        r('DELETE', '/printers/{id}', lambda q: p().remove(q.params['id']))
        r('POST', '/printers/{id}/act', lambda q: p().act(q.params['id'], str(q.get('action') or ''), q.get('value')))
        r('GET', '/printers/{id}/camera', lambda q: (200, p().camera(q.params['id'], float(q.q('after') or 0)), 'image/jpeg'))
        r('POST', '/printers/{id}/match', lambda q: {'slots': p().match(q.params['id'], q.get('filaments') or [])})
        r('POST', '/printers/{id}/check', lambda q: p().check_start(str(q.get('slice') or ''), q.params['id'], q.get('mapping')))
        r('POST', '/printers/{id}/print', lambda q: p().print(str(q.get('slice') or ''), q.params['id'], q.get('mapping'), q.get('options') or {}))
        # ---- slicing
        r('GET', '/slices', lambda q: {'slices': p().slice_list(), 'slicer': p().slicer_state()})
        r('POST', '/slices', lambda q: d().slice_model(str(q.get('project') or ''), str(q.get('printer') or ''), q.get('options') or {}, q.get('slots')))
        r('POST', '/slices/file', lambda q: p().add_sliced(q.q('name') or 'print.3mf', _raw(q)))
        r('GET', '/slices/{id}', lambda q: p().slice_public(p().get_slice(q.params['id'])))
        r('DELETE', '/slices/{id}', lambda q: p().slice_remove(q.params['id']))
        r('GET', '/slices/{id}/picture', self.desk_slice_picture)
        r('GET', '/slices/{id}/file', lambda q: (200, Path(p().get_slice(q.params['id'])['file']).read_bytes(), 'model/3mf'))
        r('GET', '/slices/{id}/job', lambda q: p().slice_bundle(q.params['id']))
        r('POST', '/slices/{id}/result', self.desk_slice_result)
        r('POST', '/slicer/install', lambda q: p().slicer_install(str(q.get('file') or '')))
        r('POST', '/slicer/helper', self.desk_slicer_helper)

    @staticmethod
    def _name(q, key) -> str:
        import urllib.parse
        return urllib.parse.unquote(q.params[key])

    def desk_tool(self, q):
        """One call of Mona's ``mona-desk`` tools: {chat, tool, args} → {content} | {error}. Only from this computer."""
        if (q.device or {}).get('kind') != 'local':
            raise PermissionError('only the agents on the engine computer use this')
        try:
            return {'content': self.engine.desk.tool(str(q.get('chat') or ''), str(q.get('tool') or ''), q.get('args') or {})}
        except Exception as exc:                       # the agent reads why, and goes on
            return {'error': str(exc).strip("'") or exc.__class__.__name__}

    def desk_app_restore(self, q):
        a = self.engine.desk.app(q.params['app'])
        versions.restore(Path(a['folder']), q.get('n') or 0)
        self.engine.events.publish('app.changed', app=q.params['app'])
        return self.engine.desk.app_info(q.params['app'])

    def desk_term_open(self, q):
        self._c(q)
        cwd = str(q.get('cwd') or '')
        if not cwd and q.get('chat'):
            def place():
                chat = self.chat_or_404(str(q.get('chat')))
                project = self.engine.store.project(chat.get('project', '')) if chat.get('project') else None
                return str(self.engine.run_for(chat['id']).workspace(project))
            cwd = self.call(place)
        return self.engine.desk.terminals.open(cwd or str(Path.home()), q.get('cols') or 100, q.get('rows') or 28).public(True)

    def desk_board_rename(self, q):
        from ..documents import cad
        old = self._name(q, 'board')
        f = self.engine.desk.folder('board', old)
        target = f.parent / cad.safe_name(str(q.get('title') or '').strip())
        if not str(q.get('title') or '').strip():
            raise ValueError('give a name')
        if target != f:
            if target.exists():
                raise FileExistsError('there is already a board with this name')
            f.rename(target)
            self.call(self.engine.desk.renamed, 'board', old, target.name)
        return {'board': target.name}

    def desk_board_picture(self, q):
        f = self.engine.desk.folder('board', self._name(q, 'board')) / 'board.png'
        if not f.is_file():
            raise KeyError('no picture yet')
        return 200, f.read_bytes(), 'image/png'

    def desk_board_picture_save(self, q):
        data = _raw(q)
        if data[:8] != b'\x89PNG\r\n\x1a\n':
            raise ValueError('a PNG picture')
        f = self.engine.desk.folder('board', self._name(q, 'board')) / 'board.png'
        tmp = f.with_name('board.png.part')
        tmp.write_bytes(data)
        tmp.replace(f)
        box = re.findall(r'-?\d+(?:\.\d+)?', q.q('box') or '')         # the part of the board it shows (Mona points with it)
        where = f.with_name('board.box.json')
        if len(box) == 4:
            where.write_text(json.dumps([float(v) for v in box]), encoding='utf8')
        else:
            where.unlink(missing_ok=True)

    def desk_slice_picture(self, q):
        data = self.engine.desk.printers.picture(q.params['id'])
        if not data:
            raise KeyError('no picture')
        return 200, data, 'image/png'

    def desk_slice_result(self, q):
        b = q.body or {}
        self.engine.desk.printers.slice_result(q.params['id'], base64.b64decode(b.get('data') or ''), str(b.get('error') or ''))

    def desk_slicer_helper(self, q):
        """The desktop app says that it can slice for this engine (its computer has a slicer)."""
        dev = q.device or {}
        h = self.engine.desk.printers.helpers
        if q.get('slicer'):
            h[dev.get('id', '')] = {'name': str(q.get('name') or dev.get('name') or 'the desktop app')[:60], 'slicer': str(q.get('slicer'))[:40], 'at': time.time()}
        else:
            h.pop(dev.get('id', ''), None)
        return {'models': len(protocol.MODELS)}
