"""Routes of the picture editor (0.32), mixed into ``engine.api.Api``; documented in docs/API.md.

A picture is opened from where it is used — ``{kind: 'latex', path, file}`` (a figure of a LaTeX project),
``{kind: 'slides', path, file}`` (a picture of a presentation or of a poster), ``{kind: 'poster', project, file}`` (a
figure of an abstract), ``{kind: 'path', path}`` (a file of a folder on this computer, devices that may use the Code
page), ``{kind: 'file', id}`` (a file sent in a chat: edited as a copy) — and each save writes it back there, so the
LaTeX PDF, the slide or the poster shows it at once."""
from __future__ import annotations

import threading
from pathlib import Path

_made = threading.Lock()


def images(engine):
    lib = getattr(engine, '_images', None)
    if lib is not None:
        return lib
    with _made:
        lib = getattr(engine, '_images', None)
        if lib is None:
            from ..imaging.library import Images
            from ..documents import settings as docsettings
            lib = Images(Path(engine.root) / 'images', engine.events.publish, base=lambda: docsettings.documents_home(docsettings.load()))
            engine._images = lib
    return lib


def _plain(fn):
    def run(q):
        from ..imaging.library import ImageError
        from ..imaging.ops import OpError
        try:
            return fn(q)
        except (ImageError, OpError) as exc:
            raise ValueError(str(exc)) from exc
        except MemoryError as exc:
            raise RuntimeError('this picture is too large for the memory of this computer') from exc
    return run


def open_source(engine, source: dict, title: str = '', roots=None) -> dict:
    """Open the document of a picture from where it is used; its saves go back there and tell that page."""
    from ..documents import poster
    lib = images(engine)
    D = engine.documents
    s = dict(source or {})
    kind = str(s.get('kind') or '')
    if kind == 'latex':
        project = D.latex_project(str(s.get('path') or ''))
        rel = str(s.get('file') or '').replace('\\', '/').lstrip('/')
        target = D._file(project, rel)
        src = {'kind': 'latex', 'path': str(project), 'file': rel}
        done = lambda doc: D.changed('latex', str(project), by='image', file=rel)       # noqa: E731
    elif kind == 'slides':
        deck = D.deck_path(str(s.get('path') or ''))
        rel = str(s.get('file') or '').replace('\\', '/').lstrip('/')
        target = D._file(deck.parent, rel)
        src = {'kind': 'slides', 'path': str(deck), 'file': rel}
        done = lambda doc: D.changed('slides', str(deck), by='image', media=rel)        # noqa: E731
    elif kind == 'poster':
        folder = D._poster(str(s.get('project') or ''))
        rel = str(s.get('file') or '').replace('\\', '/').lstrip('/')
        target = poster._inside(folder, rel)
        src = {'kind': 'poster', 'project': folder.name, 'file': rel}
        done = lambda doc: D.changed('poster', str(folder), by='image', file='media', media=rel)   # noqa: E731
    elif kind == 'path':
        from .. import policy
        target = Path(str(s.get('path') or '')).expanduser()
        if not target.is_absolute():
            raise ValueError('give the full path of the picture')
        target = target.resolve()
        if roots is not None and not policy.inside(str(target), roots):
            raise PermissionError('this file cannot be opened from here')
        src = {'kind': 'path', 'path': str(target)}
        done = lambda doc: engine.events.publish('files.changed', path=str(target))         # noqa: E731
    elif kind == 'file':
        found = engine.files.content(str(s.get('id') or ''))
        if found is None:
            raise KeyError('no such file')
        meta, data = found
        return lib.open_bytes(data, meta.get('name') or 'picture.png', {'kind': 'file', 'id': meta.get('id'), 'name': meta.get('name')},
                              title or meta.get('name') or '')
    else:
        raise ValueError('a picture is opened from latex, slides, poster, path or file')
    return lib.open_file(target, src, title or target.name, done)


class ImagesRoutes:
    def images_routes(self, r_):
        L = lambda: images(self.engine)                       # noqa: E731
        r = lambda m, path, fn: r_(m, '/api/v1/images' + path, _plain(fn))      # noqa: E731
        i = lambda q: q.params['id']                         # noqa: E731
        r('GET', '', lambda q: {'pictures': L().list()[:200]})
        r('PUT', '/catalog', lambda q: L().set_catalog(q.get('commands')))
        r('GET', '/catalog', lambda q: {'commands': L().catalog})
        r('POST', '/open', self.images_open)
        r('POST', '/new', lambda q: L().new(int(q.get('width') or 1600), int(q.get('height') or 1000), str(q.get('title') or ''),
                                            str(q.get('background') if q.get('background') is not None else 'white')))
        r('POST', '/upload', self.images_upload)
        r('GET', '/{id}', lambda q: L().get(i(q)))
        r('PUT', '/{id}', lambda q: self.images_save(q))
        r('GET', '/{id}/layer/{layer}', lambda q: (200, L().layer_png(i(q), q.params['layer'], bool(q.q('mask'))), 'image/png'))
        r('PUT', '/{id}/stage/{key}', lambda q: L().stage(i(q), q.params['key'], self._image_bytes(q)))
        r('GET', '/{id}/flat', lambda q: (200, L().flat(i(q)), 'image/png'))
        r('GET', '/{id}/original', lambda q: (200, *L().original(i(q))))
        r('POST', '/{id}/revert', lambda q: L().revert(i(q)))
        r('POST', '/{id}/undo', lambda q: L().undo(i(q), str(q.get('client') or '')))
        r('POST', '/{id}/redo', lambda q: L().undo(i(q), str(q.get('client') or ''), redo=True))
        r('GET', '/{id}/history', lambda q: {'versions': L().history(i(q))})
        r('GET', '/{id}/history/{version}', lambda q: (200, L().snapshot_png(i(q), q.params['version']), 'image/png'))
        r('POST', '/{id}/history/{version}/restore', lambda q: L().restore(i(q), q.params['version'], str(q.get('client') or '')))
        r('POST', '/commands/{request}/claim', lambda q: L().claim(q.params['request'], str(q.get('client') or '')))
        r('POST', '/commands/{request}/done', lambda q: L().command_done(q.params['request'], q.body if isinstance(q.body, dict) else {}))
        r('POST', '/{id}/edit', lambda q: L().edit(i(q), q.get('steps') or [], by='you'))

    def images_open(self, q):
        source = q.get('source') or {}
        if str(source.get('kind')) == 'path':
            self._c(q)                                        # a file of this computer: devices of the Code page
        lib = images(self.engine)
        doc = open_source(self.engine, source, str(q.get('title') or ''))
        return lib.get(doc['id'])

    def images_upload(self, q):
        body = q.body
        if not (isinstance(body, dict) and body.get('_raw') is not None):
            raise ValueError('send the picture as the request body')
        data = body['_raw']
        return images(self.engine).open_bytes(data, q.q('name') or 'picture.png', {'kind': 'upload', 'name': q.q('name') or ''}, q.q('title') or '')

    @staticmethod
    def _image_bytes(q) -> bytes:
        body = q.body
        if not (isinstance(body, dict) and body.get('_raw') is not None):
            raise ValueError('send the picture as the request body')
        return body['_raw']

    def images_save(self, q):
        body = q.body if isinstance(q.body, dict) else {}
        return images(self.engine).save(q.params['id'], body)
