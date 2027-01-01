"""Routes of Astrophoto › Telescope (0.31), mixed into ``engine.api.Api``; documented in docs/API.md and docs/TELESCOPE.md.

One ``telescope.rig.Rig`` for the whole engine, made when it is first used. Pages hold ``GET …/telescope?rev=`` open and
are answered when something changed, so the event log is not filled with positions."""
from __future__ import annotations

import io
import ipaddress
import json
import re
import shutil
import socket
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

_made = threading.Lock()
ROOT = '/api/v1/astro/telescope'


def rig(engine):
    r = getattr(engine, '_telescope', None)
    if r is None:
        with _made:
            r = getattr(engine, '_telescope', None)
            if r is None:
                try:
                    from ..telescope.rig import Rig
                except ImportError as exc:
                    raise RuntimeError('the telescope needs numpy, which this installation does not have yet: press Update in Settings') from exc
                r = engine._telescope = Rig(Path(engine.root) / 'engine', engine.events.publish)
    return r


def address(text: str) -> str:
    """A serial box on the user's own network (host:port), never the internet."""
    host, _, port = text.strip().rpartition(':')
    if not host or not port.isdigit() or not 0 < int(port) < 65536:
        raise ValueError('write it as address:port')
    try:
        ip = ipaddress.ip_address(socket.getaddrinfo(host, int(port), type=socket.SOCK_STREAM)[0][4][0])
    except (OSError, ValueError) as exc:
        raise ValueError('this address was not found') from exc
    if not (ip.is_private or ip in ipaddress.ip_network((0x64400000, 10))) or ip.is_loopback or ip.is_link_local or ip.is_unspecified:
        raise ValueError('only an address on your own network')
    return f'{ip}:{port}' if ip.version == 4 else f'[{ip}]:{port}'


GEOCODER = 'https://nominatim.openstreetmap.org/search?'
_asked = [0.0]


def geocode(q: str) -> list[dict]:
    """An address → places, asked of OpenStreetMap's search (one question a second at most, as they ask)."""
    q = q.strip()
    if not 2 < len(q) < 200:
        raise ValueError('write a town or an address')
    time.sleep(max(0.0, min(1.1, _asked[0] + 1.1 - time.time())))
    _asked[0] = time.time()
    from .. import __version__
    req = urllib.request.Request(GEOCODER + urllib.parse.urlencode({'q': q, 'format': 'jsonv2', 'limit': 6}), headers={'User-Agent': f'Mona/{__version__} (https://github.com/maxlpld/Mona)'})
    try:
        from .. import privacy
        privacy.record_url('Place search (telescope)', GEOCODER, 'find the place you typed', len(q), coalesce=False)
        with urllib.request.urlopen(req, timeout=12) as r:
            got = json.loads(r.read(500_000))
    except (OSError, ValueError) as exc:
        raise RuntimeError('the address search cannot be reached now: write the coordinates instead') from exc
    return [{'name': str(p.get('display_name', ''))[:160], 'lat': round(float(p['lat']), 5), 'lon': round(float(p['lon']), 5)} for p in got if 'lat' in p]


