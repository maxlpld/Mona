"""The PDF page (0.24): your PDFs and pictures in one folder (``<default folder>/PDF``), with every tool of
``agent_hub.doctools`` — merge, split, keep or delete pages, rotate, compress, protect, unlock, title and author,
pictures to PDF, pages to pictures, text — without making a note first. Mixed into ``engine.api.Api``; documented
in docs/API.md.

GET    /api/v1/pdf                         {root, files: [{name, kind, size, modified, pages}], ops}
GET    /api/v1/pdf/file?name=…             the file
POST   /api/v1/pdf/import?name=…           a file as the body (PDF, picture; Office, Markdown and text become PDF)
POST   /api/v1/pdf/run                     {op, files: [names], args, replace} → {created: [names], text}
POST   /api/v1/pdf/rename                  {name, to}
DELETE /api/v1/pdf/file?name=…             moved to .trash in the PDF folder
POST   /api/v1/pdf/from-note               {note} a file of Notes copied here
"""
from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

PICTURES = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.tif', '.tiff'}
TEXTS = {'.md', '.markdown', '.txt'}
MAX_FILE = 5 * 1024 ** 3        # 0.31.4: 5 GB


def pdf_root(documents) -> Path:
    from ..documents import settings
    root = settings.documents_home(documents.conf()) / 'PDF'
    root.mkdir(parents=True, exist_ok=True)
    return root


def safe(name: str) -> str:
    base = Path(str(name or '').replace('\\', '/')).name
    base = re.sub(r'[<>:"|?*\x00-\x1f]', '_', base).strip(' .')
    return base[:150] or 'file.pdf'


def unique(root: Path, name: str) -> Path:
    target = root / safe(name)
    stem, suffix = target.stem, target.suffix
    n = 2
    while target.exists():
        target = root / f'{stem} ({n}){suffix}'
        n += 1
    return target


def kind_of(path: Path) -> str:
    s = path.suffix.lower()
    return 'pdf' if s == '.pdf' else 'image' if s in PICTURES else 'other'


