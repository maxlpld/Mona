"""Routes of the Astrophoto page (0.29), mixed into ``engine.api.Api``; documented in docs/API.md.

The library (``agent_hub.astro.library``) is made the first time it is used, so the engine starts even where numpy is
missing (the page then says what to do)."""
from __future__ import annotations

import threading
from pathlib import Path

_made = threading.Lock()


def library(engine):
    lib = getattr(engine, '_astro', None)
    if lib is not None:
        return lib
    with _made:
        lib = getattr(engine, '_astro', None)
        if lib is None:
            try:
                from ..astro.library import Library
            except ImportError as exc:
                raise RuntimeError('Astrophoto needs numpy and tifffile, which this installation does not have yet: '
                                   'press Update in Settings (they are installed with it)') from exc
            from ..documents import settings
            lib = Library(lambda: settings.documents_home(engine.documents.conf()), Path(engine.root) / 'cache' / 'astro',
                          engine.events.publish)
            engine._astro = lib
    return lib


def _raw(q) -> bytes:
    b = q.body
    if isinstance(b, dict) and b.get('_raw') is not None:
        return b['_raw']
    raise ValueError('send the file as the request body')


def _plain(fn):
    """What went wrong with a picture is said as it is (400), never as an internal error."""
    def run(q):
        from ..astro.imageio import PictureError
        try:
            return fn(q)
        except PictureError as exc:
            raise ValueError(str(exc)) from exc
        except MemoryError as exc:
            raise RuntimeError('this picture is too large for the memory of this computer') from exc
    return run


class AstroRoutes:
    def astro_routes(self, r_):
        L = lambda: library(self.engine)                  # noqa: E731
        r = lambda m, path, fn: r_(m, '/api/v1/astro' + path, _plain(fn))      # noqa: E731
        pid = lambda q: self._astro_id(q)                 # noqa: E731
        r('GET', '', lambda q: {'pictures': L().list(), 'root': str(L().root())})
        # 0.30: planet videos stacked into a picture (paths on this computer: devices that may use the Code page)
        r('GET', '/videos', lambda q: self._c(q) or L().videos(q.q('path')))
        r('POST', '/stack', self.astro_stack)
        # 0.30.1: the stacking screen (a video searched while you watch, corrected, checked, stacked)
        S = lambda q: L().studio.get(q.params['id'])      # noqa: E731
        num = lambda q, k, d=0: int(float(q.q(k) or d))   # noqa: E731
        r('GET', '/sessions', lambda q: {'sessions': L().studio.list()})
        r('POST', '/sessions', self.astro_session)
        r('GET', '/sessions/{id}', lambda q: S(q).full(num(q, 'video')))
        r('PATCH', '/sessions/{id}', lambda q: S(q).change(q.body))
        r('DELETE', '/sessions/{id}', lambda q: L().studio.close(q.params['id']))
        r('GET', '/sessions/{id}/live', lambda q: S(q).live(num(q, 'video'), num(q, 'after', -1), num(q, 'width', 960), q.q('bright') == '1'))
        r('GET', '/sessions/{id}/look', lambda q: S(q).look(num(q, 'frame'), num(q, 'video'), num(q, 'width', 1600), q.q('bright') == '1', q.q('fresh') == '1'))
        r('GET', '/sessions/{id}/cutouts', lambda q: S(q).cutouts(num(q, 'video'), [int(x) for x in (q.q('frames') or '').split(',') if x.strip().isdigit()]))
        r('POST', '/sessions/{id}/search', self.astro_search)
        r('POST', '/sessions/{id}/show', lambda q: S(q).teach(int(q.get('frame') or 0), q.get('video') or 0, q.get('shape'), q.get('box')))
        r('POST', '/sessions/{id}/stack', lambda q: L().studio.stack(q.params['id'], str(q.get('title') or ''), bool(q.get('alone')), str(q.get('project') or '')))
        # 0.31.3: the star-removal program of this computer (for "Remove the stars")
        r('GET', '/settings/stars', lambda q: L().star_program())
        r('PUT', '/settings/stars', lambda q: self._c(q) or L().choose_star_program(str(q.get('program') or '')))     # runs a program: Code page devices
        r('GET', '/jobs', lambda q: {'jobs': L().job_list()})
        r('DELETE', '/jobs/{id}', lambda q: L().job_cancel(q.params['id']))
        r('POST', '/upload', lambda q: L().upload(q.q('upload'), int(q.q('offset') or 0), _raw(q)))
        r('POST', '/import', lambda q: L().finish(str(q.get('upload') or ''), str(q.get('name') or ''), str(q.get('title') or '')))
        r('GET', '/{id}', lambda q: L().state(pid(q)))
        r('PUT', '/{id}', lambda q: L().set_recipe(pid(q), recipe=q.get('recipe'), change=q.get('change'), by='you',
                                                  client=str(q.get('client') or ''), group=str(q.get('group') or '')))
        r('POST', '/{id}/auto', lambda q: L().set_recipe(pid(q), recipe=__import__('agent_hub.astro.process', fromlist=['auto_recipe']).auto_recipe(),
                                                         by='you', client=str(q.get('client') or '')))
        r('POST', '/{id}/undo', lambda q: L().undo(pid(q), False, str(q.get('client') or '')))
        r('POST', '/{id}/redo', lambda q: L().undo(pid(q), True, str(q.get('client') or '')))
        r('PATCH', '/{id}', self.astro_patch)
        r('DELETE', '/{id}', lambda q: L().trash(pid(q)))
        r('POST', '/{id}/duplicate', lambda q: L().duplicate(pid(q)))
        r('GET', '/{id}/preview', lambda q: (200, L().preview(pid(q)), 'image/jpeg'))
        r('GET', '/{id}/before', lambda q: (200, L().before(pid(q), q.q('crop') == '0'), 'image/jpeg'))
        r('GET', '/{id}/thumb', lambda q: (200, L().thumb(pid(q)), 'image/jpeg'))
        r('GET', '/{id}/region', lambda q: (200, L().region(pid(q), [float(x) for x in (q.q('box') or '0,0,1,1').split(',')][:4]), 'image/jpeg'))
        r('GET', '/{id}/export', self.astro_export)

    @staticmethod
    def _astro_id(q) -> str:
        import urllib.parse
        return urllib.parse.unquote(q.params['id'])

    def astro_patch(self, q):
        lib = library(self.engine)
        p = self._astro_id(q)
        if q.get('note') is not None:
            lib.set_note(p, str(q.get('note')))
        if q.get('title'):
            return lib.rename(p, str(q.get('title')))
        return lib.public(p)

    def astro_stack(self, q):
        paths = [str(p) for p in (q.get('paths') or []) if str(p).strip()]
        if paths:
            self._c(q)
        return library(self.engine).stack(paths, q.get('options') or {}, bool(q.get('together')), str(q.get('title') or ''),
                                          q.get('uploads') or [])

    def astro_session(self, q):
        paths = [str(p) for p in (q.get('paths') or []) if str(p).strip()]
        if paths:
            self._c(q)
        return library(self.engine).studio.start(paths, q.get('uploads') or [], q.get('options') or {})

    def astro_search(self, q):
        s, n, do = library(self.engine).studio.get(q.params['id']), q.get('video') or 0, str(q.get('do') or 'play')
        if do == 'play':
            return s.play(n, q.get('from'))
        if do in ('pause', 'stop', 'forget'):
            return getattr(s, do)(n)
        raise ValueError('play, pause, stop or forget')

    def astro_export(self, q):
        data, _name, mime = library(self.engine).export(self._astro_id(q), q.q('format') or 'tif16')
        return 200, data, mime
