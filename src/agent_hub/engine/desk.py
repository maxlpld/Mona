"""0.26: the desk beside a chat — its tabs (3D models, live apps, terminals, boards, printers) — and the tools with which
Mona works there (the ``mona-desk`` tool server, ``agent_hub.desk_tools``).

A chat keeps its tabs in ``chat['desk'] = {tabs: [{id, kind, ref, title}], active, open}``. Tabs are shown on every device.
Whatever moves a machine or types into a terminal is asked here, in the engine, whichever agent wants it."""
from __future__ import annotations

import base64
import json
import mimetypes
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

from ..documents import cad, versions
from .terminals import Terminals, readable

KINDS = ('model', 'app', 'terminal', 'board', 'printers', 'astro', 'telescope', 'image')          # 0.29: astro, a sky picture; 0.31: telescope; 0.32: image, the picture editor
APP_CSP = ("sandbox allow-scripts allow-forms allow-modals allow-popups allow-pointer-lock allow-downloads; default-src http: https: data: blob: 'unsafe-inline' "
           "'unsafe-eval'; frame-ancestors 'self'")
BOARD_LIMIT = 40_000_000


class DeskError(RuntimeError):
    pass


def text(s) -> dict:
    return {'type': 'text', 'text': s if isinstance(s, str) else json.dumps(s, ensure_ascii=False, indent=1)}


def picture(data: bytes, mime='image/png') -> dict:
    return {'type': 'image', 'data': base64.b64encode(data).decode(), 'mimeType': mime}


def clock(seconds) -> str:
    if seconds is None:
        return '?'
    m = round(float(seconds) / 60)
    return f'{m // 60} h {m % 60:02d} min' if m >= 60 else f'{m} min'