class PdfRoutes:
    def pdf_routes(self, r):
        b = '/api/v1/pdf'
        r('GET', b, self.pdf_list)
        r('GET', b + '/file', self.pdf_file)
        r('POST', b + '/import', self.pdf_import)
        r('POST', b + '/run', self.pdf_run)
        r('POST', b + '/rename', self.pdf_rename)
        r('POST', b + '/from-note', self.pdf_from_note)
        r('DELETE', b + '/file', self.pdf_delete)

    def _pdf_root(self) -> Path:
        return pdf_root(self.engine.documents)

    def _pdf_path(self, name: str) -> Path:
        root = self._pdf_root()
        p = (root / safe(name)).resolve()
        if p.parent != root.resolve() or not p.is_file():
            raise KeyError('no such file')
        return p

    def _pdf_changed(self, **extra):
        try:
            self.engine.events.publish('pdf.changed', **extra)
        except Exception:
            pass

    def pdf_list(self, q):
        from .. import doctools
        root = self._pdf_root()
        files = []
        for p in sorted(root.iterdir(), key=lambda p: -p.stat().st_mtime):
            if not p.is_file() or p.name.startswith('.') or kind_of(p) == 'other':
                continue
            st = p.stat()
            entry = {'name': p.name, 'kind': kind_of(p), 'size': st.st_size, 'modified': st.st_mtime, 'pages': None}
            if entry['kind'] == 'pdf' and st.st_size < 60_000_000:
                try:
                    info = doctools.pdf_info(p.read_bytes())
                    entry['pages'] = info.get('pages')
                    entry['encrypted'] = info.get('encrypted', False)
                    entry['title'] = info.get('title', '')
                except Exception:
                    entry['pages'] = None
            files.append(entry)
        ops = [o for o in doctools.describe() if o['on'] in ('pdf', 'image') and o['op'] not in ('pdf.annotate',)]
        return {'root': str(root), 'files': files, 'ops': ops, 'tools': doctools.available()}

    def pdf_file(self, q):
        p = self._pdf_path(q.q('name'))
        mime = 'application/pdf' if p.suffix.lower() == '.pdf' else \
            {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.gif': 'image/gif'}.get(
                p.suffix.lower(), 'application/octet-stream')
        return 200, p.read_bytes(), mime

    def pdf_import(self, q):
        from .. import doctools
        body = q.body if isinstance(q.body, dict) else {}
        data = body.get('_raw')
        if data is None:
            raise ValueError('send the file as the request body')
        if len(data) > MAX_FILE:
            raise ValueError('this file is too large')
        name = safe(q.q('name', 'file.pdf'))
        suffix = Path(name).suffix.lower()
        root = self._pdf_root()
        try:
            if suffix == '.pdf' or suffix in PICTURES:
                target = unique(root, name)
                target.write_bytes(data)
            elif suffix in doctools.OFFICE or suffix in TEXTS:
                op = 'text.pdf' if suffix in TEXTS else 'doc.pdf'
                result = doctools.run(op, data, name, {})
                out_name, blob = result['files'][0]
                target = unique(root, out_name)
                target.write_bytes(blob)
            else:
                raise ValueError('a PDF, a picture, an Office document or a text file')
        except doctools.ToolError as exc:
            raise ValueError(str(exc)) from exc
        self._pdf_changed(name=target.name)
        return {'name': target.name}

    def pdf_run(self, q):
        """One tool on one file or several (merge, pictures to PDF): the results are new files beside them, or the
        file itself when ``replace`` is set and the tool works in place (rotate, compress …)."""
        from .. import doctools
        body = q.body if isinstance(q.body, dict) else {}
        op = str(body.get('op') or '')
        names = [str(n) for n in (body.get('files') or [])]
        if op not in doctools.OPERATIONS:
            raise ValueError('choose a tool')
        if not names:
            raise ValueError('choose a file')
        paths = [self._pdf_path(n) for n in names]
        args = dict(body.get('args') or {})
        if not body.get('replace'):
            args['as_new'] = True
        datas = [p.read_bytes() for p in paths]
        try:
            result = doctools.run(op, datas[0], paths[0].name, args, datas[1:])
        except doctools.ToolError as exc:
            raise ValueError(str(exc)) from exc
        root = self._pdf_root()
        created = []
        wanted = safe(str(body.get('name') or '')) if body.get('name') else ''
        for i, (fname, blob) in enumerate(result.get('files') or []):
            if result.get('in_place') and body.get('replace') and i == 0:
                temp = paths[0].with_name(paths[0].name + '.part')
                temp.write_bytes(blob)
                temp.replace(paths[0])
                created.append(paths[0].name)
                continue
            out = fname
            if wanted and i == 0:
                out = wanted if Path(wanted).suffix else wanted + Path(fname).suffix
            target = unique(root, out)
            target.write_bytes(blob)
            created.append(target.name)
        self._pdf_changed(created=created)
        return {'created': created, 'text': result.get('text', ''), 'in_place': bool(result.get('in_place'))}

    def pdf_rename(self, q):
        p = self._pdf_path(str(q.get('name', '')))
        to = safe(str(q.get('to', '')))
        if not Path(to).suffix:
            to += p.suffix
        target = p.with_name(to)
        if target.exists() and target != p:
            raise ValueError('a file of that name is already there')
        p.rename(target)
        self._pdf_changed(name=target.name)
        return {'name': target.name}

    def pdf_delete(self, q):
        p = self._pdf_path(q.q('name'))
        trash = self._pdf_root() / '.trash'
        trash.mkdir(exist_ok=True)
        shutil.move(str(p), str(unique(trash, time.strftime('%Y%m%d-%H%M%S ') + p.name)))
        self._pdf_changed(removed=p.name)
        return {'removed': p.name}

    def pdf_from_note(self, q):
        """A file kept in Notes (a PDF or a picture) copied to the PDF page."""
        nid = str(q.get('note', ''))
        note = self._notes().raw(nid)
        if note.get('kind') != 'file':
            raise ValueError('this note is not a file')
        data = self._notes().files.read(nid)
        name = (note.get('file') or {}).get('name') or (note.get('title') or 'file') + '.pdf'
        target = unique(self._pdf_root(), name)
        target.write_bytes(data)
        self._pdf_changed(name=target.name)
        return {'name': target.name}
