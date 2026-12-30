"""The picture editor's documents (0.32).

A document is a folder ``<root>/<id>/``: ``doc.json`` (the layers, their order and settings, the SVG of the vector and
sketch layers), one PNG per pixel layer (``L_<layer>.png``), the last picture the page made (``flat.png``) and the user's
sketches alone (``sketch.png``), the file as it was the first time (``original.<ext>``) and, before each change by Mona,
a copy to go back to (``history/``).

A document opened from a file (a figure of a LaTeX project, a picture of a presentation or a poster, a file of a
project folder) keeps its id while the file stays where it is: opened again, its layers are there again. Each save
writes the picture back into the file, in its own format (PNG, JPEG, WebP, GIF, BMP, TIFF, PDF, SVG), so the document,
the slide or the poster shows it at once. The sketches for Mona are never written into a file of a document: they are
instructions, not the picture (a picture for a chat keeps them, they are what the user wants to show)."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import secrets
import shutil
import threading
import time
from pathlib import Path

from PIL import Image

from . import ops

FORMATS = {'.png': 'PNG', '.jpg': 'JPEG', '.jpeg': 'JPEG', '.webp': 'WEBP', '.gif': 'GIF', '.bmp': 'BMP', '.tif': 'TIFF',
           '.tiff': 'TIFF', '.pdf': 'PDF', '.svg': 'SVG'}
READABLE = tuple(FORMATS)
MAX_PIXELS = 60_000_000
KINDS = ('raster', 'vector', 'sketch')
HISTORY = 25
Image.MAX_IMAGE_PIXELS = MAX_PIXELS * 2


class ImageError(ValueError):
    pass


def _b64(data, staged: Path | None = None) -> bytes:
    if isinstance(data, (bytes, bytearray)):
        return bytes(data)
    s = str(data or '')
    if s.startswith('staged:') and staged is not None:          # sent before as its own request (a large picture)
        f = staged / ('S_' + ''.join(c for c in s[7:] if c.isalnum() or c == '-')[:40] + '.png')
        if not f.is_file():
            raise ImageError('a picture sent for this save is missing: save again')
        data = f.read_bytes()
        f.unlink()
        return data
    if s.startswith('data:'):
        s = s.split(',', 1)[1]
    try:
        return base64.b64decode(s, validate=False)
    except Exception as exc:                     # noqa: BLE001
        raise ImageError('a picture could not be read') from exc


def _png(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.save(buf, 'PNG', optimize=False, compress_level=4)
    return buf.getvalue()


def _uid() -> str:
    return secrets.token_hex(4)


def _write(path: Path, data: bytes):
    """A new file in place of the old one (never written into: the copies of the history share the old one)."""
    tmp = path.with_name(path.name + '.w')
    tmp.write_bytes(data)
    tmp.replace(path)


def _pixel_files(folder: Path) -> list[Path]:
    """The pixels of the layers (L_) and of their masks (M_)."""
    return [*folder.glob('L_*.png'), *folder.glob('M_*.png')]


def _sha(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


class Images:
    """root: where the documents live; publish(type, **data): the engine's events."""

    def __init__(self, root: Path, publish=None, base=None):
        self.base = base                  # () → the documents folder: a picture inside it has the same id on every device
        self.commands = {}                # request → {'claimed': client, 'done': result}  (Mona running a command of the editor)
        self.catalog = []                 # the editor's commands, as the page last sent them
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.publish = publish or (lambda *a, **k: None)
        self.lock = threading.RLock()
        self.written = {}                 # id → callback after the file was written (set by whoever opened it)
        self.saved = threading.Condition(self.lock)

    # ================================================================ places
    def folder(self, did: str) -> Path:
        did = ''.join(c for c in str(did or '') if c.isalnum() or c in '-_')[:40]
        f = self.root / did
        if not did or not (f / 'doc.json').is_file():
            raise KeyError('no such picture')
        return f

    def load(self, did: str) -> dict:
        return json.loads((self.folder(did) / 'doc.json').read_text(encoding='utf8'))

    def _store(self, folder: Path, doc: dict):
        tmp = folder / 'doc.json.tmp'
        tmp.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf8')
        tmp.replace(folder / 'doc.json')

    def id_for(self, target: Path) -> str:
        """From the path inside the documents folder when the picture is there (the same on the server and on the
        computers that have an offline copy), else from the full path."""
        target = Path(target).resolve()
        key = str(target)
        try:
            base = Path(self.base()).resolve() if self.base else None
            if base and target.is_relative_to(base):
                key = 'docs:' + target.relative_to(base).as_posix()
        except Exception:                                  # noqa: BLE001
            pass
        return 'f' + hashlib.sha1(key.encode('utf8')).hexdigest()[:15]

    # ================================================================ opening
    def open_file(self, target: Path, source: dict, title: str = '', on_written=None, sketch_in_file: bool = False) -> dict:
        """The document of a file (made the first time, or again when the file changed elsewhere since)."""
        target = Path(target).resolve()
        suffix = target.suffix.lower()
        if suffix not in FORMATS:
            raise ImageError('Mona edits PNG, JPEG, WebP, GIF, BMP, TIFF, SVG pictures and one-page PDF figures')
        if not target.is_file():
            raise KeyError('no such picture')
        did = self.id_for(target)
        with self.lock:
            folder = self.root / did
            prev_rev = 0
            if on_written:
                self.written[did] = on_written
            if (folder / 'doc.json').is_file():
                doc = json.loads((folder / 'doc.json').read_text(encoding='utf8'))
                mtime = target.stat().st_mtime
                same = abs(mtime - float(doc.get('file_mtime') or 0)) < 0.002
                if not same and doc.get('file_sha'):                    # copied to another computer: the same bytes
                    same = _sha(target) == doc['file_sha']
                if same or doc.get('pending_write'):
                    doc.update(source=source, target=str(target), file_mtime=mtime)
                    self._store(folder, doc)
                    return self.public(doc)
                self._snapshot(folder, doc, 'the file changed elsewhere')     # the layers made before stay in Undo
                prev_rev = int(doc.get('rev') or 0)
            folder.mkdir(parents=True, exist_ok=True)
            if not (folder / ('original' + suffix)).exists():
                shutil.copy2(target, folder / ('original' + suffix))
            doc = self._from_file(folder, target, source, title or target.name, sketch_in_file)
            doc['target'] = str(target)
            doc['file_mtime'] = target.stat().st_mtime
            doc['file_sha'] = _sha(target)
            doc['rev'] = prev_rev + 1
            self._store(folder, doc)
            return self.public(doc)

    def open_bytes(self, data: bytes, name: str, source: dict, title: str = '') -> dict:
        """A picture on its own (from a chat, or a new one): its file lives in the document's folder."""
        name = Path(name or 'picture.png').name
        suffix = Path(name).suffix.lower()
        if suffix not in FORMATS or suffix == '.pdf':
            name, suffix = Path(name).stem + '.png', '.png'
            data = _png(Image.open(io.BytesIO(data)).convert('RGBA'))
        with self.lock:
            did = 'p' + secrets.token_hex(7)
            folder = self.root / did
            folder.mkdir(parents=True)
            target = folder / ('picture' + suffix)
            target.write_bytes(data)
            shutil.copy2(target, folder / ('original' + suffix))
            doc = self._from_file(folder, target, source, title or name, True)
            doc.update(target=str(target), file_mtime=target.stat().st_mtime, own=True, name=name)
            self._store(folder, doc)
            return self.public(doc)

    def new(self, width: int, height: int, title: str = '', background: str = 'white') -> dict:
        width, height = int(max(1, min(20000, width or 1600))), int(max(1, min(20000, height or 1000)))
        if width * height > MAX_PIXELS:
            raise ImageError('too large: 60 megapixels at most')
        col = ops.colour(background, (255, 255, 255, 255)) if background not in ('', 'none', 'transparent') else (0, 0, 0, 0)
        return self.open_bytes(_png(Image.new('RGBA', (width, height), col)), (title or 'drawing') + '.png', {'kind': 'new'}, title or 'New picture')

    def _from_file(self, folder: Path, target: Path, source: dict, title: str, sketch_in_file: bool) -> dict:
        for f in _pixel_files(folder):
            f.unlink()
        suffix = target.suffix.lower()
        layers = []
        if suffix == '.svg':
            inner, w, hh = ops.inner_svg(target.read_text(encoding='utf8', errors='replace'))
            w, hh = int(round(w or 800)), int(round(hh or 600))
            layers.append({'id': _uid(), 'name': 'Drawing', 'kind': 'vector', 'visible': True, 'opacity': 1, 'blend': 'normal',
                           'locked': False, 'svg': ops.tag_ids(inner, 'o')})
        else:
            im = self._read_picture(target)
            w, hh = im.size
            lid = _uid()
            _write(folder / f'L_{lid}.png', _png(im))
            layers.append({'id': lid, 'name': 'Picture', 'kind': 'raster', 'visible': True, 'opacity': 1, 'blend': 'normal', 'locked': False})
        if w * hh > MAX_PIXELS:
            raise ImageError('This picture is too large to edit here (60 megapixels at most)')
        return {'id': folder.name, 'title': title, 'source': source, 'format': suffix.lstrip('.'), 'width': w, 'height': hh,
                'layers': layers, 'rev': 1, 'flat_rev': 0, 'sketch_in_file': bool(sketch_in_file), 'made': time.time(),
                'changed': time.time(), 'pending_write': False, 'by': 'you'}

    @staticmethod
    def _read_picture(target: Path) -> Image.Image:
        if target.suffix.lower() == '.pdf':
            try:
                from ..documents import render
                import tempfile
                with tempfile.TemporaryDirectory() as tmp:
                    png = Path(tmp) / 'page.png'
                    if render.pdf_to_png(target, png):
                        return Image.open(png).convert('RGBA')
            except Exception:                                # noqa: BLE001
                pass
            raise ImageError('This PDF figure cannot be turned into a picture on this computer (install PyMuPDF or poppler-utils)')
        try:
            with Image.open(target) as im:
                im.seek(0)
                return im.convert('RGBA')
        except Exception as exc:                             # noqa: BLE001
            raise ImageError(f'{target.name} cannot be read as a picture') from exc

    # ================================================================ what the page sees
    def public(self, doc: dict) -> dict:
        folder = self.root / doc['id']
        hist = folder / 'history'
        redo = folder / 'redo'
        return {k: doc.get(k) for k in ('id', 'title', 'source', 'format', 'width', 'height', 'rev', 'flat_rev', 'sketch_in_file',
                                         'pending_write', 'by', 'changed', 'note', 'name', 'dpi')} | {
            'layers': doc['layers'], 'file': Path(doc.get('target') or '').name,
            'can_undo': hist.is_dir() and any(hist.iterdir()), 'can_redo': redo.is_dir() and any(redo.iterdir()),
            'has_original': any(folder.glob('original.*'))}

    def get(self, did: str) -> dict:
        with self.lock:
            return self.public(self.load(did))

    def list(self) -> list[dict]:
        out = []
        for f in self.root.iterdir() if self.root.is_dir() else []:
            try:
                d = json.loads((f / 'doc.json').read_text(encoding='utf8'))
            except (OSError, ValueError):
                continue
            out.append({'id': d['id'], 'title': d.get('title'), 'file': Path(d.get('target') or '').name, 'source': d.get('source'),
                        'width': d.get('width'), 'height': d.get('height'), 'changed': d.get('changed')})
        return sorted(out, key=lambda d: -(d.get('changed') or 0))

    def layer_png(self, did: str, lid: str, mask: bool = False) -> bytes:
        f = self.folder(did) / f'{"M" if mask else "L"}_{"".join(c for c in str(lid) if c.isalnum())}.png'
        if not f.is_file():
            raise KeyError('no such layer')
        return f.read_bytes()

    def flat(self, did: str) -> bytes:
        with self.lock:
            folder = self.folder(did)
            doc = self.load(did)
            if (folder / 'flat.png').is_file() and doc.get('flat_rev') == doc.get('rev'):
                return (folder / 'flat.png').read_bytes()
            return _png(self._composite(folder, doc, with_sketch=True)[0])

    def original(self, did: str) -> tuple[bytes, str]:
        folder = self.folder(did)
        f = next(iter(sorted(folder.glob('original.*'))), None)
        if f is None:
            raise KeyError('no original')
        import mimetypes
        return f.read_bytes(), mimetypes.guess_type(f.name)[0] or 'application/octet-stream'

    # ================================================================ saving (the page)
    def _check_layers(self, layers) -> list[dict]:
        if not isinstance(layers, list) or not layers or len(layers) > 80:
            raise ImageError('a picture has between 1 and 80 layers')
        out, seen = [], set()
        for la in layers:
            if not isinstance(la, dict) or la.get('kind') not in KINDS:
                raise ImageError('unknown kind of layer')
            lid = ''.join(c for c in str(la.get('id') or '') if c.isalnum())[:16] or _uid()
            if lid in seen:
                raise ImageError('two layers have the same id')
            seen.add(lid)
            item = {'id': lid, 'name': str(la.get('name') or 'Layer')[:60], 'kind': la['kind'], 'visible': la.get('visible') is not False,
                    'opacity': max(0.0, min(1.0, float(la.get('opacity', 1)))),
                    'blend': la.get('blend') if la.get('blend') in ops.BLENDS else 'normal', 'locked': bool(la.get('locked'))}
            if la['kind'] != 'raster':
                item['svg'] = ops.clean_svg(la.get('svg') or '')
            elif la.get('mask'):
                item['mask'] = True
            out.append(item)
        return out

    def save(self, did: str, body: dict) -> dict:
        """The page's picture: its layers, the pixels of the layers that changed, the picture it made, the sketches
        alone. Written back into the file unless write is false."""
        with self.lock:
            folder = self.folder(did)
            doc = self.load(did)
            base = body.get('base_rev')
            if base is not None and int(base) != int(doc['rev']):
                return {'conflict': True, 'rev': doc['rev']}
            layers = self._check_layers(body.get('layers'))
            rasters = body.get('rasters') or {}
            if body.get('history', True) and (rasters or layers != doc['layers'] or body.get('width') not in (None, doc['width'])
                                               or body.get('height') not in (None, doc['height'])):
                self._snapshot(folder, doc, str(body.get('label') or 'your change')[:80])   # kept: it can be undone later
            w, hh = int(body.get('width') or doc['width']), int(body.get('height') or doc['height'])
            if w * hh > MAX_PIXELS or w < 1 or hh < 1:
                raise ImageError('too large: 60 megapixels at most')
            for lid, data in rasters.items():
                if lid.startswith('mask:'):
                    mid = lid[5:]
                    if any(la['id'] == mid and la.get('mask') for la in layers):
                        im = Image.open(io.BytesIO(_b64(data, folder))).convert('L')
                        _write(folder / f'M_{mid}.png', _png(im.resize((w, hh)) if im.size != (w, hh) else im))
                    continue
                if not any(la['id'] == lid and la['kind'] == 'raster' for la in layers):
                    continue
                im = Image.open(io.BytesIO(_b64(data, folder))).convert('RGBA')
                if im.size != (w, hh):
                    im = im.resize((w, hh))
                _write(folder / f'L_{lid}.png', _png(im))
            for la in layers:
                if la['kind'] == 'raster' and not (folder / f'L_{la["id"]}.png').is_file():
                    _write(folder / f'L_{la["id"]}.png', _png(Image.new('RGBA', (w, hh), (0, 0, 0, 0))))
            keep = {f'L_{la["id"]}.png' for la in layers if la['kind'] == 'raster'} | {f'M_{la["id"]}.png' for la in layers if la.get('mask')}
            for la in layers:
                if la.get('mask') and not (folder / f'M_{la["id"]}.png').is_file():
                    _write(folder / f'M_{la["id"]}.png', _png(Image.new('L', (w, hh), 255)))
            for f in _pixel_files(folder):
                if f.name not in keep:
                    f.unlink()
            doc.update(layers=layers, width=w, height=hh, rev=int(doc['rev']) + 1, changed=time.time(), by='you',
                       pending_write=False, last_why=str(body.get('label') or 'your change')[:80])
            if body.get('title'):
                doc['title'] = str(body['title'])[:120]
            if body.get('dpi'):
                doc['dpi'] = int(max(1, min(10000, float(body['dpi']))))
            if body.get('flat'):
                (folder / 'flat.png').write_bytes(_b64(body['flat'], folder))
                doc['flat_rev'] = doc['rev']
                doc['flat_has_sketch'] = bool(body.get('flat_has_sketch'))
            if body.get('sketch') is not None:
                if body['sketch']:
                    (folder / 'sketch.png').write_bytes(_b64(body['sketch'], folder))
                elif (folder / 'sketch.png').exists():
                    (folder / 'sketch.png').unlink()
            written = False
            if body.get('write', True) and doc.get('target'):
                written = self._write_target(folder, doc, _b64(body['file'], folder) if body.get('file') else None)
            self._store(folder, doc)
            self.saved.notify_all()
        self.publish('image.changed', image=did, rev=doc['rev'], by='you', client=str(body.get('client') or ''))
        if written:
            self._after_write(did, doc)
        return {'rev': doc['rev'], 'written': written, 'file_mtime': doc.get('file_mtime')}

    def stage(self, did: str, key: str, data: bytes) -> dict:
        """A large picture of a save, sent on its own (no JSON limit); the save names it "staged:<key>"."""
        folder = self.folder(did)
        key = ''.join(c for c in str(key) if c.isalnum() or c == '-')[:40]
        if not key:
            raise ImageError('a key is needed')
        if not bytes(data[:8]).startswith(b'\x89PNG'):
            raise ImageError('send a PNG picture')
        (folder / f'S_{key}.png').write_bytes(data)
        return {'staged': key}

    def _after_write(self, did: str, doc: dict):
        cb = self.written.get(did)
        if cb:
            try:
                cb(doc)
            except Exception:                               # noqa: BLE001
                pass

    # ================================================================ the file
    def _file_layers(self, doc: dict) -> list[dict]:
        return [la for la in doc['layers'] if la.get('visible', True) and (la['kind'] != 'sketch' or doc.get('sketch_in_file'))]

    def _composite(self, folder: Path, doc: dict, with_sketch: bool = False) -> tuple[Image.Image, bool]:
        """The picture made here (no browser): pixel layers, and vector layers when this computer can draw SVG.
        Returns (picture, complete)."""
        size = (int(doc['width']), int(doc['height']))
        parts, complete = [], True
        for la in doc['layers']:
            if not la.get('visible', True):
                continue
            if la['kind'] == 'sketch' and not (with_sketch or doc.get('sketch_in_file')):
                continue
            if la['kind'] == 'raster':
                f = folder / f'L_{la["id"]}.png'
                if f.is_file():
                    im = Image.open(f).convert('RGBA')
                    m = folder / f'M_{la["id"]}.png'
                    if la.get('mask') and m.is_file():
                        from PIL import ImageChops
                        mk = Image.open(m).convert('L').resize(im.size)
                        im.putalpha(ImageChops.multiply(im.getchannel('A'), mk))
                    parts.append((im, la.get('opacity', 1), la.get('blend', 'normal')))
            elif (la.get('svg') or '').strip():
                im = ops.render_svg(la['svg'], size)
                if im is None:
                    complete = False
                else:
                    parts.append((im, la.get('opacity', 1), la.get('blend', 'normal')))
        return ops.composite(size, parts), complete

    def _svg_document(self, folder: Path, doc: dict) -> str:
        w, hh = int(doc['width']), int(doc['height'])
        body = []
        for la in self._file_layers(doc):
            style = f' style="mix-blend-mode:{la["blend"]}"' if la.get('blend', 'normal') != 'normal' else ''
            op = f' opacity="{la["opacity"]:.3g}"' if la.get('opacity', 1) < 1 else ''
            if la['kind'] == 'raster':
                f = folder / f'L_{la["id"]}.png'
                if f.is_file():
                    data = base64.b64encode(f.read_bytes()).decode('ascii')
                    body.append(f'<image x="0" y="0" width="{w}" height="{hh}" href="data:image/png;base64,{data}"{op}{style}/>')
            else:
                body.append(f'<g data-layer="{la["name"]}"{op}{style}>{la.get("svg") or ""}</g>')
        return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{w}" height="{hh}" '
                f'viewBox="0 0 {w} {hh}">\n' + '\n'.join(body) + '\n</svg>\n')

    def _write_target(self, folder: Path, doc: dict, file_b64=None) -> bool:
        """Write the picture into its file: the page's picture (file_b64: the file's layers only) when it sent one,
        else made here. False when it could not be made complete here (vector layers and no SVG drawing): the next
        page that opens the picture writes it."""
        target = Path(doc['target'])
        fmt = FORMATS.get(target.suffix.lower(), 'PNG')
        tmp = target.with_name('.' + target.name + '.mona-tmp')
        if fmt == 'SVG':
            tmp.write_text(self._svg_document(folder, doc), encoding='utf8')
        else:
            if file_b64:
                im = Image.open(io.BytesIO(file_b64)).convert('RGBA')
            else:
                im, complete = self._composite(folder, doc)
                if not complete:
                    doc['pending_write'] = True
                    return False
            if fmt in ('JPEG', 'BMP', 'PDF'):
                bg = Image.new('RGB', im.size, (255, 255, 255))
                bg.paste(im, mask=im.getchannel('A'))
                im = bg
            kw = {'JPEG': {'quality': 95, 'subsampling': 0}, 'WEBP': {'quality': 95}, 'PDF': {'resolution': float(doc.get('dpi') or 300)},
                  'TIFF': {'compression': 'tiff_deflate'}, 'PNG': {'compress_level': 6}}.get(fmt, {})
            if doc.get('dpi') and fmt in ('JPEG', 'PNG', 'TIFF', 'BMP'):
                kw['dpi'] = (int(doc['dpi']), int(doc['dpi']))
            if fmt == 'GIF':
                im = im.convert('RGBA').quantize(255)
            tmp_io = io.BytesIO()
            im.save(tmp_io, fmt, **kw)
            tmp.write_bytes(tmp_io.getvalue())
        tmp.replace(target)
        doc['file_mtime'] = target.stat().st_mtime
        doc['file_sha'] = _sha(target)
        doc['pending_write'] = False
        return True

    def revert(self, did: str) -> dict:
        """The file as it was the first time it was opened here (the layers made since stay in Undo)."""
        with self.lock:
            folder = self.folder(did)
            doc = self.load(did)
            orig = next(iter(sorted(folder.glob('original.*'))), None)
            if orig is None or not doc.get('target'):
                raise ImageError('there is no original to go back to')
            self._snapshot(folder, doc, 'before going back to the original')
            shutil.copy2(orig, doc['target'])
            fresh = self._from_file(folder, Path(doc['target']), doc.get('source') or {}, doc.get('title') or '', doc.get('sketch_in_file'))
            fresh.update(target=doc['target'], file_mtime=Path(doc['target']).stat().st_mtime, rev=int(doc['rev']) + 1, own=doc.get('own'))
            self._store(folder, fresh)
        self.publish('image.changed', image=did, rev=fresh['rev'], by='you', client='')
        self._after_write(did, fresh)
        return self.public(fresh)

    # ================================================================ history (Mona's changes can be undone)
    def _snapshot(self, folder: Path, doc: dict, why: str = '', into: str = 'history', keep_redo: bool = False):
        """The document as it is, kept to go back to (its pixel layers shared with it, not copied: a layer file is
        always replaced, never written into)."""
        hist = folder / into
        hist.mkdir(exist_ok=True)
        snap = hist / f'{time.time():.6f}'
        snap.mkdir()
        for f in _pixel_files(folder):
            try:
                os.link(f, snap / f.name)
            except OSError:
                shutil.copy2(f, snap / f.name)
        (snap / 'doc.json').write_text(json.dumps(doc | {'why': why, 'when': time.time()}, ensure_ascii=False), encoding='utf8')
        for old in sorted(hist.iterdir())[:-HISTORY]:
            shutil.rmtree(old, ignore_errors=True)
        if into == 'history' and not keep_redo:
            shutil.rmtree(folder / 'redo', ignore_errors=True)        # a new change: what was undone is gone
        return snap

    def _restore_snap(self, folder: Path, snap: Path, doc: dict) -> dict:
        back = json.loads((snap / 'doc.json').read_text(encoding='utf8'))
        for f in _pixel_files(folder):
            f.unlink()
        for f in _pixel_files(snap):
            try:
                os.link(f, folder / f.name)
            except OSError:
                shutil.copy2(f, folder / f.name)
        for k in ('why', 'when'):
            back.pop(k, None)
        back.update(rev=int(doc['rev']) + 1, target=doc.get('target'), source=doc.get('source'), changed=time.time(),
                    flat_rev=0, own=doc.get('own'))
        return back

    def history(self, did: str) -> list[dict]:
        """The versions kept (latest first): when, what came after, by whom."""
        folder = self.folder(did)
        out = []
        for into in ('history', 'redo'):
            d = folder / into
            for snap in sorted(d.iterdir(), reverse=True) if d.is_dir() else []:
                try:
                    j = json.loads((snap / 'doc.json').read_text(encoding='utf8'))
                except (OSError, ValueError):
                    continue
                out.append({'id': f'{into}-{snap.name}', 'when': j.get('when') or float(snap.name), 'why': j.get('why') or '',
                            'by': j.get('by') or 'you', 'layers': len(j.get('layers') or []), 'width': j.get('width'),
                            'height': j.get('height'), 'undone': into == 'redo'})
        return out

    def snapshot_png(self, did: str, sid: str) -> bytes:
        folder = self.folder(did)
        into, _, name = str(sid).partition('-')
        snap = folder / ('redo' if into == 'redo' else 'history') / ''.join(c for c in name if c.isdigit() or c == '.')
        if not (snap / 'doc.json').is_file():
            raise KeyError('no such version')
        j = json.loads((snap / 'doc.json').read_text(encoding='utf8'))
        im, _ = self._composite(snap, j)
        im.thumbnail((360, 360))
        return _png(im)

    def restore(self, did: str, sid: str, client: str = '') -> dict:
        """Go back to a version kept (the picture as it is now is kept too, so nothing is lost)."""
        with self.lock:
            folder = self.folder(did)
            into, _, name = str(sid).partition('-')
            snap = folder / ('redo' if into == 'redo' else 'history') / ''.join(c for c in name if c.isdigit() or c == '.')
            if not (snap / 'doc.json').is_file():
                raise ImageError('this version is not kept any more')
            doc = self.load(did)
            self._snapshot(folder, doc, 'before going back to an older version')
            back = self._restore_snap(folder, snap, doc)
            back['by'] = 'you'
            written = bool(back.get('target')) and self._write_target(folder, back)
            self._store(folder, back)
            self.saved.notify_all()
        self.publish('image.changed', image=did, rev=back['rev'], by='undo', client=client)
        if written:
            self._after_write(did, back)
        return self.public(back)

    def undo(self, did: str, client: str = '', redo: bool = False) -> dict:
        """One step back (or forward again) in the versions kept — also days later, on any device."""
        with self.lock:
            folder = self.folder(did)
            hist = folder / ('redo' if redo else 'history')
            snaps = sorted(hist.iterdir()) if hist.is_dir() else []
            if not snaps:
                raise ImageError('nothing to redo' if redo else 'nothing to undo')
            snap = snaps[-1]
            doc = self.load(did)
            self._snapshot(folder, doc, doc.get('last_why') or 'a change', into='history' if redo else 'redo', keep_redo=True)
            why = json.loads((snap / 'doc.json').read_text(encoding='utf8')).get('why') or ''
            back = self._restore_snap(folder, snap, doc)
            back['by'] = 'you'
            back['last_why'] = why
            shutil.rmtree(snap, ignore_errors=True)
            written = bool(back.get('target')) and self._write_target(folder, back)
            self._store(folder, back)
            self.saved.notify_all()
        self.publish('image.changed', image=did, rev=back['rev'], by='undo', client=client)
        if written:
            self._after_write(did, back)
        return self.public(back)

    # ================================================================ Mona's changes
    def edit(self, did: str, steps: list, by: str = 'mona', roots=None) -> dict:
        """Apply Mona's steps (see ``ops`` and the tool's description) as one change the user can undo."""
        if not isinstance(steps, list) or not steps:
            raise ImageError('give the steps as a list, e.g. [{"op": "draw", "svg": "…"}]')
        with self.lock:
            folder = self.folder(did)
            doc = self.load(did)
            self._snapshot(folder, doc, 'before Mona changed it')
            notes = []
            try:
                for st in steps[:60]:
                    if not isinstance(st, dict) or not st.get('op'):
                        raise ImageError('each step is an object with "op"')
                    notes.append(self._step(folder, doc, st, roots))
            except Exception:
                snap = sorted((folder / 'history').iterdir())[-1]           # nothing half done
                for f in _pixel_files(folder):
                    f.unlink()
                for f in _pixel_files(snap):
                    shutil.copy2(f, folder / f.name)
                shutil.rmtree(snap, ignore_errors=True)
                raise
            doc.update(rev=int(doc['rev']) + 1, changed=time.time(), by=by)
            written = bool(doc.get('target')) and self._write_target(folder, doc)
            self._store(folder, doc)
        self.publish('image.changed', image=did, rev=doc['rev'], by=by, client='')
        if written:
            self._after_write(did, doc)
        return {'rev': doc['rev'], 'notes': [n for n in notes if n], 'written': written}

    def _layer(self, doc: dict, wanted, kind=None, make: str = '') -> dict:
        if wanted not in (None, ''):
            for la in doc['layers']:
                if str(wanted) in (la['id'], la['name']):
                    return la
            if not make:
                raise ImageError(f'there is no layer “{wanted}”; the layers are {[la["name"] for la in doc["layers"]]}')
        kinds = (kind,) if isinstance(kind, str) else (kind or KINDS)
        if not make:
            for la in reversed(doc['layers']):
                if la['kind'] in kinds and la.get('visible', True):
                    return la
            for la in reversed(doc['layers']):
                if la['kind'] in kinds:
                    return la
        la = {'id': _uid(), 'name': str(wanted or make)[:60], 'kind': kind if isinstance(kind, str) else 'vector', 'visible': True,
              'opacity': 1, 'blend': 'normal', 'locked': False}
        if la['kind'] != 'raster':
            la['svg'] = ''
        above = max([i for i, x in enumerate(doc['layers']) if x['kind'] != 'sketch'] or [len(doc['layers']) - 1])
        doc['layers'].insert(above + 1, la)
        return la

    def _pixels(self, folder: Path, doc: dict, la: dict) -> Image.Image:
        f = folder / f'L_{la["id"]}.png'
        return Image.open(f).convert('RGBA') if f.is_file() else Image.new('RGBA', (doc['width'], doc['height']), (0, 0, 0, 0))

    def _tx(self, folder: Path, doc: dict, la: dict, fn):
        """Change the pixels of a layer, and its mask the same way (crop, rotate, flip, resize)."""
        self._put(folder, la, fn(self._pixels(folder, doc, la)))
        m = folder / f'M_{la["id"]}.png'
        if la.get('mask') and m.is_file():
            _write(m, _png(fn(Image.open(m).convert('L'))))

    def _put(self, folder: Path, la: dict, im: Image.Image):
        _write(folder / f'L_{la["id"]}.png', _png(im))

    def _rasters(self, doc):
        return [la for la in doc['layers'] if la['kind'] == 'raster']

    def _step(self, folder: Path, doc: dict, st: dict, roots) -> str:
        op = st['op']
        W, H = int(doc['width']), int(doc['height'])
        if op == 'draw':
            svg = ops.clean_svg(st.get('svg') or '')
            if not svg:
                raise ImageError('draw needs "svg"')
            la = self._layer(doc, st.get('layer') or '', 'vector', make=st.get('layer') or 'Mona')
            if la['kind'] == 'raster':
                raise ImageError('draw goes on a vector layer (give another layer, or none)')
            n = len(ops.svg_ids(la.get('svg', ''))) + 1
            la['svg'] = (la.get('svg') or '') + ops.tag_ids(svg, f'm{_uid()}-')
            return f'drawn on layer “{la["name"]}”' if n else ''
        if op in ('hide_sketch', 'clear_sketch'):
            hit = [la for la in doc['layers'] if la['kind'] == 'sketch']
            for la in hit:
                if op == 'clear_sketch':
                    la['svg'] = ''
                la['visible'] = False
            return f'{len(hit)} sketch layer(s) ' + ('emptied' if op == 'clear_sketch' else 'hidden (the user can show them again)')
        if op == 'remove':
            ids = st.get('ids') or []
            for la in doc['layers']:
                if la['kind'] != 'raster':
                    la['svg'] = ops.remove_ids(la.get('svg') or '', ids)
            return ''
        if op == 'layer':
            la = self._layer(doc, st.get('layer'))
            if st.get('delete'):
                if len(doc['layers']) == 1:
                    raise ImageError('the last layer stays')
                doc['layers'].remove(la)
                return f'layer “{la["name"]}” deleted'
            for k in ('name', 'visible', 'opacity', 'blend', 'locked'):
                if k in st:
                    la[k] = st[k] if k != 'opacity' else max(0.0, min(1.0, float(st[k])))
            if 'svg' in st and la['kind'] != 'raster':
                la['svg'] = ops.tag_ids(ops.clean_svg(st['svg']), f'm{_uid()}-')
            if st.get('to') in ('top', 'bottom'):
                doc['layers'].remove(la)
                doc['layers'].insert(len(doc['layers']) if st['to'] == 'top' else 0, la)
            return ''
        if op == 'new_layer':
            la = self._layer(doc, None, st.get('kind') if st.get('kind') in KINDS else 'raster', make=st.get('name') or 'Layer')
            if la['kind'] == 'raster':
                self._put(folder, la, Image.new('RGBA', (W, H), ops.colour(st.get('fill'), (0, 0, 0, 0)) if st.get('fill') else (0, 0, 0, 0)))
            return f'new layer “{la["name"]}” (id {la["id"]})'
        region = ops._region_args(st)
        mask = ops.mask_for((W, H), **region) if ops._has_region(st) else None
        if op in ('adjust', 'filter', 'heal', 'fill', 'erase'):
            la = self._layer(doc, st.get('layer'), 'raster')
            if la['kind'] != 'raster':
                raise ImageError(f'{op} works on a pixel layer')
            im = self._pixels(folder, doc, la)
            if op == 'adjust':
                new = ops.adjust(im, {k: v for k, v in st.items() if k not in ('box', 'polygon', 'ellipse')})
            elif op == 'filter':
                new = ops.filter_(im, st)
            elif op == 'heal':
                if mask is None:
                    raise ImageError('heal needs the region: box [x0, y0, x1, y1], polygon [[x, y], …] or ellipse, in pixels')
                new = ops.heal(im, mask)
                mask = None
            elif op == 'fill':
                new = Image.new('RGBA', im.size, ops.colour(st.get('color') or st.get('colour'), (255, 255, 255, 255)))
                if mask is None:
                    raise ImageError('fill needs the region (box, polygon or ellipse)')
            else:
                new = Image.new('RGBA', im.size, (0, 0, 0, 0))
                if mask is None:
                    raise ImageError('erase needs the region (box, polygon or ellipse)')
            self._put(folder, la, ops.masked(im, new, mask))
            return ''
        if op == 'crop':
            box = [int(round(float(v))) for v in (st.get('box') or [])[:4]]
            if len(box) != 4:
                raise ImageError('crop needs box [x0, y0, x1, y1] in pixels')
            x0, y0, x1, y1 = max(0, min(box[0], box[2])), max(0, min(box[1], box[3])), min(W, max(box[0], box[2])), min(H, max(box[1], box[3]))
            if x1 - x0 < 1 or y1 - y0 < 1:
                raise ImageError('the crop box is empty')
            for la in doc['layers']:
                if la['kind'] == 'raster':
                    self._tx(folder, doc, la, lambda im: im.crop((x0, y0, x1, y1)))
                else:
                    la['svg'] = ops.wrap(la.get('svg') or '', f'translate({-x0} {-y0})')
            doc['width'], doc['height'] = x1 - x0, y1 - y0
            return f'cropped to {x1 - x0} × {y1 - y0}'
        if op == 'rotate':
            ang = int(float(st.get('angle') or 0)) % 360
            if ang not in (90, 180, 270):
                raise ImageError('rotate takes 90, 180 or 270 (clockwise)')
            tr = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}[ang]
            svg_t = {90: f'translate({H} 0) rotate(90)', 180: f'translate({W} {H}) rotate(180)', 270: f'translate(0 {W}) rotate(-90)'}[ang]
            for la in doc['layers']:
                if la['kind'] == 'raster':
                    self._tx(folder, doc, la, lambda im: im.transpose(tr))
                else:
                    la['svg'] = ops.wrap(la.get('svg') or '', svg_t)
            if ang != 180:
                doc['width'], doc['height'] = H, W
            return ''
        if op == 'flip':
            horiz = str(st.get('axis') or 'h').startswith('h')
            for la in doc['layers']:
                if la['kind'] == 'raster':
                    self._tx(folder, doc, la, lambda im: im.transpose(Image.Transpose.FLIP_LEFT_RIGHT if horiz else Image.Transpose.FLIP_TOP_BOTTOM))
                else:
                    la['svg'] = ops.wrap(la.get('svg') or '', f'translate({W} 0) scale(-1 1)' if horiz else f'translate(0 {H}) scale(1 -1)')
            return ''
        if op == 'resize':
            nw, nh = int(st.get('width') or 0), int(st.get('height') or 0)
            if nw <= 0 and nh <= 0:
                raise ImageError('resize needs width and/or height in pixels')
            nw = nw or round(W * nh / H)
            nh = nh or round(H * nw / W)
            if nw * nh > MAX_PIXELS:
                raise ImageError('too large: 60 megapixels at most')
            for la in doc['layers']:
                if la['kind'] == 'raster':
                    self._tx(folder, doc, la, lambda im: im.resize((nw, nh), Image.LANCZOS))
                else:
                    la['svg'] = ops.wrap(la.get('svg') or '', f'scale({nw / W:.6g} {nh / H:.6g})')
            doc['width'], doc['height'] = nw, nh
            return f'resized to {nw} × {nh}'
        if op in ('place', 'replace'):
            from .. import policy
            p = Path(str(st.get('file') or '')).expanduser()
            if not p.is_absolute() or not p.is_file():
                raise ImageError(f'{op} needs "file", the full path of a picture')
            if roots is not None and not policy.inside(str(p.resolve()), roots):
                raise ImageError('this file cannot be read from here')
            src = self._read_picture(p)
            if op == 'replace':
                la = self._layer(doc, st.get('layer'), 'raster')
                if la['kind'] != 'raster':
                    raise ImageError('replace works on a pixel layer')
                if src.size != (W, H) and st.get('fit_canvas', True) is not False and not st.get('keep_size'):
                    for other in self._rasters(doc):
                        if other is not la:
                            self._put(folder, other, self._pixels(folder, doc, other).resize(src.size, Image.LANCZOS))
                    doc['width'], doc['height'] = src.size
                    W, H = src.size
                self._put(folder, la, src if src.size == (W, H) else src.resize((W, H), Image.LANCZOS))
                return f'layer “{la["name"]}” replaced by {p.name}'
            x, y = float(st.get('x') or 0), float(st.get('y') or 0)
            w = float(st.get('width') or 0) or src.width
            hh = float(st.get('height') or 0) or (src.height * w / src.width)
            canvas = Image.new('RGBA', (W, H), (0, 0, 0, 0))
            canvas.paste(src.resize((max(1, round(w)), max(1, round(hh))), Image.LANCZOS), (round(x), round(y)))
            la = self._layer(doc, None, 'raster', make=st.get('name') or p.stem)
            self._put(folder, la, canvas)
            return f'placed {p.name} on a new layer “{la["name"]}”'
        raise ImageError(f'unknown op “{op}”')

    # ================================================================ Mona using the editor's own commands
    def set_catalog(self, items) -> dict:
        if isinstance(items, list) and items:
            self.catalog = [i for i in items if isinstance(i, dict) and i.get('id')][:600]
        return {'commands': len(self.catalog)}

    def run_command(self, did: str, command: str, params: dict | None = None, seconds: float = 45.0) -> dict:
        """Ask a page that shows the picture to run one of its commands (every tool of the editor), wait for it."""
        self.folder(did)
        req = secrets.token_hex(6)
        with self.saved:
            self.commands[req] = {'claimed': '', 'done': None}
        self.publish('image.command', image=did, request=req, command=str(command), params=params or {})
        end = time.time() + seconds
        with self.saved:
            while self.commands[req]['done'] is None:
                left = end - time.time()
                if left <= 0:
                    claimed = self.commands.pop(req)['claimed']
                    raise ImageError('the picture editor did not answer: ' + ('it is still working on it' if claimed else
                                     'open the picture beside the chat (image_open, or the user opens it) so its tools can be used'))
                self.saved.wait(min(left, 0.5))
            return self.commands.pop(req)['done']

    def claim(self, req: str, client: str) -> dict:
        with self.saved:
            c = self.commands.get(req)
            if not c or c['claimed']:
                return {'ok': False}
            c['claimed'] = client or '?'
            return {'ok': True}

    def command_done(self, req: str, result: dict) -> dict:
        with self.saved:
            c = self.commands.get(req)
            if c is not None:
                c['done'] = {'ok': bool(result.get('ok')), 'error': str(result.get('error') or ''), 'note': str(result.get('note') or ''),
                             'rev': result.get('rev')}
                self.saved.notify_all()
        return {'ok': True}

    # ================================================================ what Mona sees
    def wait_drawn(self, did: str, rev: int, seconds: float = 8.0) -> bool:
        """Wait until a page showing the picture has drawn this version (vector layers are drawn by the page)."""
        end = time.time() + seconds
        with self.saved:
            while True:
                doc = self.load(did)
                if int(doc.get('flat_rev') or 0) >= rev or int(doc['rev']) > rev:
                    return True
                left = end - time.time()
                if left <= 0:
                    return False
                self.saved.wait(min(left, 0.5))

    def look(self, did: str, region=None) -> tuple[str, list[tuple[bytes, str]]]:
        """(text, [(picture, mime)]): the picture now, the user's sketches over a pale copy of it, the layers."""
        with self.lock:
            folder = self.folder(did)
            doc = self.load(did)
            fresh = (folder / 'flat.png').is_file() and doc.get('flat_rev') == doc.get('rev')
            if fresh:
                im = Image.open(folder / 'flat.png').convert('RGBA')
                complete = True
            else:
                im, complete = self._composite(folder, doc, with_sketch=False)
            sketch = None
            sketches = [la for la in doc['layers'] if la['kind'] == 'sketch' and la.get('visible', True) and (la.get('svg') or '').strip()]
            if sketches and (folder / 'sketch.png').is_file():
                sk = Image.open(folder / 'sketch.png').convert('RGBA')
                if sk.size == im.size:
                    pale = Image.blend(Image.new('RGBA', im.size, (255, 255, 255, 255)), Image.alpha_composite(Image.new('RGBA', im.size, (255, 255, 255, 255)), im), 0.45)
                    sketch = Image.alpha_composite(pale, sk)
        pics = []

        def jpeg(p: Image.Image, limit=1600) -> bytes:
            p = p.copy()
            if region:
                x0, y0, x1, y1 = (float(v) for v in region[:4])
                p = p.crop((int(x0), int(y0), int(x1), int(y1)))
            p.thumbnail((limit, limit))
            bg = Image.new('RGB', p.size, (255, 255, 255))
            bg.paste(p, mask=p.getchannel('A'))
            buf = io.BytesIO()
            bg.save(buf, 'JPEG', quality=88)
            return buf.getvalue()
        pics.append((jpeg(im), 'image/jpeg'))
        if sketch is not None:
            pics.append((jpeg(sketch), 'image/jpeg'))
        lines = [f'Picture “{doc.get("title")}” ({doc["id"]}): {doc["width"]} × {doc["height"]} px, file {Path(doc.get("target") or "").name or "—"} '
                 f'({doc.get("format")}), version {doc["rev"]}.',
                 'Coordinates are pixels of the picture, (0, 0) at the top left.']
        if not complete:
            lines.append('(This computer cannot draw the vector layers itself: the first picture shows the pixel layers only; open the picture '
                         'beside the chat to see everything.)')
        lines.append('Layers, bottom first:')
        for la in doc['layers']:
            extra = ''
            if la['kind'] != 'raster':
                ids = ops.svg_ids(la.get('svg') or '')
                extra = f', {len(ids)} shape(s)' + (f' (data-id {", ".join(ids[:30])})' if ids else '')
            lines.append(f'- {la["name"]} (id {la["id"]}, {la["kind"]}{"" if la.get("visible", True) else ", hidden"}'
                         f'{"" if la.get("opacity", 1) == 1 else ", opacity " + str(round(la["opacity"], 2))}{extra})')
        if sketch is not None:
            lines.append('The second picture shows the user’s sketches (layers of kind sketch, in their own colour) over a pale copy of the picture: '
                         'they say what the user wants. Do it properly on the other layers (draw clean shapes and text with op draw, heal what '
                         'must disappear, place a picture you made…), then hide the sketches with op hide_sketch.')
            svg = '\n'.join(la.get('svg') or '' for la in sketches)
            lines.append('The sketch strokes (SVG, picture pixels): ' + svg[:6000])
        return '\n'.join(lines), pics