class Desk:
    def __init__(self, engine):
        self.engine = engine
        self.terminals = Terminals(engine.events.publish, spaces=Path(engine.root) / 'workspaces',
                                   rcdir=Path(engine.root) / 'engine')
        self.file = Path(engine.root) / 'engine' / 'desk.json'
        self.lock = threading.RLock()
        self.apps: dict[str, dict] = {}                    # token → {folder, entry, title, state}
        self.reports: dict[str, list] = {}                 # token → what went wrong in the app, newest last
        self.values_seen: dict[str, dict] = {}             # chat → sliders as Mona last knew them
        try:
            self.apps = json.loads(self.file.read_text(encoding='utf8')).get('apps', {})
        except (OSError, ValueError, AttributeError):
            pass
        self._printers = None
        if (Path(engine.root) / 'printing' / 'printers.json').is_file():     # watched from the start: "print finished"
            t = threading.Timer(3, lambda: self.printers.start())
            t.daemon = True
            t.start()

    # ================================================================ places
    @property
    def printers(self):
        with self.lock:
            if self._printers is None:
                from ..printing3d.service import Service
                self._printers = Service(self.engine.root, self.engine.events.publish, lambda kind, title, body, **d: self.engine.notify(kind, title, body, **d),
                                         lambda: self.engine.conf)
            return self._printers

    def _home(self) -> Path:
        from ..documents import settings
        return settings.documents_home(self.engine.documents.conf())

    def root(self, kind: str) -> Path:
        if kind == 'model':
            return cad.root(self._home())
        r = self._home() / {'app': 'Apps', 'board': 'Boards'}[kind]
        r.mkdir(parents=True, exist_ok=True)
        return r

    def folder(self, kind: str, name: str) -> Path:
        root = self.root(kind).resolve()
        f = (root / cad.safe_name(name)).resolve()
        if f.parent != root or not f.is_dir():
            raise KeyError({'model': 'no such model', 'app': 'no such app', 'board': 'no such board'}[kind])
        return f

    def new_folder(self, kind: str, title: str) -> Path:
        root, name = self.root(kind), cad.safe_name(title)
        f, n = root / name, 2
        while f.exists():
            f, n = root / f'{name} ({n})', n + 1
        f.mkdir(parents=True)
        return f

    def _save(self):
        from ..agents.security import atomic_json
        with self.lock:
            atomic_json(self.file, {'apps': self.apps})

    def stop(self):
        self.terminals.stop()
        if self._printers is not None:
            self._printers.stop()

    # ================================================================ tabs of a chat (engine loop)
    def state(self, chat_id: str) -> dict:
        d = (self.engine.store.get_chat(chat_id) or {}).get('desk')
        return d if isinstance(d, dict) else {'tabs': [], 'active': '', 'open': False}

    def set_state(self, chat_id: str, data: dict, client: str = '') -> dict:
        tabs, seen = [], set()
        for t in data.get('tabs') or []:
            if isinstance(t, dict) and t.get('kind') in KINDS and len(tabs) < 24:
                tid = re.sub(r'[^\w-]', '', str(t.get('id') or ''))[:24] or secrets.token_hex(4)
                if tid not in seen:
                    seen.add(tid)
                    tabs.append({'id': tid, 'kind': t['kind'], 'ref': str(t.get('ref') or '')[:400], 'title': str(t.get('title') or '')[:80]})
        d = {'tabs': tabs, 'active': str(data.get('active') or (tabs[-1]['id'] if tabs else '')), 'open': bool(data.get('open') and tabs)}
        self.engine.store.set_meta(chat_id, desk=d)
        self.engine.events.publish('desk.changed', chat=chat_id, desk=d, client=client)
        return d

    def show(self, chat_id: str, kind: str, ref: str, title: str) -> dict:
        """Open (or bring forward) a tab beside the chat."""
        if not chat_id or self.engine.store.get_chat(chat_id) is None:
            return {}
        d = json.loads(json.dumps(self.state(chat_id)))
        tab = next((t for t in d['tabs'] if t['kind'] == kind and t['ref'] == ref), None)
        if tab is None:
            tab = {'id': secrets.token_hex(4), 'kind': kind, 'ref': ref, 'title': title}
            d['tabs'].append(tab)
        tab['title'] = title or tab['title']
        d.update(active=tab['id'], open=True)
        return self.set_state(chat_id, d)

    def renamed(self, kind: str, old: str, new: str):
        for c in self.engine.store.chats(archived=None):
            d = c.get('desk')
            if d and any(t['kind'] == kind and t['ref'] == old for t in d.get('tabs', [])):
                for t in d['tabs']:
                    if t['kind'] == kind and t['ref'] == old:
                        t.update(ref=new, title=new)
                self.set_state(c['id'], d)

    # ================================================================ what Mona is told each turn
    def instructions(self, chat: dict) -> str:
        d = chat.get('desk') or {}
        out = ['', '', '## The desk beside this chat (`mona-desk` tools)',
               'Tabs beside the chat show what you make, live, on every device. Use the tools instead of describing what the user could do.',
               f'- **3D models**: `model_create`, then edit its file and `model_build`. Before your first model in a chat, read `{self.root("model") / "README.md"}` (the language, sliders, '
               'printing rules). `model_state` says what the user changed with the sliders.',
               f'- **Live apps** (a game, a simulation, a plot, a small tool): a folder in `{self._home() / "Apps"}` with an `index.html` (plain HTML, CSS and JavaScript in files beside it), then '
               '`app_show`. It runs in a closed frame: no access to Mona or to files, `localStorage` is not available. Keep what must survive or be shared in '
               '`mona.state` (`mona.state.get()`, `mona.state.set({...})`, `mona.state.onChange(fn)`): it is saved, the same on every device, and you can read and change it with `app_state` — for example '
               'to play a move. After each change call `app_check`: it says what went wrong in the page.',
               '- **Terminal**: `terminal_read` shows what the user sees in a terminal beside the chat (use it when they ask about an error there); `terminal_run` types a command there, after the user said yes. '
               'Several terminals can be open, named user@computer (one may be connected with ssh to another computer): name the one you mean, and say on which computer a command will run.',
               '- **Board**: `board_read` gives the picture of the board the user drew on. When they ask to turn handwriting into notes or to-dos, read the board, write out exactly what is written '
               '(formulas as LaTeX), then create the note or the tasks with your notes and to-do tools; a sketch of an object becomes a 3D model. '
               '`board_draw` draws and writes on it, live: when the user asks for a drawing, a sketch, a diagram, an explanation or a correction on the board, draw it there (never as an SVG file or as text in '
               'the chat), look at the picture you get back and correct it.',
               '- **3D printers**: `printers_list` (status, loaded filaments), `printer_camera`, `printer_control`, `slice`, `print_start`. Starting or stopping a print shows the user a card to confirm; '
               'call the tool directly when they ask for it, the card is the question. Say time, weight and colours after slicing.',
               '- **Astrophotos** (sky pictures: stacked TIFF or FITS from a telescope): `astro_list`, `astro_look` (the picture now, its settings and its numbers), `astro_edit` (change the '
               'settings: background gradient, colour calibration, stretch, star removal and putting the stars back, noise, stars, sharpening, colour, curves, framing), `astro_import` (a picture file), `astro_stack` (a video of a planet, the Moon or the Sun, tracked or not, or a folder of them → one sharp picture). The picture itself is never changed and the user can '
               'undo each edit. When asked to treat a picture, look first, change a few settings, look at the result and correct it; say in a sentence what you did.',
               '- **Pictures** (the picture editor: a figure of a LaTeX document, a picture of a slide or a poster, a photo the user drew on): `image_look` (the picture, '
               'its layers and — when the user sketched what they want — their sketch over a pale copy), `image_edit` (steps: draw clean SVG shapes and text, heal a region so '
               'something disappears, adjust, filter, crop, rotate, resize, fill, place or replace with a picture you made in Python, hide the sketches), `image_open` '
               '(a picture file → beside the chat), `images_list`; `image_commands` lists every tool of the editor (all its menus: selections, layers and masks, '
               'colours, filters, paths, objects, text…) and `image_run` runs them in the open editor, one or several in a row. Each edit is written back into the file at once (the LaTeX PDF, the slide or the poster updates) and the '
               'user can undo it. When the user sketched over a picture and asks you to do it properly: look, do it with clean shapes, text or real pixels on the other '
               'layers, hide the sketches, look again and correct. For what needs real pixel work (a background removed, a photo retouched), write a short Python script '
               'with Pillow or numpy on the file, then `replace` or `place` its result.',
               '- **Telescope** (a motorised mount and the camera or phone that looks through it): `telescope_look` (its state and what the camera sees now), `telescope_targets` (what can be seen tonight), '
               '`telescope_point` (go to an object, move a little, centre, follow, stop), `telescope_camera` (exposure, gain, zoom, record), `telescope_mosaic`, `telescope_stack` (captures added up in a project). '
               'Look before you change something and after it. Moving to an object and starting a mosaic show the user a card: call the tool directly, the card is the question. Never suggest looking at the Sun '
               'without a filter over the front of the telescope; only the user can confirm the filter, on the page. ' + self._telescope_line()]
        tabs = d.get('tabs') or []
        if tabs:
            out.append('Open now: ' + '; '.join(f"{t['kind']} “{t['title'] or t['ref']}”" + (' (in front)' if t['id'] == d.get('active') and d.get('open') else '') for t in tabs) + '.')
        changed = self.moved_sliders(chat)
        if changed:
            out.append('Since your last reply the user changed: ' + '; '.join(changed) + '.')
        return '\n'.join(out)

    def _values(self, chat: dict) -> dict:
        out = {}
        for t in (chat.get('desk') or {}).get('tabs') or []:
            if t['kind'] == 'model':
                try:
                    f = self.folder('model', t['ref'])
                    if cad.kind_of(f) == 'script':
                        out[t['ref']] = cad.read_values(f)
                except (KeyError, OSError):
                    pass
        return out

    def moved_sliders(self, chat: dict) -> list[str]:
        now, before = self._values(chat), self.values_seen.get(chat.get('id', ''), {})
        out = []
        for ref, values in now.items():
            old = before.get(ref)
            if old is None:
                continue
            diff = [f'{k} {json.dumps(old.get(k)) if k in old else "(default)"} → {json.dumps(v)}' for k, v in values.items() if old.get(k) != v]
            diff += [f'{k} back to its default' for k in old if k not in values]
            if diff:
                out.append(f'in “{ref}” ' + ', '.join(diff[:20]))
        return out

    def turn_ended(self, chat: dict, asked: str = ''):
        """After Mona worked: each model and app of the desk she changed becomes a version, and the sliders are noted."""
        self.values_seen[chat.get('id', '')] = self._values(chat)
        for t in (chat.get('desk') or {}).get('tabs') or []:
            try:
                if t['kind'] == 'model':
                    versions.snapshot(self.folder('model', t['ref']), 'mona', asked, cad.is_source)
                    self.engine.events.publish('docs.changed', kind='cad', project=t['ref'], path=str(self.root('model') / t['ref']), by='agent')
                elif t['kind'] == 'app' and t['ref'] in self.apps:
                    versions.snapshot(Path(self.apps[t['ref']]['folder']), 'mona', asked)
                    self.engine.events.publish('app.changed', app=t['ref'])
            except (OSError, KeyError):
                pass

    # ================================================================ models
    MESH = '''// {title}
/* [Size] */
// Size (%)
size_percent = 100; // [10:1:400]
/* [Position] */
// Turn around X (degrees)
turn_x = 0; // [-180:5:180]
// Turn around Y (degrees)
turn_y = 0; // [-180:5:180]
// Turn around Z (degrees)
turn_z = 0; // [-180:5:180]

module original() import("imports/{file}", center = true);

scale(size_percent / 100) rotate([turn_x, turn_y, turn_z]) original();
'''

    def import_model(self, name: str, data: bytes) -> Path:
        """A mesh (.stl, .3mf, .obj) or a .scad program as a new shape model."""
        p = Path(name)
        ext = p.suffix.lower()
        root = self.root('model')
        if ext == '.scad':
            return cad.create_script(root, p.stem, data.decode('utf8', 'replace'))
        if ext not in ('.stl', '.3mf', '.obj'):
            raise ValueError('a .stl, .3mf, .obj or .scad file')
        safe = re.sub(r'[^\w.\- ]+', '_', p.name)
        folder = cad.create_script(root, p.stem, self.MESH.format(title=re.sub(r'[\r\n]', ' ', p.stem), file=safe))
        (folder / 'imports' / safe).write_bytes(data)
        return folder

    def model_result(self, folder: Path) -> list[dict]:
        st = cad.build_now(folder)
        if not st.get('ok'):
            return [text(f"The model does not build — {st.get('error')}" + (f"\nWarnings: {'; '.join(st['warnings'])}" if st.get('warnings') else ''))]
        info = {'size_mm': st.get('size'), 'lowest_point_z': (st.get('bounds') or [[0, 0, 0]])[0][2], 'parts': [{k: p.get(k) for k in ('name', 'color', 'volume_mm3', 'triangles')} for p in st.get('parts', [])],
                'build_ms': st.get('ms')}
        if st.get('warnings'):
            info['warnings'] = st['warnings']
        if st.get('log'):
            info['echo'] = st['log'][:20]
        bad = [f for f in st.get('features') or [] if not f.get('ok')]
        if bad:
            info['failed_features'] = bad
        out = [text(info)]
        for v in ('iso', 'front', 'right'):
            f = folder / 'build' / f'{v}.png'
            if f.is_file():
                out += [text(f'View: {v}'), picture(f.read_bytes())]
        return out

    # ================================================================ slicing a model
    def slice_model(self, project: str, printer: str, options: dict, slots: list | None = None) -> dict:
        folder = self.folder('model', project)
        st = cad.build_now(folder)
        if not st.get('ok') or not st.get('parts'):
            raise DeskError('the model does not build: ' + str(st.get('error') or 'it has no shape'))
        svc = self.printers
        svc.start()
        p = svc.printer(printer)
        parts = st['parts']
        colors = list(dict.fromkeys(x.get('color') or '' for x in parts))
        kind = str(options.get('material') or '').upper()
        loaded = {f['slot']: f for f in svc.public(p)['status']['filaments'] if not f['empty']}
        if slots:
            fil = []
            for i, c in enumerate(colors):
                s = slots[i] if i < len(slots) else slots[-1]
                f = loaded.get(int(s)) if s is not None else None
                if f is None:
                    raise DeskError(f'slot {s} is empty or does not exist')
                fil.append({'type': f['type'], 'profile': f['profile'], 'color': f['color'] or c, 'slot': f['slot'], 'label': f['label'], 'wanted': c})
        else:
            first = next(iter(loaded.values()), None)
            want = [{'color': c or (first or {}).get('color'), 'type': kind or (first or {}).get('type') or 'PLA'} for c in colors]
            if not kind and len(colors) > 1:                         # one material for the whole print: the most loaded one
                types = [f['type'] for f in loaded.values()]
                main = max(set(types), key=lambda t: (types.count(t), t == 'PLA')) if types else 'PLA'
                want = [dict(w, type=main) for w in want]
            fil = [{'type': m['type'] or 'PLA', 'profile': m['profile'], 'color': m['loaded'] or c or '#808080', 'slot': m['slot'], 'label': m['label'], 'wanted': c, 'close': m['close']}
                   for m, c in zip(svc.match(p['id'], want), colors)]
        pic = folder / 'preview.png'
        return svc.slice(folder.name, [{'file': str(folder / x['file']), 'filament': colors.index(x.get('color') or '') + 1} for x in parts], p, options, fil,
                         (st.get('bounds') or [[0, 0, 0]])[0][2], pic.read_bytes() if pic.is_file() else b'', {'project': folder.name})

    # ================================================================ live apps
    def app_token(self, folder: Path, entry: str, title: str) -> str:
        folder = Path(folder).resolve()
        with self.lock:
            for token, a in self.apps.items():
                if a['folder'] == str(folder) and a['entry'] == entry:
                    if title:
                        a['title'] = title
                        self._save()
                    return token
            token = secrets.token_urlsafe(24)
            self.apps[token] = {'folder': str(folder), 'entry': entry, 'title': title or folder.name, 'state': {}, 'made': time.time()}
            self._save()
            return token

    def app_open(self, path: str, title: str, roots: list[Path]) -> str:
        from .. import policy
        p = Path(path).expanduser()
        if not p.is_absolute():
            p = self.root('app') / p
        p = p.resolve()
        if not policy.inside(str(p), roots):
            raise DeskError('this folder is outside what the assistant may use')
        if p.is_dir():
            entry = 'index.html' if (p / 'index.html').is_file() else next((f.name for f in sorted(p.glob('*.html'))), '')
            if not entry:
                raise DeskError(f'there is no index.html in {p}')
            return self.app_token(p, entry, title or p.name)
        if p.is_file() and p.suffix.lower() in ('.html', '.htm', '.svg'):
            if p.parent == Path.home() or p.parent == Path(p.anchor):
                raise DeskError('put the app in a folder of its own')
            return self.app_token(p.parent, p.name, title or p.stem)
        raise DeskError(f'{p} is not a folder with an index.html')

    def app(self, token: str) -> dict:
        a = self.apps.get(str(token))
        if a is None:
            raise KeyError('no such app')
        return a

    def app_info(self, token: str) -> dict:
        a = self.app(token)
        folder = Path(a['folder'])
        return {'app': token, 'title': a['title'], 'entry': a['entry'], 'folder': a['folder'], 'state': a.get('state') or {}, 'mark': versions.fingerprint(folder), 'versions': versions.listing(folder),
                'exists': (folder / a['entry']).is_file()}

    def app_list(self) -> list[dict]:
        out = []
        for token, a in list(self.apps.items()):
            f = Path(a['folder']) / a['entry']
            if f.is_file():
                out.append({'app': token, 'title': a['title'], 'folder': a['folder'], 'modified': f.stat().st_mtime, 'versions': len(versions.listing(Path(a['folder'])))})
        for d in self.root('app').iterdir():                    # made, but never opened yet
            if (d / 'index.html').is_file() and not any(a['folder'] == str(d.resolve()) for a in self.apps.values()):
                out.append({'app': self.app_token(d, 'index.html', d.name), 'title': d.name, 'folder': str(d), 'modified': (d / 'index.html').stat().st_mtime, 'versions': 0})
        return sorted(out, key=lambda a: -a['modified'])

    def app_set_state(self, token: str, state: dict, by: str = 'you', client: str = '') -> dict:
        if not isinstance(state, dict) or len(json.dumps(state)) > 500_000:
            raise ValueError('the state of an app is an object of at most 500 kB')
        with self.lock:
            self.app(token)['state'] = state
            self._save()
        self.engine.events.publish('app.state', app=token, state=state, by=by, client=client)
        return state

    def app_report(self, token: str, items: list):
        self.app(token)
        have = self.reports.setdefault(token, [])
        for i in items[:50]:
            if isinstance(i, dict):
                have.append({'level': str(i.get('level') or 'error')[:10], 'text': str(i.get('text') or '')[:1500], 'where': str(i.get('where') or '')[:300], 'at': time.time()})
        del have[:-60]

    # served without a sign-in: the address holds a long random word, and the page is closed in (CSP sandbox)
    def serve(self, path: str):
        m = re.fullmatch(r'/preview/([\w-]{20,})/(live|\d+)/(.*)', path)
        if not m or m.group(1) not in self.apps:
            raise KeyError('no such app')
        a = self.apps[m.group(1)]
        base = Path(a['folder']) if m.group(2) == 'live' else versions.path_of(Path(a['folder']), m.group(2))
        base = base.resolve()
        rel = m.group(3) or a['entry']
        target = (base / rel).resolve()
        if base not in target.parents or not target.is_file() or any(p.startswith('.') for p in target.relative_to(base).parts):
            raise KeyError('not found')
        kind = {'.js': 'text/javascript', '.mjs': 'text/javascript', '.wasm': 'application/wasm', '.svg': 'image/svg+xml'}.get(target.suffix.lower()) or mimetypes.guess_type(target.name)[0] \
            or 'application/octet-stream'
        data = target.read_bytes()
        if kind == 'text/html':
            helper = f'<script>{APP_HELPER.replace("__STATE__", json.dumps(a.get("state") or {}).replace("<", chr(92) + "u003c"))}</script>'.encode('utf8')
            at = re.search(rb'<head[^>]*>', data, re.I)
            data = data[:at.end()] + helper + data[at.end():] if at else helper + data if not data.lstrip()[:9].lower().startswith(b'<!doctype') else \
                re.sub(rb'(?i)(<!doctype[^>]*>)', lambda x: x.group(1) + helper, data, count=1)
        if kind.startswith('text/') or kind.endswith(('json', 'svg+xml')):
            kind += '; charset=utf-8'
        return data, kind, {'Content-Security-Policy': APP_CSP, 'Access-Control-Allow-Origin': '*', 'Cache-Control': 'no-store'}

    # ================================================================ boards
    def board_list(self) -> list[dict]:
        out = []
        for d in self.root('board').iterdir():
            f = d / 'board.json'
            if d.is_dir() and not d.name.startswith('.') and f.is_file():
                out.append({'board': d.name, 'title': d.name, 'modified': f.stat().st_mtime, 'preview': (d / 'board.png').is_file()})
        return sorted(out, key=lambda b: -b['modified'])

    def board_create(self, title: str = '') -> str:
        f = self.new_folder('board', title or time.strftime('Board %d %b'))
        (f / 'board.json').write_text(json.dumps({'format': 'mona-board', 'version': 1, 'items': []}), encoding='utf8')
        return f.name

    def board_get(self, name: str) -> dict:
        f = self.folder('board', name) / 'board.json'
        return {'board': name, 'data': json.loads(f.read_text(encoding='utf8')), 'mtime': f.stat().st_mtime}

    def board_save(self, name: str, data: dict, base=None, client: str = '', by: str = '') -> dict:
        folder = self.folder('board', name)
        f = folder / 'board.json'
        if not isinstance(data, dict) or not isinstance(data.get('items'), list):
            raise ValueError('a board is {"items": [...]}')
        blob = json.dumps(data, separators=(',', ':'))
        if len(blob) > BOARD_LIMIT:
            raise ValueError('this board is too large: start another one')
        if base and f.stat().st_mtime > float(base) + 0.001:
            return dict(self.board_get(name), conflict=True)
        tmp = folder / 'board.json.part'
        tmp.write_text(blob, encoding='utf8')
        tmp.replace(f)
        self.engine.events.publish('board.changed', board=name, client=client, by=by)
        return {'mtime': f.stat().st_mtime}

    def trash(self, kind: str, name: str):
        f = self.folder(kind, name)
        bin_ = f.parent / '.trash'
        bin_.mkdir(exist_ok=True)
        shutil.move(str(f), str(bin_ / (time.strftime('%Y%m%d-%H%M%S ') + f.name)))

    # ================================================================ Mona's tools
    READS = {'model_state', 'app_check', 'terminal_read', 'board_read', 'board_draw', 'printers_list', 'printer_camera', 'models_list', 'astro_list', 'astro_look', 'telescope_look', 'telescope_targets',
             'image_look', 'images_list', 'image_commands'}

    def tool(self, chat_id: str, name: str, a: dict) -> list[dict]:
        chat = self.engine.call(lambda: self.engine.store.get_chat(chat_id)) if chat_id else None
        fn = getattr(self, 'do_' + str(name), None)
        if fn is None or str(name).startswith('_'):
            raise DeskError('unknown tool ' + str(name))
        if (chat or {}).get('mode') == 'brainstorm' and name not in self.READS:
            raise DeskError('this chat is in brainstorming mode: nothing is made or started here')
        return fn(chat or {}, a or {})

    def _show(self, chat: dict, kind: str, ref: str, title: str):
        if chat.get('id'):
            self.engine.call(self.show, chat['id'], kind, ref, title)

    def _tab(self, chat: dict, kind: str, wanted: str = '') -> str:
        """The tab meant: the one named, else the one in front, else the last of its kind."""
        fresh = self.engine.call(self.state, chat['id']) if chat.get('id') else {'tabs': []}
        tabs = [t for t in fresh['tabs'] if t['kind'] == kind]
        if wanted:
            hit = next((t for t in tabs if wanted in (t['ref'], t['title'], t['id'])), None)
            return hit['ref'] if hit else wanted
        front = next((t for t in tabs if t['id'] == fresh.get('active')), None)
        if front or tabs:
            return (front or tabs[-1])['ref']
        raise DeskError({'model': 'no 3D model is open beside this chat', 'app': 'no app is open beside this chat', 'terminal': 'no terminal is open beside this chat (the user opens one with + › Terminal)',
                         'board': 'no board is open beside this chat', 'printers': '', 'astro': '', 'telescope': '',
                         'image': 'no picture is open in the picture editor beside this chat (image_open opens one)'}[kind])

    def _roots(self, chat: dict) -> list[Path]:
        def get():
            from . import core
            project = self.engine.store.project(chat.get('project', '')) if chat.get('project') else None
            ws = self.engine.run_for(chat['id']).workspace(project) if chat.get('id') else Path(self.engine.root)
            return core.policy.allowed_roots(self.engine.conf, core.ctx.app_folders() + self.engine.linked_folders(), ws)
        return self.engine.call(get)

    def _ask(self, chat: dict, key: str, title: str, detail: str, note: str = '', tool_input: dict | None = None) -> None:
        """Wait for the user's Allow on a card in the chat; a refusal raises DeskError."""
        if not chat.get('id'):
            raise DeskError('this needs the user’s yes in a chat')
        done, box = threading.Event(), {}

        def reply(decision):
            box.update(decision)
            done.set()

        def ask():
            run = self.engine.runs.get(chat['id'])
            if run is None or not run.busy:
                reply({'behavior': 'deny', 'message': 'nobody is asking for this now'})
            elif key == 'bash':
                run.ask('bash', tool_input or {}, reply)
            else:
                run.ask_own(key, title, detail, note, reply)
        self.engine.loop.call_soon(ask)
        while not done.wait(5):
            run = self.engine.runs.get(chat['id'])
            if run is None or not run.busy:
                raise DeskError('the turn ended before the user answered')
        if box.get('behavior') != 'allow':
            raise DeskError(box.get('message') or 'The user said no.')

    # ---- the telescope (0.31)
    def _rig(self):
        from .telescope_api import rig
        return rig(self.engine)

    def _telescope_line(self) -> str:
        r = getattr(self.engine, '_telescope', None)
        if r is None or r.link['state'] == 'off' and not r.camera.there():
            return 'No telescope is connected now.'
        try:
            d = r.state()
        except Exception:                               # never in the way of a chat
            return ''
        return 'Now: ' + json.dumps(self._telescope_brief(d), ensure_ascii=False)

    @staticmethod
    def _telescope_brief(d: dict) -> dict:
        c = d['camera']
        out = {'mount': d['link']['state'], 'doing': d['doing'], 'alignment': d['align']['quality'], 'place': (d['place'] or {}).get('name') or d['place'] and 'set' or 'not set',
               'target': d.get('target'), 'looks_at': d.get('look'), 'off_target_arcmin': d['off_by'], 'solar_filter_confirmed': d['filter'], 'message': (d['said'] or {}).get('text'),
               'camera': c and {k: c.get(k) for k in ('name', 'state', 'fps', 'width', 'height', 'settings', 'can', 'light', 'seen', 'format', 'free', 'battery', 'last') if c.get(k) is not None}}
        if d['mosaic']:
            m = d['mosaic']
            out['mosaic'] = {'state': m['state'], 'done': sum(p['state'] == 'done' for p in m['panels']), 'panels': len(m['panels']), 'step': m['step'], 'id': m['id']}
        return {k: v for k, v in out.items() if v is not None}

    def _telescope_seen(self, chat, note: str = '', look: bool = True) -> list[dict]:
        r = self._rig()
        self._show(chat, 'telescope', '', 'Telescope')
        out = [text(note)] if note else []
        out.append(text(self._telescope_brief(r.state())))
        if look and r.camera.there():
            got = r.camera.get_frame('mona', r.camera.frame[0], 6)
            out.append(picture(got[1], 'image/jpeg') if got else text('(the camera sent no picture)'))
        return out

    def _telescope_target(self, a: dict) -> dict:
        from ..telescope import sky
        if a.get('ra') is not None and a.get('dec') is not None:
            return {'ra': sky.parse_angle(a['ra'], True), 'dec': sky.parse_angle(a['dec']), 'name': str(a.get('object') or 'This place in the sky')[:80]}
        got = sky.lookup(str(a.get('object') or ''))
        if not got:
            raise DeskError(f"“{a.get('object')}” is not in the catalogue: give its ra and dec (J2000)")
        return {'id': got['id']}

    def do_telescope_look(self, chat, a):
        return self._telescope_seen(chat)

    def do_telescope_targets(self, chat, a):
        from ..telescope import sky
        r = self._rig()
        if not r.place:
            raise DeskError('the telescope page does not know where the user is yet: ask them to set the place there')
        lat, lon, t = r.place['lat'], r.place['lon'], r.clock()
        if a.get('object'):
            target = self._telescope_target(a)
            o, v = sky.resolve(target, lat, lon, t), sky.visit(target, lat, lon, t)
            hour = lambda x: x and time.strftime('%a %H:%M', time.localtime(x))              # noqa: E731
            return [text({**{k: o.get(k) for k in ('name', 'kind', 'az', 'alt', 'magnitude', 'size', 'lit')}, **{k: hour(v[k]) if k in ('best', 'rises', 'sets') else v[k] for k in v}})]
        got = sky.tonight(lat, lon, t)
        seen = [{'name': o['name'], 'kind': o['kind'], 'az': round(o['az']), 'alt': round(o['alt']), 'magnitude': o.get('magnitude'), 'size_arcmin': round((o.get('size') or 0) * 60, 1)}
                for o in got['targets'] if o['up'] and o['seen'] and (not a.get('kind') or a['kind'] in o['kind'])][:int(a.get('count') or 25)]
        return [text({'light': got['light'], 'sun_altitude': got['sun_alt'], 'targets_up_now': seen})]

    def do_telescope_point(self, chat, a):
        r, do = self._rig(), str(a.get('do') or 'goto')
        if do == 'stop':
            r.stop()
            return self._telescope_seen(chat, 'Stopped.', look=False)
        if do == 'goto':
            target = self._telescope_target(a)
            r._need(aligned=True)
            from ..telescope import sky
            o = sky.resolve(target, r.place['lat'], r.place['lon'], r.clock())
            self._show(chat, 'telescope', '', 'Telescope')
            self._ask(chat, 'telescope.goto', f"Point the telescope at {o['name']}?", f"{o['alt']:.0f}° above the horizon", 'The telescope starts moving at once: check that nothing is in its way.')
            r.goto(target)
            end = time.time() + 150
            while time.time() < end and r.doing == 'slewing':
                time.sleep(0.3)
            return self._telescope_seen(chat, 'There, and following it.' if r.doing == 'tracking' else f"It did not arrive: {(r.said or {}).get('text', '')}")
        if do == 'move':
            if r.doing != 'tracking':
                raise DeskError('it is not following an object: go to one first')
            dx, dy = (max(-60.0, min(60.0, float(a.get(k) or 0))) / 60 for k in ('right', 'up'))
            with r.cond:
                r.offset[0] += dx
                r.offset[1] += dy
        elif do == 'centre':
            r.centre()
            end = time.time() + 110
            while time.time() < end and r.job and r.job['kind'] == 'centre' and r.job['state'] == 'running':
                time.sleep(0.3)
            return self._telescope_seen(chat, r.job['step'] if r.job else '')
        elif do == 'follow':
            r.track(True)
        else:
            raise DeskError('goto, move, centre, follow or stop')
        time.sleep(2)
        return self._telescope_seen(chat, 'Done.')

    def do_telescope_camera(self, chat, a):
        r = self._rig()
        r.camera.need()
        do = str(a.get('do') or 'set')
        if do not in ('set', 'auto', 'record', 'stop'):
            raise DeskError('set, auto, record or stop')
        n = r.camera.order(do, **{k: a[k] for k in ('settings', 'seconds', 'settle') if a.get(k) is not None})
        end = time.time() + (float(a['seconds']) * 1.5 + float(a.get('settle') or 3) + 40 if do == 'record' and a.get('seconds') else 8)
        while time.time() < end and not r.camera.taken(n):
            time.sleep(0.2)
        got = r.camera.taken(n) or {}
        return self._telescope_seen(chat, got.get('error') or json.dumps({k: got[k] for k in ('take', 'note') if got.get(k)} or 'Done.', ensure_ascii=False, default=str))

    def do_telescope_mosaic(self, chat, a):
        r, do = self._rig(), str(a.get('do') or 'plan')
        if do in ('plan', 'start'):
            d = {k: a[k] for k in ('overlap', 'width', 'height', 'seconds', 'settle') if a.get(k) is not None}
            if a.get('object') or a.get('ra') is not None:
                d['target'] = self._telescope_target(a)
            p = r.plan(d)
            if do == 'plan':
                return [text({k: v for k, v in p.items() if k != 'panels'} | {'panels': len(p['panels'])})]
            self._ask(chat, 'telescope.mosaic', f"Take a mosaic of {p['name']}?", f"{len(p['panels'])} panels · about {p['minutes']:.0f} min", 'The telescope moves from panel to panel by itself.')
            r.start_mosaic(d)
        elif do == 'stitch':
            from .telescope_api import Panels
            P = Panels(self.engine)
            have = [m for m in P.list() if m['have']]
            if not have:
                raise DeskError('no mosaic has pictures yet')
            done = P.lib.job_wait(P.stitch(have[0]['id'])['id'])
            if done.get('state') != 'done':
                raise DeskError(done.get('error') or 'the panels could not be joined')
            self._show(chat, 'astro', done['pictures'][0], done['pictures'][0])
            return self._astro_seen(done['pictures'][0], 'Joined into one picture.')
        else:
            r.mosaic_do(do)
        return self._telescope_seen(chat, 'Done.', look=False)

    def do_telescope_stack(self, chat, a):
        P, r = self._astro().projects, self._rig()
        if not a.get('capture'):
            return [text({'captures': [{k: t.get(k) for k in ('id', 'name', 'target', 'seconds', 'frames', 'format', 'device', 'alt')} for t in r.camera.takes[::-1][:20]], 'projects': P.list()[:20]})]
        take = r.camera.last if a['capture'] == 'last' else next((t for t in r.camera.takes if t['id'] == a['capture']), None)
        if not take:
            raise DeskError('there is no such capture')
        if not r.camera.there() or r.camera.client != take['client']:
            raise DeskError(f"this capture is on {take['device'] or 'another device'}: open Astrophoto › Telescope there first")
        pid = str(a.get('project') or '')
        known = next((p for p in P.list() if pid and pid in (p['id'], p['title'])), None)
        p = known or P.new(pid or take.get('target') or 'Planet', take.get('target') or '')
        n = r.camera.order('stack', take=take['id'], project=p['id'], options={k: a[k] for k in ('keep',) if a.get(k)})
        end = time.time() + 900
        while time.time() < end and not r.camera.taken(n):
            r.camera.need()
            time.sleep(0.5)
        got = r.camera.taken(n) or {}
        if got.get('error') or not got.get('job'):
            raise DeskError(got.get('error') or 'the frames did not arrive')
        done = self._astro().job_wait(got['job'])
        if done.get('state') != 'done':
            raise DeskError(done.get('error') or 'the stacking stopped')
        self._show(chat, 'astro', done['pictures'][-1], done['pictures'][-1])
        v = P.get(p['id'])['versions'][-1]
        return self._astro_seen(done['pictures'][-1], f"Version {v['n']} of “{p['title']}”: {len(v['runs'])} runs, {v['stacked']} frames. {v['warning']}")

    # ---- the picture editor (0.32)
    def _images(self):
        from .images_api import images
        return images(self.engine)

    def _image_pick(self, chat, wanted: str) -> str:
        lib = self._images()
        if wanted:
            for p in lib.list():
                if wanted in (p['id'], p['title'], p['file']):
                    return p['id']
            raise DeskError(f'there is no picture “{wanted}” (images_list gives their names)')
        try:
            return self._tab(chat, 'image')
        except DeskError:
            items = lib.list()
            if not items:
                raise
            return items[0]['id']

    def _image_seen(self, pid: str, note: str = '') -> list[dict]:
        words, pics = self._images().look(pid)
        out = ([text(note)] if note else []) + [text(words)]
        return out + [picture(data, mime) for data, mime in pics]

    def do_images_list(self, chat, a):
        return [text([{k: p.get(k) for k in ('id', 'title', 'file', 'width', 'height', 'source')} for p in self._images().list()[:60]] or 'no picture yet')]

    def do_image_look(self, chat, a):
        pid = self._image_pick(chat, str(a.get('image') or ''))
        if a.get('region'):
            words, pics = self._images().look(pid, region=[float(v) for v in a['region']][:4])
            return [text(f'1:1 view of {a["region"]} (pixels)')] + [picture(pics[0][0], pics[0][1])]
        return self._image_seen(pid)

    def do_image_commands(self, chat, a):
        cat = self._images().catalog
        if not cat:
            return [text('The list comes from the picture editor: open the picture beside the chat first (image_open), then ask again.')]
        q = str(a.get('search') or '').lower()
        items = [c for c in cat if not q or q in (c.get('id', '') + ' ' + c.get('label', '') + ' ' + c.get('menu', '')).lower()]
        return [text('\n'.join(f"{c['id']} — {c.get('menu', '')} › {c.get('label', '')}" + (f"  params: {c['params']}" if c.get('params') else '')
                               for c in items[:400]) or 'no command matches')]

    def do_image_run(self, chat, a):
        lib = self._images()
        pid = self._image_pick(chat, str(a.get('image') or ''))
        self._show(chat, 'image', pid, lib.get(pid)['title'])
        from ..imaging.library import ImageError
        steps = a.get('commands') or [{'command': a.get('command'), 'params': a.get('params') or {}}]
        notes = []
        for st in steps[:30]:
            if not isinstance(st, dict) or not st.get('command'):
                raise DeskError('each command is {"command": id, "params": {…}} (image_commands lists them)')
            try:
                r = lib.run_command(pid, st['command'], st.get('params') or {})
            except ImageError as exc:
                raise DeskError(str(exc)) from exc
            if not r['ok']:
                raise DeskError(f'{st["command"]}: {r["error"] or "it did not work"}' + (f' (done before it: {"; ".join(notes)})' if notes else ''))
            notes.append(st['command'] + (f' ({r["note"]})' if r.get('note') else ''))
        rev = lib.get(pid)['rev']
        lib.wait_drawn(pid, rev, 8)
        return self._image_seen(pid, 'Done in the editor (the user can undo it): ' + '; '.join(notes))

    def do_image_open(self, chat, a):
        from .images_api import open_source
        p = Path(str(a.get('file') or '')).expanduser()
        if not p.is_absolute():
            raise DeskError('give the full path of the picture')
        doc = open_source(self.engine, {'kind': 'path', 'path': str(p)}, str(a.get('title') or ''), roots=self._roots(chat))
        self._show(chat, 'image', doc['id'], doc['title'])
        return self._image_seen(doc['id'], 'Opened beside the chat; every edit is written back into this file.')

    def do_image_edit(self, chat, a):
        lib = self._images()
        pid = self._image_pick(chat, str(a.get('image') or ''))
        self._show(chat, 'image', pid, lib.get(pid)['title'])
        if a.get('undo'):
            lib.undo(pid)
            note = 'Undone.'
        else:
            from ..imaging.library import ImageError
            try:
                r = lib.edit(pid, a.get('steps') or [], by='mona', roots=self._roots(chat) + [Path(self.engine.root) / 'files'])
            except ImageError as exc:
                raise DeskError(str(exc)) from exc
            drawn = lib.wait_drawn(pid, r['rev'], 10)
            note = 'Changed (the user can undo it). ' + '; '.join(r['notes'])
            if r['written']:
                note += ' Written into the file.'
            elif not drawn:
                note += ' The file is written as soon as the picture is open on a device.'
        return self._image_seen(pid, note.strip())

    # ---- astrophotos (0.29)
    def _astro(self):
        from .astro_api import library
        return library(self.engine)

    def _astro_pick(self, chat, wanted: str) -> str:
        lib = self._astro()
        if wanted:
            for p in lib.list():
                if wanted in (p['id'], p['title']):
                    return p['id']
            raise DeskError(f'there is no picture “{wanted}” (astro_list gives their names)')
        if chat.get('id'):
            fresh = self.engine.call(self.state, chat['id'])
            tabs = [t for t in fresh['tabs'] if t['kind'] == 'astro']
            front = next((t for t in tabs if t['id'] == fresh.get('active')), None)
            if front or tabs:
                return (front or tabs[-1])['ref']
        if lib.last:
            return lib.last
        items = lib.list()
        if not items:
            raise DeskError('there is no picture in Astrophoto yet: import one with astro_import, or ask the user to')
        return items[0]['id']

    def _astro_seen(self, pid: str, note: str = '') -> list[dict]:
        lib = self._astro()
        out = [text(lib.summary(pid))]
        if note:
            out.insert(0, text(note))
        return out + [picture(lib.preview(pid), 'image/jpeg')]           # at most 1600 pixels wide

    def do_astro_list(self, chat, a):
        return [text([{k: p[k] for k in ('id', 'title', 'width', 'height', 'format', 'steps_on', 'modified')} for p in self._astro().list()[:80]] or 'no picture yet')]

    def do_astro_look(self, chat, a):
        pid = self._astro_pick(chat, str(a.get('picture') or ''))
        if a.get('region'):
            box = [float(v) for v in a['region']][:4]
            return [text(f'1:1 view of {box} of “{pid}”')] + [picture(self._astro().region(pid, box), 'image/jpeg')]
        return self._astro_seen(pid)

    def do_astro_edit(self, chat, a):
        from ..astro import process
        lib = self._astro()
        pid = self._astro_pick(chat, str(a.get('picture') or ''))
        if a.get('undo'):
            lib.undo(pid)
            note = 'Undone.'
        else:
            if a.get('start') == 'auto':
                recipe = process.auto_recipe()
                recipe['frame'] = lib.meta(pid)['recipe']['frame']
            elif a.get('start') == 'none':
                recipe = process.default_recipe()
                recipe['frame'] = lib.meta(pid)['recipe']['frame']
            else:
                recipe = lib.meta(pid)['recipe']
            change = a.get('change') if isinstance(a.get('change'), dict) else {}
            unknown = [s for s in change if s not in process.ORDER]
            if unknown:
                raise DeskError(f'unknown steps {unknown}: the steps are {list(process.ORDER)}')
            for step, values in change.items():
                if isinstance(values, dict):
                    bad = [k for k in values if k not in process.DEFAULTS[step]]
                    if bad:
                        raise DeskError(f'unknown settings {bad} for {step}; it has {list(process.DEFAULTS[step])}')
            r = lib.set_recipe(pid, recipe=process.merge(recipe, change), by='mona')
            note = 'Changed (the user can undo it).' if r.get('changed') else 'Nothing changed: these were already the settings.'
        self._show(chat, 'astro', pid, pid)
        return self._astro_seen(pid, note)

    def do_astro_stack(self, chat, a):
        from .. import policy
        p = Path(str(a.get('path') or '')).expanduser()
        if not p.is_absolute():
            raise DeskError('give the full path of the video, or of a folder of videos')
        p = p.resolve()
        if not policy.inside(str(p), self._roots(chat) + [Path(self.engine.root) / 'files']) or not p.exists():
            raise DeskError('this video cannot be read from here')
        opts = {k: a[k] for k in ('keep', 'local', 'box', 'local_weights', 'weight_power', 'rgb_align', 'threshold', 'margin', 'max_frames', 'step', 'debayer', 'sharpen') if k in a}
        lib = self._astro()
        job = lib.stack([str(p)], opts, bool(a.get('together')), str(a.get('title') or ''))
        done = lib.job_wait(job['id'])
        if done.get('state') != 'done':
            raise DeskError(done.get('error') or f"the stacking {done.get('state', 'stopped')}")
        out = []
        for pid in done['pictures']:
            self._show(chat, 'astro', pid, pid)
            rep = json.loads((lib.folder(pid) / 'stack_report.json').read_text(encoding='utf8'))
            out.append(text({k: rep.get(k) for k in ('name', 'frames_read', 'planet_found', 'cut_by_the_edge', 'usable', 'stacked', 'radius_px', 'drift_px',
                                                     'alignment_boxes', 'local_moves_px', 'colour_shift_px', 'seconds')} | {'picture': pid}))
        return out + self._astro_seen(done['pictures'][-1], 'Stacked and shown beside the chat; its Detail step sharpens it (change l1 … l5).')

    def do_astro_import(self, chat, a):
        from .. import policy
        from ..files import is_sensitive
        p = Path(str(a.get('file') or '')).expanduser()
        if not p.is_absolute():
            raise DeskError('give the full path of the picture file')
        p = p.resolve()
        if not policy.inside(str(p), self._roots(chat) + [Path(self.engine.root) / 'files']) or is_sensitive(p) or not p.is_file():
            raise DeskError('this file cannot be read from here')
        info = self._astro().add(p, p.name, str(a.get('title') or ''))
        self._show(chat, 'astro', info['id'], info['id'])
        return self._astro_seen(info['id'], 'Imported and shown beside the chat.')

    # ---- models
    def do_models_list(self, chat, a):
        return [text([{k: p.get(k) for k in ('project', 'kind', 'modified', 'parts', 'errors')} for p in cad.projects(self.root('model'))[:60]] or 'no models yet')]

    def do_model_create(self, chat, a):
        title, source = str(a.get('title') or 'Model').strip()[:60], a.get('source')
        if isinstance(source, str) and source.strip():
            folder = cad.create_script(self.root('model'), title, source)
        elif a.get('features') is not None:
            folder = cad.create(self.root('model'), title, cad.validate(a['features']))
        elif a.get('file'):
            from .. import policy
            from ..files import is_sensitive
            p = Path(str(a['file'])).expanduser().resolve()
            if not policy.inside(str(p), self._roots(chat) + [Path(self.engine.root) / 'files']) or is_sensitive(p) or not p.is_file():
                raise DeskError('this file cannot be read from here')
            folder = self._import(p.name, p.read_bytes())
        else:
            raise DeskError('give "source" (the .scad program), "features" (a model.json) or "file" (a mesh or STEP file to start from)')
        self._show(chat, 'model', folder.name, folder.name)
        self.engine.events.publish('docs.changed', kind='cad', project=folder.name, path=str(folder), by='agent')
        name = cad.SCRIPT if cad.kind_of(folder) == 'script' else cad.MODEL
        return [text(f'Shown beside the chat. Its file: {folder / name}')] + self.model_result(folder)

    def _import(self, name: str, data: bytes) -> Path:
        ext = Path(name).suffix.lower()
        if ext in ('.step', '.stp'):
            stem, safe = Path(name).stem, cad.safe_name(name)
            m = cad.empty_model(stem)
            m['features'] = [{'id': 'i1', 'type': 'import', 'name': stem, 'file': 'imports/' + safe, 'operation': 'new', 'body': stem}]
            folder = cad.create(self.root('model'), stem, m)
            (folder / 'imports' / safe).write_bytes(data)
            return folder
        return self.import_model(name, data)

    def do_model_build(self, chat, a):
        folder = self.folder('model', self._tab(chat, 'model', str(a.get('project') or '')))
        self._show(chat, 'model', folder.name, folder.name)
        self.engine.events.publish('docs.changed', kind='cad', project=folder.name, path=str(folder), by='agent')
        return self.model_result(folder)

    def do_model_state(self, chat, a):
        folder = self.folder('model', self._tab(chat, 'model', str(a.get('project') or '')))
        st, values = cad.build_now(folder), cad.read_values(folder)
        out = {'project': folder.name, 'kind': cad.kind_of(folder), 'file': str(folder / (cad.SCRIPT if cad.kind_of(folder) == 'script' else cad.MODEL)), 'size_mm': st.get('size'), 'error': st.get('error')}
        if st.get('parameters') is not None:
            out['sliders'] = [{'name': p['name'], 'label': p.get('label'), 'default': p.get('value'), 'now': p.get('now'), 'range': [p.get('min'), p.get('max')] if 'min' in p else None} for p in st['parameters']]
            out['changed_by_the_user'] = values
            moved = self.moved_sliders(self.engine.call(lambda: self.engine.store.get_chat(chat['id']))) if chat.get('id') else []
            if moved:
                out['since_your_last_reply'] = moved
        else:
            out['variables'] = st.get('variables')
        iso = folder / 'build' / 'iso.png'
        return [text(out)] + ([picture(iso.read_bytes())] if iso.is_file() and st.get('ok') else [])

    # ---- apps
    def do_app_show(self, chat, a):
        token = self.app_open(str(a.get('path') or ''), str(a.get('title') or '')[:60], self._roots(chat) + [self.root('app').resolve()])
        info = self.app_info(token)
        self.reports.pop(token, None)
        self._show(chat, 'app', token, info['title'])
        self.engine.events.publish('app.changed', app=token)
        return self._app_check(token, chat)

    def _app_check(self, token: str, chat: dict, wait: float = 4.0):
        t0 = time.time()
        while time.time() - t0 < wait and not any(r['level'] in ('error', 'ready') for r in self.reports.get(token, [])):
            time.sleep(0.2)
        got = self.reports.get(token, [])
        errors = [{k: r[k] for k in ('level', 'text', 'where')} for r in got if r['level'] != 'ready']
        return [text({'app': self.app(token)['title'], 'opened_on_a_device': any(r['level'] == 'ready' for r in got), 'problems': errors or 'none', 'state': self.app(token).get('state') or {}})]

    def do_app_check(self, chat, a):
        token = self._tab(chat, 'app', str(a.get('app') or ''))
        self.reports.pop(token, None)
        self.engine.events.publish('app.changed', app=token, reload=True)
        return self._app_check(token, chat)

    def do_app_state(self, chat, a):
        token = self._tab(chat, 'app', str(a.get('app') or ''))
        if a.get('set') is not None:
            if not isinstance(a['set'], dict):
                raise DeskError('"set" is the whole new state, an object')
            self.app_set_state(token, a['set'], by='mona')
        return [text({'state': self.app(token).get('state') or {}})]

    # ---- terminal
    def _terminal_names(self, chat: dict) -> list[tuple[str, str]]:
        """0.27.2: the terminals beside the chat, as (tab title — user@computer once known —, id)."""
        fresh = self.engine.call(self.state, chat['id']) if chat.get('id') else {'tabs': []}
        return [(t.get('title') or t['ref'], t['ref']) for t in fresh['tabs'] if t['kind'] == 'terminal']

    def do_terminal_read(self, chat, a):
        ref = self._tab(chat, 'terminal', str(a.get('terminal') or ''))
        t = self.terminals.get(ref)
        names = self._terminal_names(chat)
        title = next((n for n, r in names if r == ref), ref)
        others = [f'“{n}”' for n, r in names if r != ref]
        head = (f'Terminal “{title}” · folder where it started: {t.cwd} · {"running " + t.running() if t.running() else "at the prompt"}'
                + (f'\nOther terminals beside the chat (read one with terminal: its name): {", ".join(others)}' if others else ''))
        return [text(head + '\n\n' + (readable(t.buffer, max(1, min(2000, int(a.get('lines') or 200)))) or '(empty)'))]

    def do_terminal_run(self, chat, a):
        command = str(a.get('command') or '').strip()
        if not command:
            raise DeskError('give a command')
        try:
            t = self.terminals.get(self._tab(chat, 'terminal', str(a.get('terminal') or '')))
        except (DeskError, KeyError):
            cwd = str(self.engine.call(lambda: self.engine.run_for(chat['id']).workspace(self.engine.store.project(chat.get('project', '')) if chat.get('project') else None))) if chat.get('id') else ''
            t = self.terminals.open(cwd)
            self._show(chat, 'terminal', t.id, 'Terminal')
            time.sleep(0.6)
        title = next((n for n, r in self._terminal_names(chat) if r == t.id), 'Terminal')
        self._ask(chat, 'bash', '', '', tool_input={'command': command, 'description': f'in the terminal “{title}” beside the chat'
                                                     + (' (it is connected to another computer)' if '@' in title else '')})
        start = t.total
        t.write(command + '\n')
        end = time.time() + max(1, min(110, float(a.get('wait') or 20)))
        while time.time() < end:
            time.sleep(0.25)
            if t.fd < 0 or (time.time() - t.used > 0.8 and not t.running()):
                break
        new = t.buffer[-max(0, t.total - start):] if t.total > start else ''
        return [text((readable(new, 400) or '(no output)') + (f'\n\n(still running: {t.running()})' if t.fd >= 0 and t.running() else ''))]

    # ---- board
    def do_board_read(self, chat, a):
        name = self._tab(chat, 'board', str(a.get('board') or ''))
        folder = self.folder('board', name)
        items = json.loads((folder / 'board.json').read_text(encoding='utf8')).get('items', [])
        if not items:
            raise DeskError(f'the board “{name}” is empty')
        data, box = self.board_picture(name)
        typed = [i.get('text') for i in items if i.get('type') == 'text' and i.get('text')]
        own = sorted({i['g'] for i in items if i.get('by') == 'mona' and i.get('g')})
        return [text(f'The board “{name}” (also at {folder / "board.png"}).' + (f' The picture shows x from {box[0]:.0f} to {box[2]:.0f} and y from {box[1]:.0f} to {box[3]:.0f} (y goes down).' if box else '')
                     + (' Typed text on it: ' + ' | '.join(typed) if typed else '') + (' Your drawings on it: ' + ', '.join(own) if own else '')), picture(data)]

    def board_picture(self, name: str) -> tuple[bytes, list | None]:
        """The picture of a board and the part it shows: the one its page made, or made here when that one is older."""
        folder = self.folder('board', name)
        png, where = folder / 'board.png', folder / 'board.box.json'
        f = folder / 'board.json'
        if not png.is_file() or png.stat().st_mtime < f.stat().st_mtime - 0.001:
            try:
                from . import boardsvg
                data, box = boardsvg.render(json.loads(f.read_text(encoding='utf8')).get('items', []))
                png.write_bytes(data)
                where.write_text(json.dumps(box), encoding='utf8')
            except ImportError:                                     # no Pillow here: what there is
                if not png.is_file():
                    raise DeskError('there is no picture of this board yet: open it once') from None
        try:
            return png.read_bytes(), json.loads(where.read_text(encoding='utf8'))
        except (OSError, ValueError):
            return png.read_bytes(), None

    def do_board_draw(self, chat, a):
        from . import boardsvg
        name, fresh = str(a.get('board') or ''), str(a.get('new') or '').strip()
        if fresh:
            name = self.board_create(fresh[:60])
        else:
            try:
                name = self.folder('board', self._tab(chat, 'board', name)).name
            except (DeskError, KeyError):
                name = self.board_create(name[:60] or str(chat.get('title') or '')[:40].strip())
        svg, erase = str(a.get('svg') or ''), a.get('erase')
        if not svg.strip() and not erase:
            raise DeskError('give "svg": what to draw')
        new = boardsvg.items_of(svg) if svg.strip() else []
        gone = {str(x) for x in (erase if isinstance(erase, list) else [erase] if erase else [])}
        for _ in range(5):
            now = self.board_get(name)
            items = [i for i in now['data'].get('items', []) if not ('all' in gone or i.get('id') in gone or i.get('g') in gone or ('mine' in gone and i.get('by') == 'mona'))]
            put = boardsvg.placed(new, items, a.get('x'), a.get('y'), a.get('width'), bool(a.get('exact'))) if new else []
            if not self.board_save(name, {**now['data'], 'items': items + put}, now['mtime'], by='mona').get('conflict'):
                break                                                # (the user drew at the same moment: once more, on top of it)
        else:
            raise DeskError('the user is drawing right now: try again in a moment')
        self._show(chat, 'board', name, name)
        if not items and not put:
            return [text(f'The board “{name}” is empty now.')]
        data, box = self.board_picture(name)
        return [text(f'On the board “{name}”, beside the chat' + (f'; this drawing is {put[0]["g"]} (board_draw with "erase": "{put[0]["g"]}" takes it away again)' if put else '')
                     + f'. The picture shows x from {box[0]:.0f} to {box[2]:.0f}, y from {box[1]:.0f} to {box[3]:.0f} (y goes down). Look at it: correct what does not look right.' if box else ''), picture(data)]

    # ---- printers
    def _printer(self, wanted: str) -> dict:
        svc = self.printers
        items = svc.list()['printers']
        if not items:
            raise DeskError('no printer is connected yet: the user adds them on the Workshop page › Printers')
        w = str(wanted or '').strip().lower()
        if w:
            hit = [p for p in items if w in (p['id'], p['name'].lower())] or [p for p in items if w in p['name'].lower() or w == p['model'].lower()]
            if len(hit) != 1:
                raise DeskError('which printer? ' + ', '.join(p['name'] for p in items))
            return hit[0]
        if len(items) == 1:
            return items[0]
        raise DeskError('there are several printers, ask the user which one: ' + ', '.join(f"{p['name']} ({p['model']}, {p['status']['state'] if p['online'] else 'offline'})" for p in items))

    def do_printers_list(self, chat, a):
        out = []
        for p in self.printers.list()['printers']:
            s = p['status']
            out.append({'printer': p['name'], 'model': p['model'], 'online': p['online'], **({'why': p['why']} if not p['online'] else {}), 'state': s['state'], 'job': s['job'], 'percent': s['percent'], 'layer': f"{s['layer']} of {s['layers']}" if s['layers'] else '',
                        'minutes_left': s['minutes_left'], 'nozzle_c': s['nozzle'], 'bed_c': s['bed'], 'light': s['light'], 'error': s['error'], 'can_be_controlled': p['control'], 'can_start_prints': p['can_start'],
                        'filaments': [{k: f[k] for k in ('slot', 'label', 'type', 'name', 'color', 'left')} for f in s['filaments'] if not f['empty']]})
        return [text(out or 'no printer is connected yet: the user adds them on the Workshop page › Printers')]

    def do_printer_camera(self, chat, a):
        p = self._printer(a.get('printer'))
        return [text(f"The camera of {p['name']}, now:"), picture(self.printers.camera(p['id'], time.time() - 3), 'image/jpeg')]

    def do_printer_control(self, chat, a):
        p, act = self._printer(a.get('printer')), str(a.get('action') or '')
        if act not in ('light_on', 'light_off', 'pause', 'resume', 'stop', 'speed'):
            raise DeskError('action: light_on, light_off, pause, resume, stop or speed')
        if act in ('stop', 'resume') and self.engine.conf.get('print_ask', True):
            self._ask(chat, 'printer.' + act, f"{'Stop' if act == 'stop' else 'Continue'} the print on {p['name']}?", f"{p['status']['job']} · {p['status']['percent'] or 0} %",
                      'A stopped print cannot be continued.' if act == 'stop' else 'The printer starts moving again.')
        kind, value = ('light', act == 'light_on') if act.startswith('light') else (act, a.get('value'))
        r = self.printers.act(p['id'], kind, value)
        return [text(f"{p['name']}: done" + ('' if r['confirmed'] else ' (sent; the printer has not confirmed it yet)'))]

    def do_slice(self, chat, a):
        project, p = self._tab(chat, 'model', str(a.get('project') or '')), self._printer(a.get('printer'))
        opts = {k: a[k] for k in ('quality', 'infill', 'supports', 'brim', 'walls', 'plate', 'copies', 'material', 'orient') if a.get(k) is not None}
        d = self.slice_model(project, p['id'], opts, a.get('slots'))
        end = time.time() + 1500
        while time.time() < end and d['state'] in ('running', 'waiting'):
            time.sleep(0.5)
            d = self.printers.slice_public(self.printers.get_slice(d['id']))
        if d['state'] != 'done':
            raise DeskError('slicing failed: ' + (d['error'] or 'no answer'))
        r = d['result']
        return [text({'slice': d['id'], 'for': p['name'], 'time': clock(r.get('seconds')), 'grams': r.get('grams'), 'layers': r.get('layers'), 'settings': {**d['options'], 'preset': (r.get('presets') or {}).get('process')},
                      'filaments': [{'wanted': f.get('wanted'), 'slot': f.get('label') or 'nothing suitable is loaded', 'material': f['type'], 'loaded_color': f['color'], 'good_match': f.get('close', True)} for f in d['filaments']],
                      'used': r.get('filaments'), 'warnings': r.get('warnings')})]

    def do_print_start(self, chat, a):
        svc = self.printers
        done = [d for d in svc.slice_list() if d['state'] == 'done']
        d = svc.slice_public(svc.get_slice(str(a['slice']))) if a.get('slice') else (done[0] if done else None)
        if d is None:
            raise DeskError('slice a model first')
        p = self._printer(a.get('printer') or d.get('printer'))
        plan = svc.check_start(d['id'], p['id'])
        lines = [f"{plan['title']}  →  {p['name']} ({p['model']})", f"{clock(plan['seconds'])} · {plan['grams'] or '?'} g · {plan['layers'] or '?'} layers"]
        lines += [f"{f['type']} {f['color']}  from  {f['label']}" for f in plan['filaments']]
        if self.engine.conf.get('print_ask', True):
            self._ask(chat, 'printer.start', f"Start printing on {p['name']}?", '\n'.join(lines), 'Check that the plate is empty and clean: the printer starts heating and moving at once.')
        r = svc.print(d['id'], p['id'])
        self._show(chat, 'printers', p['id'], p['name'])
        return [text({'started': True, 'on': p['name'], 'note': r.get('note', ''), 'time': clock(plan['seconds'])})]



