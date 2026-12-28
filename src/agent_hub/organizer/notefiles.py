"""Files kept as notes (0.15): a PDF, an image or any other file, stored on the engine next to ``notes.json``
(``note-files/<note id>/``), so every device opens, reads, highlights and changes the same file (Qt-free).

Per note: ``current`` (the file), up to :data:`KEEP` earlier versions (``v1``, ``v2`` … for Undo after a change made
by hand or by Mona) and ``text.txt`` (the text read from the file, for search and for the assistant).
"""
from __future__ import annotations

import hashlib
import mimetypes
import re
import shutil
import threading
from pathlib import Path

MAX_FILE = 5 * 1024 ** 3        # 0.31.4 (asked for): 5 GB, the engine's request limit
KEEP = 5                       # earlier versions kept for Undo
TEXT_LIMIT = 400_000

MIME = {'.pdf': 'application/pdf', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
        '.webp': 'image/webp', '.gif': 'image/gif', '.bmp': 'image/bmp', '.tif': 'image/tiff', '.tiff': 'image/tiff',
        '.svg': 'image/svg+xml', '.txt': 'text/plain', '.md': 'text/markdown', '.csv': 'text/csv',
        '.json': 'application/json', '.html': 'text/html', '.zip': 'application/zip', '.mp3': 'audio/mpeg',
        '.wav': 'audio/wav', '.m4a': 'audio/mp4', '.ogg': 'audio/ogg', '.mp4': 'video/mp4', '.webm': 'video/webm',
        '.mov': 'video/quicktime', '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        '.pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
        '.odt': 'application/vnd.oasis.opendocument.text', '.ods': 'application/vnd.oasis.opendocument.spreadsheet'}
TEXT_NOTE = {'.md': 'md', '.markdown': 'md', '.txt': 'txt', '.text': 'txt', '.log': 'txt'}


def mime_of(name: str) -> str:
    ext = Path(str(name)).suffix.lower()
    return MIME.get(ext) or mimetypes.guess_type(str(name))[0] or 'application/octet-stream'


def clean_name(name: str, fallback: str = 'file') -> str:
    name = Path(str(name or '').replace('\\', '/')).name
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*]+', '_', name).strip(' .')[:160]
    return name or fallback


def text_kind(name: str, data: bytes) -> str | None:
    """'md' or 'txt' when the file should become a text note (editable in the note editor), else None."""
    kind = TEXT_NOTE.get(Path(str(name)).suffix.lower())
    if kind is None or len(data) > 1_000_000:
        return None
    try:
        data.decode('utf-8')
    except UnicodeDecodeError:
        return None
    return kind


def decode_text(data: bytes) -> str:
    text = data.decode('utf-8')
    return text[1:] if text.startswith('﻿') else text


class NoteFiles:
    def __init__(self, root: Path):
        self.root = Path(root) / 'note-files'
        self._lock = threading.RLock()

    def folder(self, note_id: str) -> Path:
        if not re.fullmatch(r'[A-Za-z0-9_\-]{1,80}', str(note_id)):
            raise KeyError('no such note')
        return self.root / note_id

    def path(self, note_id: str) -> Path:
        p = self.folder(note_id) / 'current'
        if not p.is_file():
            raise KeyError('this note has no file')
        return p

    def read(self, note_id: str) -> bytes:
        return self.path(note_id).read_bytes()

    def meta_for(self, name: str, data: bytes, rev: int = 1) -> dict:
        return {'name': clean_name(name), 'mime': mime_of(name), 'size': len(data), 'ext': Path(clean_name(name)).suffix.lower(),
                'sha': hashlib.sha256(data).hexdigest()[:16], 'rev': rev}

    def put(self, note_id: str, name: str, data: bytes) -> dict:
        if len(data) > MAX_FILE:
            raise ValueError('the file is too large (at most 5 GB)')
        with self._lock:
            folder = self.folder(note_id)
            folder.mkdir(parents=True, exist_ok=True)
            tmp = folder / 'current.part'
            tmp.write_bytes(data)
            tmp.replace(folder / 'current')
            self._write_text(note_id, name)
        return self.meta_for(name, data)

    def replace(self, note_id: str, name: str, data: bytes, rev: int) -> dict:
        """A new version of the file; the one before stays for Undo."""
        if len(data) > MAX_FILE:
            raise ValueError('the file is too large (at most 5 GB)')
        with self._lock:
            folder = self.folder(note_id)
            current = self.path(note_id)
            for i in range(KEEP, 0, -1):                       # v1 is the newest earlier version
                older = folder / f'v{i}'
                if older.exists():
                    if i == KEEP:
                        older.unlink()
                    else:
                        older.replace(folder / f'v{i + 1}')
                    names = folder / f'v{i}.name'
                    if names.exists():
                        if i == KEEP:
                            names.unlink()
                        else:
                            names.replace(folder / f'v{i + 1}.name')
            shutil.copyfile(current, folder / 'v1')
            (folder / 'v1.name').write_text(self._name(note_id), encoding='utf8')
            tmp = folder / 'current.part'
            tmp.write_bytes(data)
            tmp.replace(current)
            (folder / 'current.name').write_text(clean_name(name), encoding='utf8')
            self._write_text(note_id, name)
        return self.meta_for(name, data, rev)

    def undo(self, note_id: str, rev: int) -> dict:
        with self._lock:
            folder = self.folder(note_id)
            v1 = folder / 'v1'
            if not v1.is_file():
                raise ValueError('there is no earlier version')
            name = (folder / 'v1.name').read_text(encoding='utf8') if (folder / 'v1.name').exists() else self._name(note_id)
            v1.replace(folder / 'current')
            (folder / 'current.name').write_text(name, encoding='utf8')
            (folder / 'v1.name').unlink(missing_ok=True)
            for i in range(2, KEEP + 1):
                if (folder / f'v{i}').exists():
                    (folder / f'v{i}').replace(folder / f'v{i - 1}')
                if (folder / f'v{i}.name').exists():
                    (folder / f'v{i}.name').replace(folder / f'v{i - 1}.name')
            self._write_text(note_id, name)
            return self.meta_for(name, (folder / 'current').read_bytes(), rev)

    def versions(self, note_id: str) -> int:
        folder = self.folder(note_id)
        return sum(1 for i in range(1, KEEP + 1) if (folder / f'v{i}').is_file())

    def _name(self, note_id: str) -> str:
        p = self.folder(note_id) / 'current.name'
        return p.read_text(encoding='utf8') if p.exists() else 'file'

    def _write_text(self, note_id: str, name: str):
        folder = self.folder(note_id)
        (folder / 'current.name').write_text(clean_name(name), encoding='utf8')
        text = ''
        try:
            from .. import files
            probe = folder / ('probe' + Path(clean_name(name)).suffix.lower())
            shutil.copyfile(folder / 'current', probe)
            try:
                text = str(files.extract(probe, limit=TEXT_LIMIT).get('text') or '')
            finally:
                probe.unlink(missing_ok=True)
        except Exception:
            text = ''
        (folder / 'text.txt').write_text(text[:TEXT_LIMIT], encoding='utf8')

    def text(self, note_id: str) -> str:
        p = self.folder(note_id) / 'text.txt'
        return p.read_text(encoding='utf8') if p.exists() else ''

    def remove(self, note_id: str):
        with self._lock:
            folder = self.folder(note_id)
            if folder.exists():
                shutil.rmtree(folder, ignore_errors=True)
