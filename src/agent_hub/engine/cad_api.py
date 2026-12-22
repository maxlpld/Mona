"""The CAD page (0.25): parts described by a recipe of features (``agent_hub.documents.cad``). Mixed into
``engine.api.Api``; documented in docs/API.md. The geometry is built by each device (the page's worker); the engine
keeps the models, the pictures and the files.

GET    /api/v1/cad                                  {root, projects: [{project, title, modified, features, parts, preview, errors}]}
POST   /api/v1/cad                                  {title, model?} → {project}
POST   /api/v1/cad/import?name=…                    a STEP / STL file (a new project with an imported part) or a model
GET    /api/v1/cad/model?project=…                  {model, mtime}
PUT    /api/v1/cad/model                            {project, model, base_mtime} → {mtime} | {conflict, model, mtime}
GET    /api/v1/cad/stat?project=…                   {mtime, status_mtime} (cheap: the page asks every few seconds)
GET    /api/v1/cad/file?project=…&file=…            a file of the project (preview.png, sketches/…, imports/…, build/…)
POST   /api/v1/cad/file?project=…&file=…            the body written there (sketches/, imports/, build/, preview.png)
POST   /api/v1/cad/rename                           {project, title}
POST   /api/v1/cad/copy                             {project, title} → {project}
DELETE /api/v1/cad/project?project=…                moved to CAD/.trash
GET    /api/v1/cad/zip?project=…                    the project as a .zip
0.26 — shape models (model.scad with sliders), builds on the engine, versions:
GET    /api/v1/cad/script?project=…                 {source, values, files, sources, mtime, path, node}
PUT    /api/v1/cad/script                           {project, source?, values?, base_mtime} → {mtime} | {conflict, …}
POST   /api/v1/cad/build                            {project} → build/status.json (built now when it is not up to date)
GET    /api/v1/cad/versions?project=…               {versions: [{n, at, by, note}]}
GET    /api/v1/cad/version?project=…&n=…            {source, values} or {model} of a version
POST   /api/v1/cad/versions                         {project, note?} keep a version · {project, restore: n} go back
"""
from __future__ import annotations

import io
import json
import mimetypes
import zipfile
from pathlib import Path

from ..documents import cad, versions