# The helper inside every live app: its saved state, and what goes wrong in it (sent to the page around it).
APP_HELPER = r'''(function(){var S=__STATE__,L=[],up=function(m){try{parent.postMessage(Object.assign({mona:1},m),'*')}catch(e){}};
window.mona={state:{get:function(){return JSON.parse(JSON.stringify(S))},set:function(v){S=JSON.parse(JSON.stringify(v||{}));up({type:'state',state:S});return S},onChange:function(f){L.push(f)}}};
addEventListener('message',function(e){if(e.source!==parent||!e.data||e.data.mona!==1||e.data.type!=='state')return;S=e.data.state||{};L.forEach(function(f){try{f(window.mona.state.get())}catch(x){report('error',x&&x.stack||x)}})});
try{localStorage.length}catch(e){['localStorage','sessionStorage'].forEach(function(n){var K='$'+n,D=Object.assign({},n==='localStorage'?S[K]:0),keep=function(){if(n==='localStorage'){S[K]=Object.assign({},D);up({type:'state',state:S})}},
T={getItem:function(k){k=String(k);return Object.prototype.hasOwnProperty.call(D,k)?D[k]:null},setItem:function(k,v){D[String(k)]=String(v);keep()},removeItem:function(k){delete D[String(k)];keep()},clear:function(){D={};keep()},key:function(i){return Object.keys(D)[i]||null}};
Object.defineProperty(T,'length',{get:function(){return Object.keys(D).length}});try{Object.defineProperty(window,n,{value:T,configurable:true})}catch(x){}})}
function report(level,text,where){up({type:'log',level:level,text:String(text).slice(0,1500),where:where||''})}
addEventListener('error',function(e){if(e.target&&e.target!==window&&(e.target.src||e.target.href))report('error','could not load '+(e.target.src||e.target.href));else report('error',e.message,(e.filename||'').split('/').pop()+':'+e.lineno+':'+e.colno)},true);
addEventListener('unhandledrejection',function(e){report('error',e.reason&&(e.reason.stack||e.reason.message)||e.reason)});
['error','warn'].forEach(function(k){var o=console[k];console[k]=function(){report(k==='warn'?'warning':'error',Array.prototype.map.call(arguments,function(x){return x&&x.stack||(typeof x==='object'?JSON.stringify(x):x)}).join(' '));o.apply(console,arguments)}});
addEventListener('load',function(){setTimeout(function(){up({type:'log',level:'ready',text:''})},300)});})();'''