class Panels:
    """The sharp pictures of a mosaic's panels: ``<Astrophoto>/.mosaics/<id>/<panel>-<k>.jpg``."""

    def __init__(self, engine):
        from .astro_api import library
        self.lib = library(engine)
        self.rig = rig(engine)

    def folder(self, mid: str, make: bool = False) -> Path:
        if not re.fullmatch(r'[0-9a-f-]{8,40}', mid or ''):
            raise KeyError('no such mosaic')
        f = self.lib.root() / '.mosaics' / mid
        if make:
            f.mkdir(parents=True, exist_ok=True)
        if not f.is_dir():
            raise KeyError('no such mosaic')
        return f

    def put(self, mid: str, panel: int, k: int, data: bytes) -> dict:
        m = self.rig.mosaic
        if not m or m['id'] != mid or not 0 <= panel < len(m['panels']) or not 0 <= k < 24:
            raise KeyError('no such panel')
        if not data.startswith(b'\xff\xd8') or len(data) > 20_000_000:
            raise ValueError('send a JPEG picture')
        f = self.folder(mid, True)
        if k == 0:                                             # taken again: the old ones go
            for old in f.glob(f'{panel}-*.jpg'):
                old.unlink()
        (f / f'{panel}-{k}.jpg').write_bytes(data)
        self.describe(f, m)
        return {'ok': True}

    def describe(self, f: Path, m: dict):
        s = self.rig.keep.get('scale')
        d = {k: m[k] for k in ('id', 'name', 'overlap', 'width', 'height', 'view', 'rows', 'cols', 'made', 'picture')}
        d['panels'] = [{k: p[k] for k in ('i', 'row', 'col', 'x', 'y')} for p in m['panels']]
        d['matrix'] = s['m'] if s and self.rig.settings['way'] == 'measured' else None
        (f / 'mosaic.json').write_text(json.dumps(d, indent=1), encoding='utf8')

    def list(self) -> list[dict]:
        out = []
        top = self.lib.root() / '.mosaics'
        for f in top.iterdir() if top.is_dir() else ():
            try:
                d = json.loads((f / 'mosaic.json').read_text(encoding='utf8'))
            except (OSError, ValueError):
                continue
            have = sorted({int(x.name.split('-')[0]) for x in f.glob('*-*.jpg')})
            out.append({'id': d['id'], 'name': d['name'], 'made': d['made'], 'panels': len(d['panels']), 'have': have, 'picture': d.get('picture', '')})
        return sorted(out, key=lambda d: -d['made'])

    def stitch(self, mid: str) -> dict:
        f = self.folder(mid)
        d = json.loads((f / 'mosaic.json').read_text(encoding='utf8'))
        parts = [dict(p, files=sorted(str(x) for x in f.glob(f"{p['i']}-*.jpg"))) for p in d['panels']]
        parts = [p for p in parts if p['files']]
        if not parts:
            raise ValueError('no panel has pictures yet')

        def work(progress):
            from ..astro import mosaic
            out, rep = mosaic.stitch(parts, d['view']['w'], d.get('matrix'), progress)
            missing = len(d['panels']) - len(parts)
            note = f"Mosaic of {len(parts)} panels" + (f' ({missing} missing)' if missing else '') + ('' if rep['joined'] or len(parts) == 1 else '. The panels share too little detail to be lined up: placed from the telescope’s moves')
            pic = self.lib.add_stack(out, dict(rep, mosaic=mid), f"{d['name']} mosaic", note)
            d['picture'] = pic
            (f / 'mosaic.json').write_text(json.dumps(d, indent=1), encoding='utf8')
            if self.rig.mosaic and self.rig.mosaic['id'] == mid:
                self.rig.mosaic['picture'] = pic
                self.rig.save()
                self.rig.bump()
            return [pic]
        return self.lib.background(f"{d['name']} mosaic", work)

    def zip(self, mid: str) -> bytes:
        f = self.folder(mid)
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_STORED) as z:
            z.write(f / 'mosaic.json', 'mosaic.json')
            for x in sorted(f.glob('*-*.jpg')):
                p, k = x.stem.split('-')
                z.write(x, f'panel {int(p) + 1:03d}/{int(k) + 1:02d}.jpg')
        return out.getvalue()

    def remove(self, mid: str) -> dict:
        shutil.rmtree(self.folder(mid))
        return {'ok': True}