class CadRoutes:
    def cad_routes(self, r):
        b = '/api/v1/cad'
        r('GET', b, self.cad_list)
        r('POST', b, self.cad_create)
        r('POST', b + '/import', self.cad_import)
        r('GET', b + '/model', self.cad_get)
        r('PUT', b + '/model', self.cad_save)
        r('GET', b + '/stat', self.cad_stat)
        r('GET', b + '/file', self.cad_file)
        r('POST', b + '/file', self.cad_upload)
        r('POST', b + '/rename', self.cad_rename)
        r('POST', b + '/copy', self.cad_copy)
        r('DELETE', b + '/project', self.cad_delete)
        r('GET', b + '/zip', self.cad_zip)
        r('GET', b + '/script', self.cad_script)
        r('PUT', b + '/script', self.cad_script_save)
        r('POST', b + '/build', self.cad_build)
        r('GET', b + '/versions', lambda q: {'versions': versions.listing(self._cad_folder(q.q('project')))})
        r('GET', b + '/version', self.cad_version)
        r('POST', b + '/versions', self.cad_versions_change)

    # ---- paths
    def _cad_root(self) -> Path:
        from ..documents import settings
        return cad.root(settings.documents_home(self.engine.documents.conf()))

    def _cad_folder(self, project: str) -> Path:
        root = self._cad_root()
        name = cad.safe_name(project)
        folder = (root / name).resolve()
        if folder.parent != root.resolve() or not cad.kind_of(folder):
            raise KeyError('no such CAD project')
        return folder

    def _cad_changed(self, project: str, by: str = 'you', **extra):
        try:
            self.engine.documents.changed('cad', str(self._cad_root() / project), by=by, project=project, **extra)
        except Exception:
            pass

    # ---- routes
    def cad_list(self, q):
        root = self._cad_root()
        return {'root': str(root), 'projects': cad.projects(root)}

    def cad_create(self, q):
        title = str(q.get('title', '') or 'Part').strip() or 'Part'
        if isinstance(q.get('source'), str):                         # 0.26: a shape model
            folder = cad.create_script(self._cad_root(), title, q.get('source'))
            self._cad_changed(folder.name)
            return {'project': folder.name, 'path': str(folder), 'kind': 'script'}
        model = q.get('model')
        if model is not None:
            model = cad.validate(model)
        folder = cad.create(self._cad_root(), title, model)
        self._cad_changed(folder.name)
        return {'project': folder.name, 'path': str(folder)}

    def cad_import(self, q):
        body = q.body if isinstance(q.body, dict) else {}
        data = body.get('_raw')
        if data is None and body.get('features') is not None:
            data = json.dumps(body).encode('utf8')                 # a model file sent as JSON
        if data is None:
            raise ValueError('send the file as the request body')
        if len(data) > cad.MAX_FILE:
            raise ValueError('this file is too large')
        name = Path(str(q.q('name') or 'part.step').replace('\\', '/')).name
        suffix = Path(name).suffix.lower()
        stem = Path(name).stem or 'Part'
        root = self._cad_root()
        if suffix == '.scad' or suffix in ('.3mf', '.obj') or (suffix == '.stl' and q.q('as') == 'script'):
            folder = self.engine.desk.import_model(name, data)       # 0.26
        elif suffix in ('.step', '.stp', '.stl'):
            safe = cad.safe_name(name)
            model = cad.empty_model(stem)
            model['features'] = [{'id': 'i1', 'type': 'import', 'name': stem, 'file': 'imports/' + safe,
                                  'operation': 'new', 'body': stem}]
            folder = cad.create(root, stem, model)
            (folder / 'imports' / safe).write_bytes(data)
        elif suffix == '.json':
            try:
                model = cad.validate(json.loads(data.decode('utf8')))
            except (ValueError, UnicodeDecodeError) as exc:
                raise ValueError(f'this is not a Mona CAD model: {exc}') from exc
            folder = cad.create(root, model.get('title') or stem, model)
        elif suffix == '.zip':
            folder = self._cad_unzip(root, stem, data)
        else:
            raise ValueError('a STEP, STL, 3MF, OBJ or .scad file, a model (.json) or a CAD project (.zip)')
        self._cad_changed(folder.name)
        return {'project': folder.name}

    def _cad_unzip(self, root: Path, stem: str, data: bytes) -> Path:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = [n for n in z.namelist() if not n.endswith('/')]
            model_name = next((n for n in names if n.rsplit('/', 1)[-1] == cad.MODEL and cad.versions_free(n)), None)
            script = next((n for n in names if n.rsplit('/', 1)[-1] == cad.SCRIPT and cad.versions_free(n)), None)
            if script and not model_name:                            # 0.26: a shape model
                prefix = script[:-len(cad.SCRIPT)]
                folder = cad.create_script(root, prefix.strip('/').rsplit('/', 1)[-1] or stem, z.read(script).decode('utf8', 'replace'))
                for n in names:
                    rel = n[len(prefix):] if n.startswith(prefix) else ''
                    parts = Path(rel).parts
                    if parts and '..' not in parts and (rel in (cad.PARAMS, 'preview.png') or parts[0] == 'imports'):
                        target = folder.joinpath(*parts)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(z.read(n))
                return folder
            if not model_name:
                raise ValueError('this .zip has no model.json')
            prefix = model_name[:-len(cad.MODEL)]
            model = cad.validate(json.loads(z.read(model_name).decode('utf8')))
            folder = cad.create(root, model.get('title') or stem, model)
            for n in names:
                if not n.startswith(prefix) or n == model_name:
                    continue
                rel = n[len(prefix):]
                parts = Path(rel).parts
                if not parts or parts[0] not in cad.FOLDERS + ('preview.png',) or '..' in parts:
                    continue
                target = folder.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(n))
        return folder

    def cad_get(self, q):
        folder = self._cad_folder(q.q('project'))
        if cad.kind_of(folder) == 'script':
            return {'kind': 'script', 'project': folder.name, 'path': str(folder), 'mtime': cad.stamp(folder)}
        return {'model': cad.read_model(folder), 'mtime': (folder / cad.MODEL).stat().st_mtime, 'project': folder.name,
                'path': str(folder)}

    def cad_save(self, q):
        folder = self._cad_folder(str(q.get('project', '')))
        model = cad.validate(q.get('model') or {})
        file = folder / cad.MODEL
        base = q.get('base_mtime')
        if base and abs(file.stat().st_mtime - float(base)) > 0.001:
            current = cad.read_model(folder)
            if json.dumps(current, sort_keys=True) != json.dumps(model, sort_keys=True):
                return {'conflict': True, 'model': current, 'mtime': file.stat().st_mtime}
        cad.write_model(folder, model)
        self._cad_changed(folder.name)
        return {'mtime': file.stat().st_mtime}

    def cad_stat(self, q):
        folder = self._cad_folder(q.q('project'))
        status = folder / 'build' / 'status.json'
        return {'mtime': cad.stamp(folder), 'status_mtime': status.stat().st_mtime if status.is_file() else 0,
                'version': (versions.listing(folder) or [{}])[-1].get('n', 0)}

    # ---- 0.26: shape models, builds, versions
    def _script(self, folder):
        files, sources = [], {}
        for p in versions.files_of(folder):
            rel = p.relative_to(folder).as_posix()
            if rel.endswith('.scad') and rel != cad.SCRIPT and p.stat().st_size < 2_000_000:
                sources[rel] = p.read_text(encoding='utf8', errors='replace')
            elif p.suffix.lower() in ('.stl', '.obj', '.3mf'):
                files.append({'file': rel, 'size': p.stat().st_size, 'mtime': p.stat().st_mtime})
        return {'source': (folder / cad.SCRIPT).read_text(encoding='utf8', errors='replace'), 'values': cad.read_values(folder), 'files': files,
                'sources': sources, 'mtime': cad.stamp(folder), 'path': str(folder), 'project': folder.name, 'node': bool(cad.node()),
                **({} if cad.node() else {'key': cad.build_key(folder)})}      # without Node.js the page builds, under this key

    def cad_script(self, q):
        folder = self._cad_folder(q.q('project'))
        if cad.kind_of(folder) != 'script':
            raise ValueError('this project is an exact part (model.json)')
        return self._script(folder)

    def cad_script_save(self, q):
        folder = self._cad_folder(str(q.get('project', '')))
        source, values = q.get('source'), q.get('values')
        if source is not None and (not isinstance(source, str) or len(source) > 2_000_000):
            raise ValueError('the model must be text')
        if values is not None and (not isinstance(values, dict) or len(json.dumps(values)) > 200_000):
            raise ValueError('"values" must be the sliders by name')
        base = q.get('base_mtime')
        if source is not None and base and (folder / cad.SCRIPT).stat().st_mtime > float(base) + 0.001 \
                and (folder / cad.SCRIPT).read_text(encoding='utf8', errors='replace') != source:
            return dict(self._script(folder), conflict=True)
        cad.write_script(folder, source, values)
        self._cad_changed(folder.name, client=str(q.get('client') or ''))
        return {'mtime': cad.stamp(folder), **({} if cad.node() else {'key': cad.build_key(folder)})}

    def cad_build(self, q):
        folder = self._cad_folder(str(q.get('project', '')))
        return cad.build_now(folder)

    def cad_version(self, q):
        folder = versions.path_of(self._cad_folder(q.q('project')), q.q('n') or 0)
        if (folder / cad.SCRIPT).is_file():
            return dict(self._script(folder), project=q.q('project'))
        return {'model': cad.read_model(folder)}

    def cad_versions_change(self, q):
        folder = self._cad_folder(str(q.get('project', '')))
        if q.get('restore') is not None:
            item = versions.restore(folder, q.get('restore'), cad.is_source)
            self._cad_changed(folder.name)
        else:
            item = versions.snapshot(folder, 'you', str(q.get('note', '')), cad.is_source)
            self._cad_changed(folder.name)
        return {'version': item, 'versions': versions.listing(folder)}

    def _cad_rel(self, folder: Path, rel: str, writing: bool = False) -> Path:
        rel = str(rel or '').replace('\\', '/').strip('/')
        parts = [p for p in rel.split('/') if p]
        if not parts or any(p in ('..', '.') for p in parts):
            raise ValueError('give a file of the project')
        if writing and parts[0] not in cad.WRITABLE:
            raise ValueError('files go to sketches/, imports/ or build/')
        if writing and len(parts) > 1:
            parts[-1] = cad.safe_name(parts[-1])
        target = folder.joinpath(*parts).resolve()
        if folder.resolve() not in target.parents:
            raise ValueError('give a file of the project')
        return target

    def cad_file(self, q):
        folder = self._cad_folder(q.q('project'))
        target = self._cad_rel(folder, q.q('file'))
        if not target.is_file():
            raise KeyError('no such file')
        ctype = mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
        return 200, target.read_bytes(), ctype

    def cad_upload(self, q):
        folder = self._cad_folder(q.q('project'))
        body = q.body if isinstance(q.body, (dict, list)) else {}
        data = body.get('_raw') if isinstance(body, dict) else None
        if data is None and body and q.q('file').endswith('.json'):
            data = json.dumps(body, indent=1).encode('utf8')          # a JSON file sent as JSON
        if data is None:
            raise ValueError('send the file as the request body')
        if len(data) > cad.MAX_FILE:
            raise ValueError('this file is too large')
        target = self._cad_rel(folder, q.q('file'), writing=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + '.part')
        temp.write_bytes(data)
        temp.replace(target)
        rel = target.relative_to(folder.resolve()).as_posix()
        if not rel.startswith('build/') and rel != 'preview.png':
            self._cad_changed(folder.name, file=rel)
        return {'file': rel}

    def cad_rename(self, q):
        folder = self._cad_folder(str(q.get('project', '')))
        title = str(q.get('title', '')).strip()
        if not title:
            raise ValueError('give a name')
        if cad.kind_of(folder) == 'features':
            model = cad.read_model(folder)
            model['title'] = title
            cad.write_model(folder, model)
        old = folder.name
        target = folder.parent / cad.safe_name(title)
        if target != folder and not target.exists():
            folder.rename(target)
            folder = target
            self.call(self.engine.desk.renamed, 'model', old, folder.name)      # 0.26: panels of chats that show it
        self._cad_changed(folder.name)
        return {'project': folder.name}

    def cad_copy(self, q):
        folder = self._cad_folder(str(q.get('project', '')))
        if cad.kind_of(folder) == 'script':
            target = cad.create_script(folder.parent, str(q.get('title', '') or folder.name + ' copy'), (folder / cad.SCRIPT).read_text(encoding='utf8'))
            cad.write_script(target, None, cad.read_values(folder))
            for p in versions.files_of(folder, lambda rel: rel.endswith('.scad') and rel != cad.SCRIPT):
                (target / p.name).write_bytes(p.read_bytes())
        else:
            model = cad.read_model(folder)
            title = str(q.get('title', '') or (model.get('title', folder.name) + ' copy'))
            model['title'] = title
            target = cad.create(folder.parent, title, model)
        for sub in ('sketches', 'imports'):
            src = folder / sub
            if src.is_dir():
                shutil_copy(src, target / sub)
        self._cad_changed(target.name)
        return {'project': target.name}

    def cad_delete(self, q):
        folder = self._cad_folder(q.q('project'))
        cad.trash(folder.parent, folder)
        self._cad_changed(folder.name, removed=True)
        return {'removed': folder.name}

    def cad_zip(self, q):
        folder = self._cad_folder(q.q('project'))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            for p in sorted(folder.rglob('*')):
                if p.is_file() and not p.name.endswith('.part') and versions.FOLDER not in p.parts:
                    z.write(p, folder.name + '/' + p.relative_to(folder).as_posix())
        return 200, buf.getvalue(), 'application/zip'


def shutil_copy(src: Path, dst: Path):
    import shutil
    dst.mkdir(parents=True, exist_ok=True)
    for p in src.rglob('*'):
        if p.is_file():
            target = dst / p.relative_to(src)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, target)
