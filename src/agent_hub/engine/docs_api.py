"""Routes of the LaTeX and Presentations pages (0.18) and of the Poster page (0.21), mixed into ``engine.api.Api``.
Documented in docs/API.md."""
from __future__ import annotations


def _raw(q) -> bytes:
    body = q.body
    if isinstance(body, dict) and body.get('_raw') is not None:
        return body['_raw']
    raise ValueError('send the file as the request body')


def _src(q):
    """0.31.4: an imported archive as a file on disk when it was big (up to 5 GB), else its bytes."""
    from .server import body_source
    src = body_source(q)
    if src is None:
        raise ValueError('send the file as the request body')
    return src


class DocsRoutes:
    def docs_routes(self, r):
        b = '/api/v1/docs'
        d = lambda: self.engine.documents          # noqa: E731
        r('GET', b + '/settings', lambda q: d().public_settings())
        r('PATCH', b + '/settings', lambda q: d().update_settings(q.body or {}))
        r('PUT', b + '/open/{kind}', lambda q: d().report_open(q.params['kind'], q.body or {}) or {'ok': True})
        r('POST', b + '/chat', lambda q: d().chat_for(str(q.get('kind', '')), str(q.get('path', ''))))
        r('POST', b + '/import/{kind}', lambda q: d().import_project(q.params['kind'], self._dq(q, 'name'), _src(q)))
        # ---- LaTeX
        r('GET', b + '/latex', lambda q: d().latex_overview())
        r('GET', b + '/latex/status', lambda q: d().latex_status())             # 0.22
        r('POST', b + '/latex', lambda q: d().latex_create(str(q.get('name', '')), str(q.get('template', '')),
                                                          str(q.get('folder', '') or '')))
        r('POST', b + '/latex/import', lambda q: d().latex_import(_src(q), self._dq(q, 'name')))
        r('POST', b + '/latex/open', lambda q: d().latex_open_folder(str(q.get('path', ''))), local=True)
        r('GET', b + '/latex/project', lambda q: d().latex_info(self._dq(q, 'path')))
        r('PATCH', b + '/latex/project', lambda q: d().latex_meta(str(q.get('path', '')), str(q.get('main', '')),
                                                                 str(q.get('engine', ''))))
        r('GET', b + '/latex/file', lambda q: d().latex_read(self._dq(q, 'path'), self._dq(q, 'file')))
        r('PUT', b + '/latex/file', lambda q: d().latex_write(str(q.get('path', '')), str(q.get('file', '')),
                                                             str(q.get('content', '')), q.get('base_mtime')))
        r('DELETE', b + '/latex/file', lambda q: d().latex_delete(self._dq(q, 'path'), self._dq(q, 'file')))
        r('GET', b + '/latex/raw', self.docs_latex_raw)
        r('POST', b + '/latex/create', lambda q: d().latex_create_file(str(q.get('path', '')), str(q.get('file', '')),
                                                                      bool(q.get('folder'))))
        r('POST', b + '/latex/rename', lambda q: d().latex_rename(str(q.get('path', '')), str(q.get('file', '')),
                                                                 str(q.get('to', ''))))
        r('POST', b + '/latex/upload', lambda q: d().latex_upload(self._dq(q, 'path'), self._dq(q, 'file'), _raw(q)))
        r('POST', b + '/latex/figure', lambda q: d().latex_figure(self._dq(q, 'path'), self._dq(q, 'name'), _raw(q)))
        r('POST', b + '/latex/figure-text', lambda q: d().figure_text(str(q.get('text', '')), int(q.get('cursor') or 0),
                                                                     str(q.get('relative', '')),
                                                                     str(q.get('caption', ''))))
        r('POST', b + '/latex/packages', lambda q: d().ensure_packages(str(q.get('text', '')),
                                                                      list(q.get('names') or []),
                                                                      str(q.get('options', ''))))
        r('POST', b + '/latex/table', lambda q: d().table_snippet(int(q.get('rows') or 3), int(q.get('cols') or 3),
                                                                 bool(q.get('booktabs', True))))
        # 0.31.6: SyncTeX — a line of the .tex to its place in the PDF, and back
        r('GET', b + '/latex/synctex/forward', lambda q: d().latex_synctex_forward(self._dq(q, 'path'), self._dq(q, 'file'),
                                                                                 int(self._dq(q, 'line') or 1)))
        r('GET', b + '/latex/synctex/inverse', lambda q: d().latex_synctex_inverse(self._dq(q, 'path'), int(self._dq(q, 'page') or 1),
                                                                                 float(self._dq(q, 'x') or 0), float(self._dq(q, 'y') or 0)))
        # 0.31.6: spelling and grammar of a piece of LaTeX
        r('POST', b + '/latex/check', lambda q: d().latex_check(str(q.get('text', '')), str(q.get('language', '') or '')))
        r('POST', b + '/latex/complete', lambda q: d().latex_complete(str(q.get('path', '')), str(q.get('kind', '')),
                                                                     list(q.get('texts') or [])))
        r('POST', b + '/latex/outline', lambda q: d().latex_outline(str(q.get('text', ''))))
        r('POST', b + '/latex/compile', lambda q: d().latex_compile(str(q.get('path', '')), bool(q.get('clean')),
                                                                   float(q.get('wait') or 0)))
        r('GET', b + '/latex/compile', lambda q: d().latex_compile(self._dq(q, 'path'), wait=float(q.q('wait') or 0),
                                                                  start=False))
        r('POST', b + '/latex/stop', lambda q: d().latex_stop(str(q.get('path', ''))))
        r('DELETE', b + '/latex/build', lambda q: d().latex_clean(self._dq(q, 'path')))
        r('GET', b + '/latex/pdf', lambda q: (200, d().latex_pdf(self._dq(q, 'path')), 'application/pdf'))
        r('GET', b + '/latex/zip', lambda q: (200, d().latex_zip(self._dq(q, 'path')), 'application/zip'))
        r('POST', b + '/latex/copy', lambda q: d().latex_copy(str(q.get('path', '')), str(q.get('name', ''))))
        r('POST', b + '/latex/template', lambda q: d().latex_save_template(str(q.get('path', '')),
                                                                          str(q.get('name', '')),
                                                                          bool(q.get('include_figures'))))
        r('GET', b + '/latex/words', lambda q: d().latex_word_count(self._dq(q, 'path')))
        r('GET', b + '/latex/install', lambda q: d().install_info())
        r('POST', b + '/latex/install', lambda q: d().latex_install(list(q.get('packages') or []),
                                                                   bool(q.get('update'))))
        r('GET', b + '/latex/install/{id}', lambda q: d().installs[q.params['id']])
        r('POST', b + '/latex/engine', lambda q: d().engine_install())
        r('GET', b + '/latex/packages', lambda q: d().package_search(self._dq(q, 'search')))
        r('POST', b + '/latex/package', lambda q: d().package_install(str(q.get('name', ''))))
        # ---- Overleaf
        r('GET', b + '/overleaf', lambda q: d().overleaf_info())
        r('PUT', b + '/overleaf/token', lambda q: d().overleaf_token(str(q.get('token', ''))))
        r('POST', b + '/overleaf/run', lambda q: d().overleaf_run(str(q.get('path', '')), str(q.get('action', '')),
                                                                 str(q.get('project', '')), str(q.get('message', ''))))
        r('POST', b + '/overleaf/import', lambda q: d().overleaf_import(str(q.get('project', '')),
                                                                       str(q.get('name', ''))))
        r('POST', b + '/overleaf/upload', lambda q: d().overleaf_upload(self._dq(q, 'project'), self._dq(q, 'folder'),
                                                                       self._dq(q, 'name'), _raw(q)))
        # ---- presentations
        r('GET', b + '/slides', lambda q: d().slides_overview())
        r('POST', b + '/slides', lambda q: d().slides_create(str(q.get('name', '')), str(q.get('template', '')),
                                                            str(q.get('size', '')), str(q.get('folder', '') or '')))
        r('POST', b + '/slides/import', lambda q: d().slides_import(_src(q), self._dq(q, 'name'), self._dq(q, 'kind')))
        r('GET', b + '/slides/deck', lambda q: d().slides_get(self._dq(q, 'path')))
        r('PUT', b + '/slides/deck', lambda q: d().slides_save(str(q.get('path', '')), q.get('deck') or {},
                                                              q.get('base_mtime')))
        r('GET', b + '/slides/media', self.docs_slides_media)
        r('POST', b + '/slides/media', lambda q: d().slides_add_media(self._dq(q, 'path'), self._dq(q, 'name'),
                                                                     _raw(q)))
        r('POST', b + '/slides/copy', lambda q: d().slides_copy(str(q.get('path', '')), str(q.get('name', ''))))
        r('POST', b + '/slides/template', lambda q: d().slides_save_template(str(q.get('path', '')), q.get('deck'),
                                                                            str(q.get('name', '')),
                                                                            bool(q.get('include_slides', True))))
        r('GET', b + '/slides/template', lambda q: d().slides_template(self._dq(q, 'name'), self._dq(q, 'path')))
        r('GET', b + '/slides/zip', lambda q: (200, d().slides_zip(self._dq(q, 'path')), 'application/zip'))
        r('POST', b + '/slides/pptx', lambda q: (200, d().slides_pptx(str(q.get('path', '')), q.get('deck'),
                                                                      q.get('rasters') or {}),
                                                 'application/vnd.openxmlformats-officedocument.presentationml.'
                                                 'presentation'))
        r('POST', b + '/slides/pdf', lambda q: (200, d().slides_pdf(str(q.get('path', '')), list(q.get('pages') or []),
                                                                    str(q.get('title', ''))), 'application/pdf'))
        r('POST', b + '/slides/png', lambda q: (200, d().slides_png_zip(str(q.get('path', '')), list(q.get('pages') or [])),
                                                'application/zip'))
        r('POST', b + '/formula', lambda q: d().formula(q.body or {}))
        # ---- document fonts (0.22): one source for the editors and the exports
        f = b + '/fonts'
        r('GET', f, lambda q: d().fonts_overview())
        r('POST', f + '/resolve', lambda q: d().fonts_resolve(list(q.get('families') or [])))
        r('GET', f + '/face', self.docs_font_face)
        r('POST', f + '/add', lambda q: d().fonts_add(self._dq(q, 'name'), _raw(q)))
        r('DELETE', f + '/file', lambda q: d().fonts_remove(self._dq(q, 'name')))
        # ---- assets (0.22): the Scientific Graphics kit, the user's asset library, colour favourites
        a = b + '/assets'
        r('GET', a, lambda q: d().assets_overview())
        r('GET', a + '/file', self.docs_asset_file)
        r('POST', a + '/place', lambda q: d().assets_place(str(q.get('path', '')), str(q.get('id', ''))))
        r('POST', a + '/add', lambda q: d().assets_add(self._dq(q, 'name'), _raw(q), self._dq(q, 'kind') or 'asset',
                                                      self._dq(q, 'group')))
        r('PATCH', a + '/item', lambda q: d().assets_update(str(q.get('id', '')), q.body or {}))
        r('DELETE', a + '/item', lambda q: d().assets_remove(self._dq(q, 'id')))
        r('POST', a + '/duplicate', lambda q: d().assets_duplicate(str(q.get('id', '')), str(q.get('name', ''))))
        r('POST', a + '/export', lambda q: (200, d().assets_export(list(q.get('ids') or [])), 'application/zip'))
        r('POST', a + '/import', lambda q: d().assets_import(_raw(q), self._dq(q, 'name')))
        r('PUT', a + '/favourites', lambda q: d().assets_favourites(list(q.get('colours') or [])))
        r('POST', a + '/studio', lambda q: d().assets_studio(str(q.get('name', '')), float(q.get('width') or 512),
                                                            float(q.get('height') or 512), str(q.get('edit', ''))))
        r('POST', a + '/studio/save', lambda q: d().assets_studio_save(
            str(q.get('path', '')), str(q.get('picture', '')), str(q.get('name', '')), str(q.get('edit', '')),
            bool(q.get('keep_original', True)), str(q.get('group', ''))))
        r('POST', a + '/layout', lambda q: d().assets_layout(str(q.get('path', '')), str(q.get('id', '')),
                                                            str(q.get('mode', ''))))
        r('POST', a + '/page', lambda q: d().assets_save_page(str(q.get('path', '')), q.get('deck'),
                                                             int(q.get('index') or 0), str(q.get('name', ''))))
        r('GET', a + '/page', lambda q: d().assets_page(self._dq(q, 'path'), self._dq(q, 'id')))
        # ---- posters (0.21): conference projects with an abstract and its poster
        p = b + '/poster'
        r('GET', p, lambda q: d().poster_overview())
        r('POST', p, lambda q: d().poster_create(str(q.get('title', '')), str(q.get('event', '')),
                                                 str(q.get('deadline', '')), str(q.get('abstract', '')),
                                                 bool(q.get('poster')), str(q.get('size', '')),
                                                 str(q.get('template', ''))))
        r('GET', p + '/project', lambda q: d().poster_project(self._dq(q, 'project')))
        r('PATCH', p + '/project', lambda q: d().poster_update(str(q.get('project', '')), q.body or {}))
        r('DELETE', p + '/project', lambda q: d().poster_delete(self._dq(q, 'project')))
        r('POST', p + '/copy', lambda q: d().poster_duplicate(str(q.get('project', '')), str(q.get('title', ''))))
        r('GET', p + '/zip', lambda q: (200, d().poster_zip(self._dq(q, 'project')), 'application/zip'))
        r('GET', p + '/abstract', lambda q: d().poster_abstract_get(self._dq(q, 'project')))
        r('POST', p + '/abstract', lambda q: d().poster_abstract_new(str(q.get('project', '')),
                                                                     str(q.get('template', ''))))
        r('PUT', p + '/abstract', lambda q: d().poster_abstract_save(str(q.get('project', '')),
                                                                     q.get('abstract') or {}, q.get('base_mtime')))
        r('POST', p + '/styles', lambda q: d().poster_styles(q.get('abstract') or {}))
        r('GET', p + '/media', self.docs_poster_media)
        r('POST', p + '/media', lambda q: d().poster_add_media(self._dq(q, 'project'), self._dq(q, 'name'), _raw(q)))
        r('POST', p + '/export', lambda q: d().poster_export(str(q.get('project', '')), str(q.get('format', ''))))
        r('POST', p + '/import', lambda q: d().poster_import(_raw(q), self._dq(q, 'name'),
                                                             self._dq(q, 'as') or 'project', self._dq(q, 'project')))
        r('POST', p + '/template', lambda q: d().poster_save_template(str(q.get('project', '')),
                                                                      str(q.get('kind', 'abstract')),
                                                                      str(q.get('name', '')),
                                                                      str(q.get('description', ''))))
        r('DELETE', p + '/template', lambda q: d().poster_delete_template(self._dq(q, 'kind'), self._dq(q, 'name')))
        r('POST', p + '/poster', lambda q: d().poster_make(str(q.get('project', '')), str(q.get('size', '')),
                                                           str(q.get('template', '')),
                                                           q.get('from_abstract') is not False))
        r('POST', p + '/sync', lambda q: d().poster_sync(str(q.get('project', ''))))

    @staticmethod
    def _dq(q, name) -> str:
        return q.q(name)                       # parse_qs decoded it already

    def docs_latex_raw(self, q):
        data, ctype = self.engine.documents.latex_raw(self._dq(q, 'path'), self._dq(q, 'file'))
        return 200, data, ctype

    def docs_font_face(self, q):
        data, ctype = self.engine.documents.fonts_face(self._dq(q, 'family'), self._dq(q, 'style') or 'regular')
        return 200, data, ctype

    def docs_asset_file(self, q):
        data, ctype = self.engine.documents.assets_file(self._dq(q, 'id'))
        return 200, data, ctype

    def docs_poster_media(self, q):
        data, ctype = self.engine.documents.poster_media(self._dq(q, 'project'), self._dq(q, 'file'))
        return 200, data, ctype

    def docs_slides_media(self, q):
        data, ctype = self.engine.documents.slides_media(self._dq(q, 'path'), self._dq(q, 'file'))
        return 200, data, ctype