class TelescopeRoutes:
    def telescope_routes(self, r_):
        R = lambda: rig(self.engine)                                     # noqa: E731
        from .astro_api import library

        def r(m, path, fn):
            def run(q):
                try:
                    return fn(q)
                except (TypeError, IndexError) as exc:
                    raise ValueError('something is missing or wrong in this request') from exc
            r_(m, ROOT + path, run)
        r('GET', '', lambda q: R().wait(int(q.q('rev')), q.q('client') or '') if q.q('rev') else R().state(q.q('client') or ''))
        r('GET', '/ways', lambda q: {'ways': R().ways()})
        r('POST', '/connect', self.telescope_connect)
        r('POST', '/do', self.telescope_do)
        r('POST', '/pipe', lambda q: R().pipes.exchange(q.body))
        r('GET', '/bridge', lambda q: (200, (Path(__file__).parent.parent / 'telescope' / 'bridge.py').read_bytes(), 'text/x-python'))
        r('GET', '/tonight', self.telescope_tonight)
        r('GET', '/find', lambda q: {'found': self.telescope_find(q.q('q') or '')})
        r('GET', '/places', lambda q: {'places': geocode(q.q('q') or '')})
        # the camera's device
        r('POST', '/camera', lambda q: R().camera.report(str(q.get('client') or ''), q.body, int(q.get('done') or 0), float(q.get('wait') if q.get('wait') is not None else 1)))
        r('POST', '/order', self.telescope_order)
        r('POST', '/signal', lambda q: R().camera.send(str(q.get('client') or ''), str(q.get('to') or ''), q.get('data')) or {'ok': True})
        r('POST', '/frame', lambda q: R().camera.put_frame(q.q('client') or '', self._telescope_raw(q)) or {'ok': True})
        r('GET', '/frame', self.telescope_frame)
        r('GET', '/takes', lambda q: {'takes': R().camera.takes[::-1]})
        r('DELETE', '/takes/{id}', lambda q: R().camera.forget(q.params['id']) or {'ok': True})
        # mosaics
        P = lambda: Panels(self.engine)                                  # noqa: E731
        r('GET', '/mosaics', lambda q: {'mosaics': P().list()})
        r('POST', '/mosaics', lambda q: R().plan(q.body) if q.get('only_plan') else R().start_mosaic(q.body))
        r('POST', '/mosaics/{id}/pictures', lambda q: P().put(q.params['id'], int(q.q('panel') or 0), int(q.q('n') or 0), self._telescope_raw(q)))
        r('POST', '/mosaics/{id}/stitch', lambda q: P().stitch(q.params['id']))
        r('GET', '/mosaics/{id}/zip', lambda q: (200, P().zip(q.params['id']), 'application/zip'))
        r('DELETE', '/mosaics/{id}', lambda q: P().remove(q.params['id']))
        # projects: the runs of one object, added up
        J = lambda: library(self.engine).projects                       # noqa: E731
        p_ = lambda m, path, fn: r_(m, '/api/v1/astro/projects' + path, fn)      # noqa: E731
        p_('GET', '', lambda q: {'projects': J().list()})
        p_('POST', '', lambda q: J().new(str(q.get('title') or ''), str(q.get('target') or '')))
        p_('GET', '/{id}', lambda q: J().get(q.params['id']))
        p_('PATCH', '/{id}', lambda q: J().change(q.params['id'], q.body))
        p_('DELETE', '/{id}', lambda q: J().remove(q.params['id']) or {'ok': True})
        p_('POST', '/{id}/runs', self.project_run)
        p_('POST', '/{id}/runs/{run}/stack', lambda q: J().again(q.params['id'], q.params['run'], q.get('options') or {}))
        p_('GET', '/{id}/runs/{run}/thumb', self.project_thumb)

    @staticmethod
    def _telescope_raw(q) -> bytes:
        if isinstance(q.body, dict) and q.body.get('_raw') is not None:
            return q.body['_raw']
        raise ValueError('send the picture as the request body')

    def telescope_connect(self, q):
        w = q.get('where') or {}
        if w.get('kind') == 'net':
            w = {'kind': 'net', 'address': address(str(w.get('address') or ''))}
        elif w.get('kind') == 'usb':
            w = {'kind': 'usb', 'port': str(w.get('port') or '')}
            if w['port'] not in [p['port'] for p in rig(self.engine).own_ports()]:
                raise ValueError('this USB port is not there any more')
        return rig(self.engine).connect(w)

    def telescope_do(self, q):
        """{do: …} — what the buttons of the page do."""
        r, do = rig(self.engine), str(q.get('do') or '')
        if do == 'hold':
            return r.hold(q.get('x') or 0, q.get('y') or 0, int(q.get('speed') or 3))
        if do == 'stop':
            return r.stop()
        if do == 'disconnect':
            r.disconnect()
            return r.state()
        if do == 'place':
            return r.put_place(q.get('lat'), q.get('lon'), str(q.get('name') or ''), str(q.get('how') or ''))
        if do == 'settings':
            return r.configure(q.get('settings') or {})
        if do == 'north':
            return r.north()
        if do == 'sight':
            return r.sight(self._telescope_target(q.get('target')))
        if do == 'unalign':
            return r.unalign()
        if do == 'filter':
            return r.confirm_filter(bool(q.get('on')))
        if do == 'goto':
            return r.goto(self._telescope_target(q.get('target')) or {})
        if do == 'track':
            return r.track(bool(q.get('on')))
        if do == 'centre':
            return r.centre()
        if do in ('pause', 'resume', 'redo', 'close'):
            return r.mosaic_do(do, q.get('panel'))
        raise ValueError('unknown action')

    @staticmethod
    def _telescope_target(t):
        if not t:
            return None
        if t.get('id'):
            return {'id': str(t['id'])}
        if t.get('ra') is not None and t.get('dec') is not None:
            return {'ra': float(t['ra']), 'dec': float(t['dec']), 'name': str(t.get('name') or '')[:80]}
        raise ValueError('an object, or its coordinates')

    def telescope_tonight(self, q):
        from ..telescope import sky
        r = rig(self.engine)
        if not r.place:
            raise ValueError('say where you are first')
        t = float(q.q('time') or 0) or r.clock()
        p = r.place
        if q.q('id'):
            return sky.visit({'id': q.q('id')}, p['lat'], p['lon'], t)
        return sky.tonight(p['lat'], p['lon'], t)

    def telescope_find(self, text: str) -> list[dict]:
        """An object by its name, or coordinates such as “5h35m17s -5°23'28"”."""
        from ..telescope import sky
        r, text = rig(self.engine), text.strip()
        got = sky.lookup(text)
        target = {'id': got['id']} if got else None
        if not target:
            parts = re.fullmatch(r'\s*(.+?)[\s,;]+([+\-−]?\s*\d[^+\-−]*)$', text)
            if parts:
                try:
                    ra, dec = sky.parse_angle(parts[1], True), sky.parse_angle(parts[2].replace('−', '-'), False)
                    target = {'ra': ra, 'dec': dec, 'name': text}
                except ValueError:
                    target = None
        if not target:
            return []
        if not r.place:
            return [dict(target, name=(got or target).get('name', text), kind=(got or {}).get('kind', 'coordinates'))]
        p, t = r.place, r.clock()
        o = sky.resolve(target, p['lat'], p['lon'], t)
        return [{**target, **{k: o[k] for k in ('name', 'kind', 'az', 'alt', 'size', 'magnitude') if k in o}, 'visit': sky.visit(target, p['lat'], p['lon'], t)}]

    def telescope_order(self, q):
        do = str(q.get('do') or '')
        if do not in ('set', 'auto', 'record', 'stop', 'device', 'format', 'stack', 'delete', 'focus'):
            raise ValueError('unknown order for the camera')
        return {'n': rig(self.engine).camera.order(do, **{k: v for k, v in q.body.items() if k in ('settings', 'seconds', 'settle', 'device', 'format', 'take', 'project', 'options', 'width')})}

    def telescope_frame(self, q):
        got = rig(self.engine).camera.get_frame(q.q('client') or '', int(q.q('after') or 0))
        if not got:
            return 204, b'', 'image/jpeg'
        return 200, got[1], 'image/jpeg', {'X-Frame': str(got[0])}

    def project_run(self, q):
        from .astro_api import library
        d = dict(q.body)
        if d.get('path'):
            self._c(q)
        return library(self.engine).projects.add(q.params['id'], d)

    def project_thumb(self, q):
        from .astro_api import library
        f = library(self.engine).projects.folder(q.params['id']) / re.sub(r'[^0-9a-f]', '', q.params['run']) / 'thumb.jpg'
        if not f.is_file():
            raise KeyError('no picture of this run')
        return 200, f.read_bytes(), 'image/jpeg'
