"""Mona's LaTeX and presentation pages, engine side (0.18; the editors of SPM Studio, moved here with the same
options so they work from every device, the phone included).

Projects are plain folders (see :mod:`.store`): agents change them like any file, the pages show the change at
once. This service does what a page cannot do in a browser: list and create projects from templates, read and
write their files, compile LaTeX (and parse the log, find missing packages, install them), Overleaf, render the
LaTeX boxes of slides, import and export (zip, PowerPoint, PDF), and apply the ``<mona-doc>`` requests of agents.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from . import assets as asset_library
from . import deck as deck_model
from . import latex_project, overleaf, poster, protocol, render, richdoc, settings, store, templates, tex, tex_packages

MAX_TEXT_FILE = 8_000_000
LATEX_PACKAGES = sorted('''amsmath amssymb amsthm bm graphicx xcolor hyperref geometry siunitx booktabs tabularx
multirow float subcaption caption cleveref natbib biblatex babel csquotes fontenc inputenc lmodern microtype
tikz pgfplots listings minted algorithm2e enumitem fancyhdr titlesec setspace physics mhchem chemfig
wrapfig xspace url authblk lipsum mathtools braket'''.split())


class DocError(ValueError):
    pass


class _Compile:
    """One LaTeX compilation (the steps of tex.compile_steps, BibTeX/Biber and extra passes), in a thread."""

    def __init__(self, project: Path, main: Path, engine: str, clean: bool, done):
        self.project, self.main, self.wanted, self.clean, self.done = project, main, engine, clean, done
        self.engine = ''
        self.process = None
        self.stopped = False
        self.output = []
        self.started = time.time()
        self.thread = threading.Thread(target=self._run, daemon=True, name='mona-latex')
        self.thread.start()

    def _env(self):
        return dict(os.environ, PATH=tex.search_path(), max_print_line='1000', error_line='254',
                    half_error_line='238')

    QUIET = 180          # 0.23.2: a TeX run that prints nothing for 3 minutes is stuck (a first package download
    LONGEST = 900        # prints as it goes); no compilation runs longer than 15 minutes

    def _step(self, command) -> int:
        if self.stopped:
            return -1
        try:
            self.process = subprocess.Popen(command, cwd=str(self.project), env=self._env(), stdout=subprocess.PIPE,
                                            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        except OSError as exc:
            self.output.append(f'Could not start {command[0]}: {exc}\n')
            return -1
        process, last = self.process, [time.time()]

        def watch():
            while process.poll() is None:
                now = time.time()
                if now - last[0] > self.QUIET or now - self.started > self.LONGEST:
                    self.timed_out = 'no output for 3 minutes' if now - last[0] > self.QUIET else 'longer than 15 minutes'
                    try:
                        process.kill()
                    except OSError:
                        pass
                    return
                time.sleep(1)
        threading.Thread(target=watch, daemon=True, name='mona-latex-watch').start()
        for line in iter(process.stdout.readline, b''):
            last[0] = time.time()
            self.output.append(line.decode('utf8', errors='replace'))
        return process.wait()

    def _log(self) -> str:
        try:
            return (self.project / tex.BUILD_DIR / (self.main.stem + '.log')).read_text(encoding='utf8',
                                                                                         errors='replace')
        except OSError:
            return ''.join(self.output)

    timed_out = ''

    def _run(self):
        try:
            self._compile()
        except Exception as exc:                          # noqa: BLE001 — 0.23.2: always reported, never "Compiling…" forever
            self.done(self, False, f'The compilation could not run: {exc.__class__.__name__}: {exc}\n\n'
                      + ''.join(self.output)[-6000:], '', time.time() - self.started)

    def _compile(self):
        chosen = tex.best_engine(self.wanted)
        if chosen is None:
            self.done(self, False, 'There is no LaTeX on the computer where Mona runs yet. Press "Install LaTeX" '
                      '(one click, no administrator).\n\n' + tex.install_hint(), '', 0.0)
            return
        self.engine = chosen
        out = self.project / tex.BUILD_DIR
        if self.clean and out.is_dir():
            shutil.rmtree(out, ignore_errors=True)
        out.mkdir(exist_ok=True)
        for folder in {p.parent for p in self.project.rglob('*.tex')}:
            try:
                rel = folder.relative_to(self.project)
            except ValueError:
                continue
            if rel.parts and not any(part in latex_project.IGNORED_NAMES for part in rel.parts):
                (out / rel).mkdir(parents=True, exist_ok=True)
        rel_main = self.main.relative_to(self.project)
        queue = list(tex.compile_steps(chosen, rel_main))
        passes, code = 0, 0
        while queue and not self.stopped:
            code = self._step(queue.pop(0))
            passes += 1
            if not queue and chosen not in ('latexmk', 'tectonic') and passes < 5:
                log = self._log()
                if passes == 1:
                    bib = tex.bibliography_step(self.main, tex.BUILD_DIR)
                    if bib:
                        queue.append(bib)
                        queue += tex.compile_steps(chosen, rel_main)
                        queue += tex.compile_steps(chosen, rel_main)
                if not queue and tex.needs_rerun(log) and passes < 3:
                    queue += tex.compile_steps(chosen, rel_main)
        seconds = time.time() - self.started
        if self.stopped:
            self.done(self, False, 'Compilation stopped.', '', seconds)
            return
        if self.timed_out:
            self.done(self, False, f'The compilation was stopped: {self.timed_out}. The last lines it printed:\n\n'
                      + ''.join(self.output)[-6000:], '', seconds)
            return
        pdf = self.project / tex.BUILD_DIR / (self.main.stem + '.pdf')
        log = self._log()
        if chosen == 'tectonic' and not log:
            log = ''.join(self.output)
        full = log or ''.join(self.output)
        if chosen == 'latexmk':
            full = full + '\n\n----- latexmk -----\n' + ''.join(self.output)[-6000:]
        self.done(self, code == 0 and pdf.is_file(), full, str(pdf) if pdf.is_file() else '', seconds)

    def stop(self):
        self.stopped = True
        if self.process is not None and self.process.poll() is None:
            try:
                self.process.kill()
            except OSError:
                pass


class Documents:
    def __init__(self, engine):
        self.engine = engine
        self.root = Path(engine.root)
        settings.configure(self.root)
        self._lock = threading.Lock()
        self.compiles: dict[str, _Compile] = {}
        self.results: dict[str, dict] = {}        # project path -> last compile result
        self.installs: dict[str, dict] = {}
        self.open: dict[str, dict] = {}           # 'latex' | 'slides' -> what a page shows (path, file, line …)

    # ================================================================ basics
    def conf(self) -> dict:
        settings.configure(self.root)
        return settings.load()

    def update_settings(self, changes: dict) -> dict:
        settings.configure(self.root)
        changes = {k: v for k, v in (changes or {}).items() if k in settings.DEFAULTS and k not in (
            'recent_latex', 'recent_slides', 'migrated_from', 'latex_auto_tried')}
        conf = settings.save(changes)
        self.changed('settings')
        return self.public_settings(conf)

    def public_settings(self, conf: dict | None = None) -> dict:
        conf = conf or self.conf()
        out = {k: v for k, v in conf.items() if k not in ('recent_latex', 'recent_slides', 'migrated_from')}
        out['documents_home'] = str(settings.documents_home(conf))
        out['overleaf_token'] = bool(settings.get_token())
        return out

    def roots(self) -> list[Path]:
        conf = self.conf()
        return [settings.latex_root(conf), settings.slides_root(conf), settings.templates_root(conf),
                settings.posters_root(conf), *(settings.documents_home(conf) / n for n in ('CAD', 'Apps', 'Boards'))]      # 0.26

    def ensure(self) -> dict:
        return store.ensure(self.conf())

    def changed(self, kind: str, path: str = '', by: str = 'you', **extra):
        try:
            self.engine.events.publish('docs.changed', kind=kind, path=str(path), by=by, **extra)
        except Exception:
            pass

    def context_text(self) -> str:
        conf = self.conf()
        open_parts = []
        for kind, label in (('latex', 'LaTeX project'), ('slides', 'presentation'), ('poster', 'poster project')):
            o = self.open.get(kind)
            if o and time.time() - o.get('at', 0) < 3600:
                open_parts.append(f"{label} `{o.get('path')}`" + (f", file {o['file']}" if o.get('file') else '')
                                  + (f", line {o['line']}" if o.get('line') else '')
                                  + (f", slide {o['slide']}" if o.get('slide') else ''))
        return protocol.agent_context(str(settings.latex_root(conf)), str(settings.slides_root(conf)),
                                      '; '.join(open_parts), str(settings.posters_root(conf)))

    def report_open(self, kind: str, data: dict):
        if kind not in ('latex', 'slides', 'poster', 'cad'):
            raise DocError('unknown page')
        data = {k: data.get(k) for k in ('path', 'file', 'line', 'slide', 'selection') if data.get(k) not in (None, '')}
        if data.get('selection'):
            data['selection'] = str(data['selection'])[:4000]
        data['at'] = time.time()
        self.open[kind] = data

    # ================================================================ paths
    def _inside(self, path: Path, root: Path) -> bool:
        try:
            path.resolve().relative_to(root.resolve())
            return True
        except (ValueError, OSError):
            return False

    def latex_project(self, path: str) -> Path:
        conf = self.conf()
        p = Path(str(path or '')).expanduser()
        if not p.is_absolute():
            p = settings.latex_root(conf) / str(path)
        p = p.resolve()
        if not (self._inside(p, settings.latex_root(conf)) or str(p) in conf['recent_latex']):
            raise PermissionError('This folder is not one of your LaTeX projects')
        if not p.is_dir():
            raise KeyError('no such project')
        return p

    def deck_path(self, path: str) -> Path:
        conf = self.conf()
        p = Path(str(path or '')).expanduser()
        if not p.is_absolute():
            p = settings.slides_root(conf) / str(path)
        p = deck_model.deck_file(p.resolve())
        if not (self._inside(p, settings.slides_root(conf)) or str(p) in conf['recent_slides']
                or str(p.parent) in conf['recent_slides'] or self._inside(p, settings.posters_root(conf))
                or self._inside(p, asset_library.studio_root(conf))):      # 0.22: a drawing of the asset studio
            raise PermissionError('This is not one of your presentations')
        if not p.is_file():
            raise KeyError('no such presentation')
        return p

    @staticmethod
    def _file(project: Path, rel: str) -> Path:
        rel = str(rel or '').replace('\\', '/').lstrip('/')
        target = (project / rel).resolve()
        if not rel or not target.is_relative_to(project.resolve()):
            raise PermissionError('The path must stay inside the project')
        return target

    # ================================================================ LaTeX: projects
    def latex_overview(self) -> dict:
        self.ensure()
        conf = self.conf()
        root = settings.latex_root(conf)
        projects = []
        for folder in sorted((p for p in root.iterdir() if p.is_dir() and not p.name.startswith('.')),
                             key=lambda p: -p.stat().st_mtime):
            main = latex_project.main_file(folder)
            if main is None:
                continue
            projects.append(self._latex_entry(folder, main))
        recent = [self._latex_entry(p, latex_project.main_file(p)) for p in settings.recent('latex')
                  if p.is_dir() and latex_project.main_file(p) is not None]
        found = tex.available_engines()
        if not found:                                    # 0.33.1: installed when LaTeX is first used, not at start
            self.auto_latex()
        return {'root': str(root), 'projects': projects, 'recent': recent,
                'templates': [self._template(t) for t in templates.list_templates('latex')],
                'engines': {'labels': settings.ENGINE_LABELS, 'found': sorted(found)},
                'tex': bool(found), 'install_hint': tex.install_hint(), 'settings': self.public_settings(conf),
                'own_engine': 'tectonic' in found and len(found) == 1,
                'packages': LATEX_PACKAGES}

    @staticmethod
    def _latex_entry(folder: Path, main: Path | None) -> dict:
        pdf = folder / tex.BUILD_DIR / ((main.stem if main else 'main') + '.pdf')
        return {'name': folder.name, 'path': str(folder), 'main': main.relative_to(folder).as_posix() if main else '',
                'modified': max((f.stat().st_mtime for f in latex_project.project_files(folder)), default=0),
                'pdf': pdf.is_file(), 'overleaf': overleaf.OverleafClient.linked_project(folder) or ''}

    @staticmethod
    def _place(folder: str, default: Path) -> Path:
        """0.24: the folder a new project goes into — the one the user chose in the New dialog, else the default
        folder (Settings › General › Default folder) of its kind."""
        folder = str(folder or '').strip()
        if not folder:
            return Path(default)
        place = Path(folder).expanduser()
        if not place.is_absolute():
            raise DocError('choose a full folder path')
        try:
            place.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise DocError(f'this folder cannot be used: {exc.strerror or exc}') from exc
        return place

    @staticmethod
    def _template(t) -> dict:
        return {'name': t.name, 'label': t.label, 'description': t.description, 'category': t.category}

    def latex_create(self, name: str, template: str = '', folder: str = '') -> dict:
        conf = self.conf()
        self.ensure()
        chosen = templates.find('latex', template or conf.get('latex_default_template', 'Article')) if \
            template != '(none)' else None
        folder = latex_project.create_project(self._place(folder, settings.latex_root(conf)), name or 'Untitled',
                                              chosen.path if chosen else None, author=conf.get('author', ''))
        settings.add_recent('latex', folder)
        self.changed('latex', str(folder))
        return self.latex_info(str(folder))

    def latex_import(self, data, name: str = '') -> dict:
        """A project from what the user gave: an archive of a project (.zip), or one file (a .tex, mostly) that
        becomes a new project; more files follow with ``latex_upload``. 0.20: one Import for everything.
        0.31.4: ``data`` can be a file on disk (a big upload), which is then unpacked from there."""
        self.ensure()
        root = settings.latex_root(self.conf())
        on_disk = isinstance(data, Path)
        if on_disk:
            with open(data, 'rb') as f:
                head = f.read(2)
        else:
            head = data[:2]
        if not head == b'PK':                          # not an archive: a project around this one file
            file_name = Path(name or 'main.tex').name or 'main.tex'
            stem = re.sub(r'[^\w .-]+', '_', Path(file_name).stem).strip(' .') or 'Imported'
            folder = Path(root) / stem
            n = 2
            while folder.exists():
                folder = Path(root) / f'{stem} {n}'
                n += 1
            folder.mkdir(parents=True)
            if '.' not in file_name:
                file_name += '.tex'
            if on_disk:
                shutil.copyfile(data, folder / file_name)
            else:
                (folder / file_name).write_bytes(data)
            settings.add_recent('latex', folder)
            self.changed('latex', str(folder))
            return self.latex_info(str(folder))
        name = re.sub(r'\.zip$', '', name or '', flags=re.I)
        if on_disk:
            folder = latex_project.import_zip(data, settings.latex_root(self.conf()), name or 'project')
        else:
            with tempfile.TemporaryDirectory() as tmp:
                archive = Path(tmp) / ((name or 'project') + '.zip')
                archive.write_bytes(data)
                folder = latex_project.import_zip(archive, settings.latex_root(self.conf()), name or None)
        settings.add_recent('latex', folder)
        self.changed('latex', str(folder))
        return self.latex_info(str(folder))

    def latex_open_folder(self, path: str) -> dict:
        """Open a project folder outside Mona's LaTeX folder (the engine computer only)."""
        folder = Path(path).expanduser().resolve()
        if not latex_project.is_project(folder):
            raise DocError('This folder has no .tex file with \\documentclass.')
        settings.add_recent('latex', folder)
        return self.latex_info(str(folder))

    def latex_info(self, path: str) -> dict:
        project = self.latex_project(path)
        settings.add_recent('latex', project) if str(project) not in self.conf()['recent_latex'][:1] else None
        main = latex_project.main_file(project)
        meta = latex_project.project_meta(project)
        files = []
        for f in latex_project.project_files(project):
            rel = f.relative_to(project).as_posix()
            if f.name == '.keep' or f.name.startswith('.preview_'):
                continue
            files.append({'path': rel, 'size': f.stat().st_size, 'mtime': f.stat().st_mtime,
                          'text': f.suffix.lower() in latex_project.TEXT_SUFFIXES or f.suffix == ''})
        folders = sorted({p.relative_to(project).as_posix() for p in project.rglob('*') if p.is_dir()
                          and not any(part in latex_project.IGNORED_NAMES for part in p.relative_to(project).parts)})
        texs = [f['path'] for f in files if f['path'].endswith('.tex')]
        pdf = project / tex.BUILD_DIR / ((main.stem if main else 'main') + '.pdf')
        result = self.results.get(str(project))
        return {'name': project.name, 'path': str(project), 'main': main.relative_to(project).as_posix() if main else '',
                'engine': meta.get('engine') or self.conf().get('latex_engine', 'latexmk'), 'files': files,
                'folders': folders, 'tex_files': texs, 'pdf': pdf.is_file(),
                'pdf_mtime': pdf.stat().st_mtime if pdf.is_file() else 0,
                'overleaf': overleaf.OverleafClient.linked_project(project) or '',
                'compiling': str(project) in self.compiles, 'result': result,
                'signature': self.signature(project)}

    @staticmethod
    def signature(project: Path) -> float:
        """Changes on disk (an agent, Overleaf pull, another device): the newest file time of the project."""
        best = 0.0
        for f in latex_project.project_files(project):
            try:
                best = max(best, f.stat().st_mtime)
            except OSError:
                pass
        return best

    def latex_meta(self, path: str, main: str = '', engine: str = '') -> dict:
        project = self.latex_project(path)
        changes = {}
        if main:
            if not self._file(project, main).is_file():
                raise KeyError('no such file')
            changes['main'] = main
        if engine:
            if engine not in settings.ENGINES:
                raise DocError('unknown compiler')
            changes['engine'] = engine
        latex_project.save_project_meta(project, **changes)
        return self.latex_info(path)

    # ================================================================ LaTeX: files
    def latex_read(self, path: str, rel: str) -> dict:
        project = self.latex_project(path)
        target = self._file(project, rel)
        if not target.is_file():
            raise KeyError('no such file')
        st = target.stat()
        if st.st_size > MAX_TEXT_FILE:
            return {'path': rel, 'binary': True, 'size': st.st_size, 'mtime': st.st_mtime}
        data = target.read_bytes()
        if b'\0' in data[:8000]:
            return {'path': rel, 'binary': True, 'size': st.st_size, 'mtime': st.st_mtime}
        return {'path': rel, 'content': data.decode('utf8', errors='replace'), 'mtime': st.st_mtime}

    def latex_raw(self, path: str, rel: str) -> tuple[bytes, str]:
        project = self.latex_project(path)
        target = self._file(project, rel)
        if not target.is_file():
            raise KeyError('no such file')
        import mimetypes
        return target.read_bytes(), mimetypes.guess_type(target.name)[0] or 'application/octet-stream'

    def latex_write(self, path: str, rel: str, content: str, base_mtime=None, by: str = 'you') -> dict:
        project = self.latex_project(path)
        target = self._file(project, rel)
        if base_mtime and target.is_file() and abs(target.stat().st_mtime - float(base_mtime)) > 0.001:
            current = target.read_bytes().decode('utf8', errors='replace')     # as latex_read gives it
            if current != content:
                return {'conflict': True, 'content': current, 'mtime': target.stat().st_mtime}
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name('.' + target.name + '.mona-tmp')
        tmp.write_text(content, encoding='utf8', newline='')         # the text as it is (no \r\n added on Windows)
        os.replace(tmp, target)
        self.changed('latex', str(project), by=by, file=rel)
        return {'path': rel, 'mtime': target.stat().st_mtime}

    def latex_create_file(self, path: str, rel: str, folder: bool = False) -> dict:
        project = self.latex_project(path)
        target = self._file(project, rel)
        if target.exists():
            raise FileExistsError('That name exists already')
        if folder:
            target.mkdir(parents=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('', encoding='utf8')
        self.changed('latex', str(project), file=rel)
        return {'path': rel}

    def latex_upload(self, path: str, rel: str, data: bytes) -> dict:
        project = self.latex_project(path)
        target = self._file(project, rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        self.changed('latex', str(project), file=rel)
        return {'path': target.relative_to(project).as_posix()}

    def latex_rename(self, path: str, rel: str, to: str) -> dict:
        project = self.latex_project(path)
        source, target = self._file(project, rel), self._file(project, to)
        if not source.exists():
            raise KeyError('no such file')
        if target.exists():
            raise FileExistsError('That name exists already')
        target.parent.mkdir(parents=True, exist_ok=True)
        source.rename(target)
        meta = latex_project.project_meta(project)
        if meta.get('main') == rel:
            latex_project.save_project_meta(project, main=to)
        self.changed('latex', str(project), file=to)
        return {'path': to}

    def latex_delete(self, path: str, rel: str) -> dict:
        project = self.latex_project(path)
        target = self._file(project, rel)
        if target.is_dir():
            shutil.rmtree(target)
        elif target.is_file():
            target.unlink()
        else:
            raise KeyError('no such file')
        self.changed('latex', str(project), file=rel)
        return {'deleted': True}

    def latex_copy(self, path: str, name: str) -> dict:
        project = self.latex_project(path)
        target = latex_project.copy_project(project, project.parent if self._inside(
            project, settings.latex_root(self.conf())) else settings.latex_root(self.conf()), name)
        settings.add_recent('latex', target)
        self.changed('latex', str(target))
        return self.latex_info(str(target))

    def latex_save_template(self, path: str, name: str, include_figures: bool = False) -> dict:
        project = self.latex_project(path)
        target = templates.save_latex_template(project, name, include_figures=include_figures)
        return {'template': str(target)}

    def latex_zip(self, path: str) -> bytes:
        project = self.latex_project(path)
        with tempfile.TemporaryDirectory() as tmp:
            out = latex_project.export_zip(project, Path(tmp) / (project.name + '.zip'))
            return out.read_bytes()

    def latex_pdf(self, path: str) -> bytes:
        project = self.latex_project(path)
        main = latex_project.main_file(project)
        pdf = project / tex.BUILD_DIR / ((main.stem if main else 'main') + '.pdf')
        if not pdf.is_file():
            raise KeyError('Compile the project first')
        return pdf.read_bytes()

    def latex_word_count(self, path: str) -> dict:
        project = self.latex_project(path)
        main = latex_project.main_file(project)
        total, files = 0, []
        for f in sorted(project.rglob('*.tex')):
            if tex.BUILD_DIR in f.parts:
                continue
            text = f.read_text(encoding='utf8', errors='replace')
            if f != main and '\\begin{document}' not in text:
                text = '\\begin{document}' + text + '\\end{document}'
            n = tex.word_count(text)
            total += n
            files.append({'file': f.relative_to(project).as_posix(), 'words': n})
        return {'total': total, 'files': files}

    # ---- 0.31.6: SyncTeX (asked for: double-click a word, the PDF shows its place; double-click the PDF, the line)
    def _synctex(self, path: str):
        from . import synctex
        project = self.latex_project(path)
        main = latex_project.main_file(project)
        found = synctex.find(project / tex.BUILD_DIR, main.stem if main else 'main')
        if found is None:
            raise DocError('Compile once to link the text and the PDF')
        return project, synctex.load(found, project)

    def latex_synctex_forward(self, path: str, file: str, line: int) -> dict:
        from . import synctex
        project, data = self._synctex(path)
        target = (project / file).resolve()
        if project.resolve() not in target.parents:
            raise DocError('not a file of this project')
        return {'boxes': synctex.forward(data, target, max(1, line))}

    def latex_synctex_inverse(self, path: str, page: int, x: float, y: float) -> dict:
        from . import synctex
        project, data = self._synctex(path)
        hit = synctex.inverse(data, page, x, y)
        if not hit:
            return {'file': '', 'line': 0}
        p = Path(hit['file'])
        try:
            rel = p.relative_to(project.resolve()).as_posix()
        except ValueError:
            return {'file': '', 'line': 0}          # a file outside the project (a class, a package)
        return {'file': rel, 'line': hit['line']}

    def latex_check(self, text: str, language: str = '') -> dict:
        """0.31.6: spelling and grammar mistakes of a piece of LaTeX, with offsets in that piece."""
        from . import grammar
        conf = self.conf()
        if not conf.get('latex_grammar', True):
            return {'matches': [], 'off': True}
        from .. import privacy
        from . import grammar_local
        server = conf.get('latex_grammar_server') or ''
        if not server and grammar_local.installed():     # 0.33.1: Mona's own checker, on this computer
            server = grammar_local.SERVER.ensure()
            if not server:
                return {'matches': [], 'retry': 4, 'starting': True}      # it starts (a few seconds)
        if not server and grammar.local_server():       # 0.33: a LanguageTool running here is used first
            server = grammar.local_server()
        if not server and os.environ.get('MONA_NO_PUBLIC_GRAMMAR'):
            return {'matches': [], 'off': True}
        if not server:
            main = dict(getattr(self.engine, 'conf', {}) or {}) if not isinstance(self.engine, str) else {}
            if not privacy.setting(main, 'privacy_public_grammar'):
                raise ValueError('install the checker that runs on this computer: Settings › Privacy & offline AI › '
                                 'Spelling and grammar (one click). Nothing is sent to the internet.')
            server = grammar.DEFAULT_SERVER
        if not privacy.is_local_url(server):
            from urllib.parse import urlsplit
            privacy.record('Spelling and grammar', urlsplit(server).hostname or server, 'check a LaTeX text', len(text))
        return grammar.check(text, language or conf.get('latex_grammar_language') or 'auto', server,
                             mother=conf.get('latex_grammar_mother') or '')

    def latex_complete(self, path: str, kind: str, texts: list | None = None) -> dict:
        project = self.latex_project(path)
        texts = list(texts or [])
        if kind == 'command':
            return {'words': sorted(set(latex_project.COMMANDS) | set(latex_project.user_commands(texts)))}
        if kind == 'env':
            return {'words': latex_project.ENVIRONMENTS}
        if kind == 'ref':
            extra = [f.read_text(encoding='utf8', errors='replace') for f in project.rglob('*.tex')
                     if tex.BUILD_DIR not in f.parts]
            return {'words': latex_project.labels(texts + extra)}
        if kind == 'cite':
            return {'words': latex_project.bib_keys(project)}
        if kind == 'package':
            return {'words': LATEX_PACKAGES}
        files = []
        for f in latex_project.project_files(project):
            rel = f.relative_to(project).as_posix()
            files.append(rel[:-4] if rel.endswith('.tex') else rel)
        return {'words': files}

    def latex_outline(self, text: str) -> dict:
        return {'outline': [{'level': e.level, 'title': e.title, 'line': e.line}
                            for e in latex_project.outline(text or '')],
                'words': tex.word_count(text or '')}

    # ---- figures, packages, snippets (the text itself is edited by the page, so Ctrl+Z undoes it)
    def latex_figure(self, path: str, name: str, data: bytes) -> dict:
        project = self.latex_project(path)
        folder = self.conf().get('latex_figures_folder', 'figures') or 'figures'
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / Path(name or 'figure.png').name
            source.write_bytes(data)
            if source.suffix.lower() == '.svg':
                converted = source.with_suffix('.pdf')
                if render.svg_to_pdf(source, converted):
                    source = converted
            placed = latex_project.add_figure(project, source, folder)
        self.changed('latex', str(project), file=placed.relative_to(project).as_posix())
        return {'path': placed.relative_to(project).as_posix()}

    @staticmethod
    def figure_text(text: str, cursor: int, relative: str, caption: str = '') -> dict:
        new, start, end = latex_project.insert_figure_text(text or '', int(cursor or 0), relative, caption)
        return {'text': new, 'start': start, 'end': end}

    @staticmethod
    def ensure_packages(text: str, names: list, options: str = '') -> dict:
        added = []
        for name in names:
            if not tex_packages.package_name_valid(name):
                raise DocError('Not a package name: ' + name)
            new = latex_project.ensure_package(text, name, options)
            if new != text:
                added.append(name)
                text = new
        missing = [n for n in names if tex.which('kpsewhich') and not tex_packages.is_installed(f'{n}.sty')
                   and not tex_packages.is_installed(f'{n}.cls')]
        return {'text': text, 'added': added, 'missing': missing}

    @staticmethod
    def table_snippet(rows: int, cols: int, booktabs: bool) -> dict:
        return {'snippet': latex_project.table_snippet(max(1, min(60, int(rows))), max(1, min(20, int(cols))),
                                                      bool(booktabs))}

    # ================================================================ LaTeX: compiling
    def latex_compile(self, path: str, clean: bool = False, wait: float = 0.0, start: bool = True) -> dict:
        """Compiles the project (unless it is compiling already) and waits up to ``wait`` seconds. ``start=False``
        only reports (and waits for) a compilation that is running, and the last result."""
        project = self.latex_project(path)
        if not start:
            key = str(project)
            end = time.time() + wait
            while key in self.compiles and time.time() < end:
                time.sleep(0.2)
            return {'compiling': key in self.compiles, 'result': self.results.get(key)}
        main = latex_project.main_file(project)
        if main is None:
            raise DocError('No .tex file with \\documentclass in this project.')
        key = str(project)
        done_event = threading.Event()
        with self._lock:
            running = self.compiles.get(key)
            if running is None:
                engine = latex_project.project_meta(project).get('engine') or self.conf().get('latex_engine')

                def finished(job, ok, log, pdf, seconds, k=key, m=main):
                    summary = tex.parse_log(log, m.relative_to(project).as_posix())
                    needs = tex_packages.needs(log)
                    result = {'ok': bool(ok), 'pdf': bool(pdf), 'seconds': round(seconds, 2),
                              'engine': job.engine or job.wanted, 'log': log[-400_000:], 'at': time.time(),
                              'entries': [{'level': e.level, 'message': e.message, 'file': e.file, 'line': e.line,
                                           'context': e.context, 'where': e.location()} for e in summary.entries],
                              'errors': len(summary.errors), 'warnings': len(summary.warnings),
                              'badboxes': len(summary.badboxes),
                              'needs': [{'kind': n.kind, 'file': n.file, 'package': n.package, 'label': n.label(),
                                         'detail': n.detail} for n in needs]}
                    with self._lock:
                        self.compiles.pop(k, None)
                        self.results[k] = result
                    self.changed('latex', k, by='compile', compiled=True)
                    done_event.set()
                self.compiles[key] = _Compile(project, main, engine, bool(clean), finished)
                self.changed('latex', key, by='compile', compiling=True)
            else:
                done_event = None
        if wait and done_event is not None:
            done_event.wait(wait)
        elif wait:
            end = time.time() + wait
            while key in self.compiles and time.time() < end:
                time.sleep(0.2)
        return {'compiling': key in self.compiles, 'result': self.results.get(key)}

    def latex_stop(self, path: str) -> dict:
        project = self.latex_project(path)
        job = self.compiles.get(str(project))
        if job is not None:
            job.stop()
        return {'stopped': job is not None}

    def latex_clean(self, path: str) -> dict:
        project = self.latex_project(path)
        shutil.rmtree(project / tex.BUILD_DIR, ignore_errors=True)
        self.results.pop(str(project), None)
        return {'ok': True}

    def latex_install(self, packages: list, update: bool = False) -> dict:
        """Install or update LaTeX packages on the engine computer (in the background); progress in ``installs``."""
        needs = []
        for p in packages or []:
            name = str(p.get('package') or '')
            if not tex_packages.package_name_valid(name):
                raise DocError('Not a package name: ' + name)
            needs.append(tex_packages.Need(p.get('kind') or ('outdated' if update else 'missing'),
                                           str(p.get('file') or ''), name))
        if tex_packages.manager() is None:
            raise DocError('No LaTeX package manager was found.\n\n' + tex.install_hint())
        job = {'id': os.urandom(5).hex(), 'running': True, 'lines': [], 'ok': None, 'message': '',
               'packages': [n.package for n in needs]}
        self.installs[job['id']] = job

        def work():
            try:
                ok, message = tex_packages.install(needs, bool(update), log=job['lines'].append)
            except Exception as exc:
                ok, message = False, str(exc)
            job.update(running=False, ok=ok, message=message)
            self.changed('latex-install', job['id'], ok=ok)
        threading.Thread(target=work, daemon=True).start()
        return job

    def _job(self, work, **extra) -> dict:
        job = dict({'id': os.urandom(5).hex(), 'running': True, 'lines': [], 'ok': None, 'message': ''}, **extra)
        self.installs[job['id']] = job

        def run():
            try:
                ok, message = work(job['lines'].append)
            except Exception as exc:
                ok, message = False, str(exc)
            job.update(running=False, ok=ok, message=message)
            self.changed('latex-install', job['id'], ok=ok)
        threading.Thread(target=run, daemon=True).start()
        return job

    def engine_install(self) -> dict:
        """0.20: install Mona's own LaTeX engine into its data folder (no administrator); a job like
        ``latex_install`` (``GET …/latex/install/{id}``). 0.22: one install at a time — a second request while one
        runs gets the running job, so the button, the installer and the automatic install never overlap."""
        from . import tex_install
        running = next((j for j in self.installs.values() if j.get('engine') and j.get('running')), None)
        if running is not None:
            return running
        return self._job(lambda log: (True, 'LaTeX is ready: ' + tex_install.install_engine(log)), packages=[],
                         engine=True)

    def latex_status(self) -> dict:
        """0.22: is there a LaTeX on the computer where Mona runs, which one, and is an install going on?"""
        from . import tex_install
        found = tex.available_engines()
        own = str(tex_install.tools_dir())
        job = next((j for j in self.installs.values() if j.get('engine') and j.get('running')), None)
        last = next((j for j in reversed(list(self.installs.values())) if j.get('engine') and not j.get('running')), None)
        conf = self.conf()
        return {'installed': bool(found), 'engines': sorted(found),
                'own': any(str(path).startswith(own) for path in found.values()),
                'where': 'Mona\'s own engine' if found and all(str(p).startswith(own) for p in found.values())
                else ('the LaTeX of this computer' if found else ''),
                'job': job, 'last': last, 'auto': bool(conf.get('latex_auto_install', True)),
                'hint': tex.install_hint()}

    def auto_latex(self) -> dict | None:
        """0.22: the first time LaTeX is used on a computer without LaTeX (0.33.1: not at start), Mona's own engine is installed in the background
        (once; Settings › Code › LaTeX turns this off). Returns the job, or ``None`` when there is nothing to do."""
        if os.environ.get('AGENT_HUB_NO_AUTO_REFRESH'):
            return None
        try:
            conf = self.conf()
            if not conf.get('latex_auto_install', True) or conf.get('latex_auto_tried') or tex.available_engines():
                return None
            settings.save({'latex_auto_tried': True})
            return self.engine_install()
        except Exception:
            return None

    @staticmethod
    def package_search(text: str) -> dict:
        from . import tex_install
        return {'packages': tex_install.search(text)}

    def package_install(self, name: str) -> dict:
        """0.20: install one package by its name with whatever this computer has (a job)."""
        from . import tex_install
        name = str(name or '').strip()
        if not tex_packages.package_name_valid(name):
            raise DocError('Not a package name: ' + name)
        return self._job(lambda log: tex_install.install_package(name, log), packages=[name])

    def install_info(self) -> dict:
        kind = tex_packages.manager()
        how = {'miktex': 'MiKTeX (for your account)',
               'tlmgr': 'TeX Live (tlmgr' + (', user mode: into ~/texmf' if tex_packages._is_debian_texlive() else '')
               + ')', 'apt': 'apt (needs the administrator password on that computer)'}.get(kind or '', '')
        return {'manager': kind or '', 'how': how}

    # ================================================================ Overleaf
    def overleaf_info(self) -> dict:
        conf = self.conf()
        return {'server': conf['overleaf_server'], 'git_url': conf['overleaf_git_url'],
                'projects': conf['overleaf_projects'], 'token': bool(settings.get_token()),
                'git': bool(overleaf.git_executable())}

    def overleaf_token(self, token: str) -> dict:
        return {'result': settings.set_token(token)}

    def overleaf_run(self, path: str, action: str, project_id: str = '', message: str = '') -> dict:
        project = self.latex_project(path)
        client = overleaf.OverleafClient(self.conf())
        try:
            if action == 'link':
                pid = overleaf.project_id_from_url(project_id)
                if not pid:
                    raise DocError('Paste the link or the id of the online project')
                client.link_project(project, pid)
                known = self.conf()['overleaf_projects']
                if not any(p.get('id') == pid for p in known):
                    settings.save({'overleaf_projects': known + [{'name': project.name, 'id': pid}]})
                result = 'linked'
            elif action == 'push':
                result = client.push_project(project, message)
            elif action == 'pull':
                result = client.pull_project(project)
            else:
                raise DocError('unknown action')
        except overleaf.OverleafError as exc:
            raise DocError(str(exc)) from exc
        self.changed('latex', str(project), by='overleaf')
        linked = overleaf.OverleafClient.linked_project(project) or ''
        return {'result': str(result), 'linked': linked,
                'page': overleaf.project_page(linked, self.conf()) if linked else ''}

    def overleaf_import(self, project_id: str, name: str = '') -> dict:
        """Import from Overleaf…: clone an Overleaf project as a new local project (linked to it)."""
        pid = overleaf.project_id_from_url(project_id)
        if not pid:
            raise DocError('Paste the link or the id of the online project')
        self.ensure()
        target = latex_project.unique_folder(settings.latex_root(self.conf()), name or ('Online project ' + pid[:6]))
        try:
            folder = overleaf.OverleafClient(self.conf()).clone_project(pid, target)
        except overleaf.OverleafError as exc:
            raise DocError(str(exc)) from exc
        known = self.conf()['overleaf_projects']
        if not any(p.get('id') == pid for p in known):
            settings.save({'overleaf_projects': known + [{'name': Path(folder).name, 'id': pid}]})
        settings.add_recent('latex', folder)
        self.changed('latex', str(folder))
        return self.latex_info(str(folder))

    def overleaf_upload(self, project_id: str, folder: str, name: str, data: bytes) -> dict:
        client = overleaf.OverleafClient(self.conf())
        pid = overleaf.project_id_from_url(project_id)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / Path(name).name
            source.write_bytes(data)
            try:
                placed = client.upload(pid, [source], folder or 'figures')
            except overleaf.OverleafError as exc:
                raise DocError(str(exc)) from exc
        settings.save({'overleaf_last_project': pid, 'overleaf_last_folder': folder or 'figures'})
        return {'placed': placed}

    # ================================================================ presentations
    def slides_overview(self) -> dict:
        self.ensure()
        conf = self.conf()
        try:
            asset_library.ensure_templates(conf)            # 0.22: the Scientific Graphics templates, once
        except Exception:
            pass
        root = settings.slides_root(conf)
        decks = []
        for folder in sorted((p for p in root.iterdir() if p.is_dir() and not p.name.startswith('.')),
                             key=lambda p: -p.stat().st_mtime):
            file = deck_model.deck_file(folder)
            if file.is_file():
                decks.append(self._deck_entry(file))
        recent = [self._deck_entry(deck_model.deck_file(p)) for p in settings.recent('slides')
                  if deck_model.deck_file(p).is_file()]
        return {'root': str(root), 'decks': decks, 'recent': recent, 'layouts': deck_model.LAYOUTS,
                'sizes': list(settings.SLIDE_SIZES),
                'poster_sizes': {name: list(size) for name, size in settings.POSTER_SIZES.items()},     # 0.21
                'poster_paper': {name: list(size) for name, size in settings.POSTER_PAPER.items()},     # 0.22 (mm)
                'templates': [self._template(t) for t in templates.list_templates('slides')],
                'settings': self.public_settings(conf), 'tex': bool(tex.which('pdflatex') or tex.which('lualatex')),
                'pptx': _has_pptx()}

    @staticmethod
    def _deck_entry(file: Path) -> dict:
        try:
            title = json.loads(file.read_text(encoding='utf8')).get('title') or file.parent.name
        except (OSError, ValueError):
            title = file.parent.name
        return {'title': title, 'path': str(file), 'folder': file.parent.name, 'modified': file.stat().st_mtime}

    def slides_create(self, name: str, template: str = '', size: str = '', folder: str = '') -> dict:
        conf = self.conf()
        self.ensure()
        data = None
        wanted = template or conf.get('slides_default_template', '')
        if wanted and wanted != '(none)':
            try:
                data = templates.load_slides_template(wanted)
            except templates.TemplateError:
                data = None
        file = deck_model.create_project(self._place(folder, settings.slides_root(conf)), name or 'Presentation',
                                         size=size if size in settings.SLIDE_SIZES else conf.get('slides_size', '16:9'),
                                         template=data)
        settings.add_recent('slides', file)
        self.changed('slides', str(file))
        return self.slides_get(str(file))

    def slides_import(self, data, name: str, kind: str) -> dict:
        self.ensure()
        root = settings.slides_root(self.conf())
        with tempfile.TemporaryDirectory(dir=root, prefix='.import-') as tmp:   # 0.31.4: a big upload moves here
            source = Path(tmp) / Path(name or ('import.' + kind)).name
            if isinstance(data, Path):
                shutil.move(str(data), str(source))
            else:
                source.write_bytes(data)
            if source.suffix.lower() == '.pptx' or kind == 'pptx':
                from .pptx_io import import_pptx, PptxUnavailable
                try:
                    file = import_pptx(source, root)
                except PptxUnavailable as exc:
                    raise DocError(str(exc)) from exc
            else:
                file = deck_model.import_zip(source, root)
        settings.add_recent('slides', file)
        self.changed('slides', str(file))
        return self.slides_get(str(file))

    def slides_get(self, path: str) -> dict:
        file = self.deck_path(path)
        conf = self.conf()
        is_poster = self._inside(file, settings.posters_root(conf))     # 0.21: a poster is not a recent presentation
        is_studio = self._inside(file, asset_library.studio_root(conf))  # 0.22: nor is a drawing of the studio
        if not is_poster and not is_studio and str(file) not in conf['recent_slides'][:1]:
            settings.add_recent('slides', file)
        return {'path': str(file), 'folder': str(file.parent), 'deck': deck_model.load(file),
                'mtime': file.stat().st_mtime, 'poster': is_poster,
                'paper': list(settings.POSTER_PAPER.get(deck_model.load(file)['size'], ())) or None}

    def slides_save(self, path: str, deck: dict, base_mtime=None, by: str = 'you') -> dict:
        file = self.deck_path(path)
        if base_mtime and abs(file.stat().st_mtime - float(base_mtime)) > 0.001:
            current = deck_model.load(file)
            if json.dumps(current, sort_keys=True) != json.dumps(deck_model.validate(deck), sort_keys=True):
                return {'conflict': True, 'deck': current, 'mtime': file.stat().st_mtime}
        deck_model.save(deck, file)
        self.changed('slides', str(file), by=by)
        return {'mtime': file.stat().st_mtime}

    def slides_media(self, path: str, rel: str) -> tuple[bytes, str]:
        file = self.deck_path(path)
        target = self._file(file.parent, rel)
        if not target.is_file():
            raise KeyError('no such file')
        import mimetypes
        return target.read_bytes(), mimetypes.guess_type(target.name)[0] or 'application/octet-stream'

    def slides_add_media(self, path: str, name: str, data: bytes) -> dict:
        file = self.deck_path(path)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / (Path(name or 'picture.png').name)
            source.write_bytes(data)
            if source.suffix.lower() == '.pdf':
                png = source.with_suffix('.png')
                if not render.pdf_to_png(source, png):
                    raise DocError('This PDF cannot be turned into a picture here (install poppler-utils or '
                                   'PyMuPDF on the computer where Mona runs)')
                source = png
            rel = deck_model.add_media(file.parent, source)
        return {'src': rel, 'kind': deck_model.media_kind(rel)}

    def slides_copy(self, path: str, name: str) -> dict:
        file = self.deck_path(path)
        new = deck_model.copy_project(file, file.parent.parent, name)
        settings.add_recent('slides', new)
        self.changed('slides', str(new))
        return self.slides_get(str(new))

    def slides_save_template(self, path: str, deck: dict, name: str, include_slides: bool = True) -> dict:
        file = self.deck_path(path)
        target = templates.save_slides_template(deck or deck_model.load(file), name, include_slides=include_slides,
                                                media_root=file.parent)
        return {'template': str(target)}

    def slides_template(self, name: str, path: str = '') -> dict:
        """A template's theme (Apply a template…), its pictures copied into the presentation's media."""
        data = templates.load_slides_template(name)
        theme = dict(data.get('theme', {}))
        if path and theme.get('background_image') and data.get('_base'):
            file = self.deck_path(path)
            source = Path(data['_base']) / theme['background_image']
            if source.is_file():
                theme['background_image'] = deck_model.add_media(file.parent, source)
        return {'theme': theme, 'size': data.get('size', '16:9'), 'name': data.get('name', name)}

    def slides_zip(self, path: str) -> bytes:
        file = self.deck_path(path)
        with tempfile.TemporaryDirectory() as tmp:
            return deck_model.export_zip(file, Path(tmp) / (file.parent.name + '.zip')).read_bytes()

    def slides_pptx(self, path: str, deck: dict | None, rasters: dict) -> bytes:
        from .pptx_io import export_pptx, PptxUnavailable
        file = self.deck_path(path)
        deck = deck_model.validate(deck) if deck else deck_model.load(file)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)

            def rasterize(item):
                data = (rasters or {}).get(item.get('id'))
                if not data:
                    return None
                name = re.sub(r'[^A-Za-z0-9_\-]', '_', str(item['id']))
                out = folder / (name + ('.jpg' if str(data).startswith('data:image/jpeg') else '.png'))
                out.write_bytes(base64.b64decode(str(data).split(',', 1)[-1]))
                return out
            try:
                out = export_pptx(deck, file.parent, folder / (file.parent.name + '.pptx'), rasterize)
            except PptxUnavailable as exc:
                raise DocError(str(exc)) from exc
            return out.read_bytes()

    def slides_pdf(self, path: str, pages: list, title: str = '') -> bytes:
        file = self.deck_path(path)
        deck = deck_model.load(file)
        images = [base64.b64decode(str(p).split(',', 1)[-1]) for p in pages or []]
        with tempfile.TemporaryDirectory() as tmp:
            width, height = deck['width'], deck['height']
            paper = settings.POSTER_PAPER.get(deck['size'])
            if paper:                                       # 0.21: a poster prints at the size of its paper
                width, height = paper[0] * 72 / 25.4, paper[1] * 72 / 25.4
            out = render.images_to_pdf(images, Path(tmp) / 'slides.pdf', width, height,
                                       title or deck.get('title', ''))
            return out.read_bytes()

    def slides_png_zip(self, path: str, pages: list) -> bytes:
        """Export slides as PNG images: the slides drawn by the page, in one archive."""
        import io
        import zipfile
        file = self.deck_path(path)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_STORED) as z:
            for n, page in enumerate(pages or [], 1):
                z.writestr(f'{file.parent.name}_slide_{n:02d}.png', base64.b64decode(str(page).split(',', 1)[-1]))
        return buffer.getvalue()

    # ================================================================ assets (0.22)
    def assets_overview(self) -> dict:
        """The Scientific Graphics kit, the user's asset library and the colour favourites."""
        return asset_library.overview(self.conf())

    def assets_file(self, asset_id: str) -> tuple[bytes, str]:
        return asset_library.read(asset_id, self.conf())

    def assets_place(self, path: str, asset_id: str) -> dict:
        """Copy an asset into a deck's media (the deck's own upload path): ``{'src', 'kind', 'w', 'h'}``."""
        file = self.deck_path(path)
        return asset_library.place(file.parent, asset_id, self.conf())

    def assets_add(self, name: str, data: bytes, kind: str = 'asset', group: str = '') -> dict:
        try:
            entry = asset_library.add(data, name or 'asset.svg', kind=kind or 'asset', group=group, conf=self.conf())
        except asset_library.AssetError as exc:
            raise DocError(str(exc)) from exc
        self.changed('assets')
        return entry

    def assets_update(self, asset_id: str, changes: dict) -> dict:
        entry = asset_library.update(asset_id, changes or {}, self.conf())
        self.changed('assets')
        return entry

    def assets_remove(self, asset_id: str) -> dict:
        out = asset_library.remove(asset_id, self.conf())
        self.changed('assets')
        return out

    def assets_duplicate(self, asset_id: str, name: str = '') -> dict:
        try:
            entry = asset_library.duplicate(asset_id, name, self.conf())
        except asset_library.AssetError as exc:
            raise DocError(str(exc)) from exc
        self.changed('assets')
        return entry

    def assets_export(self, ids: list | None = None) -> bytes:
        return asset_library.export_bundle([str(i) for i in ids or []] or None, self.conf())

    def assets_import(self, data: bytes, name: str = '') -> dict:
        """A bundle, a Scientific Graphics kit archive, a .zip of pictures, or one picture."""
        try:
            if Path(name or '').suffix.lower() in asset_library.IMAGE_SUFFIXES:
                out = {'added': [asset_library.add(data, name, conf=self.conf())], 'skipped': 0, 'favourites': 0}
            else:
                out = asset_library.import_bundle(data, name, self.conf())
        except asset_library.AssetError as exc:
            raise DocError(str(exc)) from exc
        self.changed('assets')
        return out

    def assets_favourites(self, colours: list) -> dict:
        asset_library.set_favourites(colours, self.conf())
        self.changed('assets')
        return {'colours': asset_library.colour_groups(self.conf())}

    def assets_studio(self, name: str = '', width: float = 512, height: float = 512, edit: str = '') -> dict:
        try:
            return asset_library.studio_new(name, width, height, edit, self.conf())
        except asset_library.AssetError as exc:
            raise DocError(str(exc)) from exc

    def assets_studio_save(self, path: str, picture: str, name: str = '', edit: str = '',
                           keep_original: bool = True, group: str = '') -> dict:
        """Keep the studio's drawing as an asset. ``picture``: the SVG text, or a ``data:image/png`` address."""
        file = self.deck_path(path)
        picture = str(picture or '')
        if picture.startswith('data:image/png'):
            data, suffix = base64.b64decode(picture.split(',', 1)[-1]), '.png'
        else:
            data, suffix = picture.encode('utf8'), '.svg'
        try:
            entry = asset_library.studio_save(file, data, suffix, name=name, edit=edit, keep_original=keep_original,
                                              group=group, conf=self.conf())
        except asset_library.AssetError as exc:
            raise DocError(str(exc)) from exc
        self.changed('assets')
        return entry

    def assets_layout(self, path: str, layout_id: str, mode: str = '') -> dict:
        """A ready-made block, full page or surface frame (``frame:<surface>``) as items for this deck's page."""
        file = self.deck_path(path)
        deck = deck_model.load(file)
        return asset_library.build_layout(file.parent, layout_id, (deck['width'], deck['height']), mode=mode,
                                          conf=self.conf())

    def assets_save_page(self, path: str, deck: dict | None, index: int, name: str) -> dict:
        file = self.deck_path(path)
        try:
            entry = asset_library.save_page(deck or deck_model.load(file), int(index), name, file.parent, self.conf())
        except asset_library.AssetError as exc:
            raise DocError(str(exc)) from exc
        self.changed('assets')
        return entry

    def assets_page(self, path: str, asset_id: str) -> dict:
        """A page template as a slide ready to add to this deck (pictures copied, items scaled to its size)."""
        file = self.deck_path(path)
        deck = deck_model.load(file)
        try:
            return asset_library.load_page(asset_id, file.parent, (deck['width'], deck['height']), self.conf())
        except asset_library.AssetError as exc:
            raise DocError(str(exc)) from exc

    # ================================================================ document fonts (0.22)
    def fonts_overview(self) -> dict:
        """The fonts documents can use: those of the computer where Mona runs and the ones added to Mona."""
        from . import fonts
        return {'fonts': fonts.listing(), 'added': fonts.added(), 'folder': str(fonts.user_dir())}

    def fonts_resolve(self, families: list) -> dict:
        from . import fonts
        return fonts.report([str(f) for f in families or []][:80])

    def fonts_face(self, family: str, style: str = 'regular') -> tuple[bytes, str]:
        from . import fonts
        return fonts.face_file(family, style or 'regular')

    def fonts_add(self, name: str, data: bytes) -> dict:
        from . import fonts
        try:
            out = fonts.add(data, name)
        except fonts.FontError as exc:
            raise DocError(str(exc)) from exc
        self.changed('fonts')
        return out

    def fonts_remove(self, file_name: str) -> dict:
        from . import fonts
        out = fonts.remove(file_name)
        self.changed('fonts')
        return out

    def formula(self, body: dict) -> dict:
        return render.formula(str(body.get('source') or ''), str(body.get('color') or '#000000'),
                              float(body.get('width_pt') or 400), str(body.get('align') or 'center'),
                              str(body.get('preamble') or self.conf().get('formula_preamble', '')))

    # ================================================================ posters (0.21): abstracts and their posters
    def _poster(self, project: str) -> Path:
        return poster.project_dir(project, self.conf())

    def poster_overview(self) -> dict:
        conf = self.conf()
        poster.ensure(conf)
        try:
            asset_library.ensure_templates(conf)            # 0.22: the Scientific Graphics poster templates, once
        except Exception:
            pass
        return {'root': str(settings.posters_root(conf)), 'projects': poster.list_projects(conf),
                'templates': {'abstract': poster.list_templates('abstract', conf),
                              'poster': poster.list_templates('poster', conf)},
                'sizes': list(settings.POSTER_SIZES), 'statuses': list(poster.STATUSES),
                'exports': [{'format': key, 'label': label, 'mime': mime} for key, (label, mime) in poster.EXPORTS.items()],
                'roles': [{'role': r, 'label': richdoc.ROLE_LABELS[r]} for r in richdoc.ROLES],
                'pages': {name: list(size) for name, size in richdoc.PAGE_SIZES.items()},
                'fonts': [{'name': name, 'css': richdoc.font_stack(name)} for name in richdoc.FONTS],
                'settings': self.public_settings(conf), 'pptx': _has_pptx(),
                'tex': bool(tex.which('pdflatex') or tex.which('lualatex') or tex.which('tectonic'))}

    def poster_project(self, project: str) -> dict:
        return poster.project_info(self._poster(project))

    def poster_create(self, title: str, event: str = '', deadline: str = '', abstract: str = '',
                      make_poster: bool = False, size: str = '', template: str = '') -> dict:
        """A new project; ``abstract`` = the abstract template to start from ('' for none, '(none)' for a blank
        one); ``make_poster`` = also create its poster (``size``, ``template``)."""
        conf = self.conf()
        folder = poster.create_project(title, event, deadline, conf)
        if abstract:
            poster.create_abstract(folder, abstract, conf, title=title)
        if make_poster:
            poster.make_poster(folder, size, template, conf=conf)
        self.changed('poster', str(folder))
        return poster.project_info(folder)

    def poster_update(self, project: str, changes: dict) -> dict:
        folder = self._poster(project)
        info = poster.update_project(folder, changes or {})
        self.changed('poster', str(folder))
        return info

    def poster_delete(self, project: str) -> dict:
        folder = self._poster(project)
        kept = poster.delete_project(folder)
        self.changed('poster', str(folder))
        return {'ok': True, 'kept': str(kept)}

    def poster_duplicate(self, project: str, title: str) -> dict:
        folder = poster.duplicate_project(self._poster(project), title)
        self.changed('poster', str(folder))
        return poster.project_info(folder)

    def poster_zip(self, project: str) -> bytes:
        return poster.project_zip(self._poster(project))

    def poster_abstract_get(self, project: str) -> dict:
        folder = self._poster(project)
        doc = poster.load_abstract(folder)
        return {'project': poster.project_info(folder), 'abstract': doc,
                'mtime': (folder / poster.ABSTRACT_FILE).stat().st_mtime, 'css': richdoc.doc_css('{scope}', doc)}

    def poster_abstract_new(self, project: str, template: str = '') -> dict:
        folder = self._poster(project)
        if (folder / poster.ABSTRACT_FILE).is_file():
            raise DocError('This project already has an abstract')
        poster.create_abstract(folder, template or '(none)', self.conf(),
                               title=poster.project_info(folder)['title'])
        self.changed('poster', str(folder))
        return self.poster_abstract_get(project)

    def poster_abstract_save(self, project: str, abstract: dict, base_mtime=None, by: str = 'you') -> dict:
        folder = self._poster(project)
        result = poster.save_abstract(folder, abstract or {}, base_mtime)
        if not result.get('conflict'):
            result['css'] = richdoc.doc_css('{scope}', poster.load_abstract(folder))
            self.changed('poster', str(folder), by=by, file='abstract')
        return result

    def poster_styles(self, abstract: dict) -> dict:
        """The stylesheet of an abstract as it is in the editor (after Page setup changed fonts or styles)."""
        return {'css': richdoc.doc_css('{scope}', poster.normalise_abstract(abstract or {}))}

    def poster_media(self, project: str, rel: str) -> tuple[bytes, str]:
        return poster.media(self._poster(project), rel)

    def poster_add_media(self, project: str, name: str, data: bytes) -> dict:
        return poster.add_media(self._poster(project), name, data)

    def poster_export(self, project: str, fmt: str) -> dict:
        data, name, mime, info = poster.export_abstract(self._poster(project), str(fmt or '').lower())
        return {'name': name, 'mime': mime, 'data': base64.b64encode(data).decode('ascii'), **info}

    def poster_import(self, data: bytes, name: str, use: str = 'project', project: str = '') -> dict:
        """One Import for every file: a document becomes an abstract, a deck or ``.pptx`` a poster — as a new
        project, into ``project``, or (``use`` = 'template') as a template."""
        conf = self.conf()
        poster.ensure(conf)
        suffix = Path(name or '').suffix.lower()
        stem = Path(name or 'Imported').stem.replace('_', ' ').strip() or 'Imported'
        is_poster = suffix in poster.POSTER_IMPORTS
        if suffix == '.json':
            try:
                raw = json.loads(data.decode('utf8', errors='replace'))
            except ValueError as exc:
                raise DocError('This .json file cannot be read') from exc
            is_poster = isinstance(raw, dict) and raw.get('format') == templates.SLIDES_FORMAT
            if is_poster:                                    # a poster (presentation) template: kept as it is
                target = poster._template_target('poster', raw.get('name') or stem, conf, False)
                target.write_bytes(data)
                try:
                    templates.validate_slides(target)
                except templates.TemplateError as exc:
                    target.unlink(missing_ok=True)
                    raise DocError(str(exc)) from exc
                return {'kind': 'poster', 'template': target.name}
            use = 'template' if isinstance(raw, dict) and raw.get('format') == poster.TEMPLATE_FORMAT else use
        if is_poster:
            with tempfile.TemporaryDirectory() as tmp:
                file = poster.import_poster(data, name, Path(tmp))
                deck = deck_model.load(file)
                if use == 'template':
                    target = poster.save_poster_template(deck, stem, 'Imported from ' + Path(name).name,
                                                         media_root=file.parent, conf=conf)
                    return {'kind': 'poster', 'template': target.name}
                folder = self._poster(project) if project else poster.create_project(stem, conf=conf)
                if poster.poster_file(folder).is_file():
                    raise DocError('This project already has a poster')
                deck['title'] = poster.project_info(folder)['title']
                deck['theme']['slide_numbers'] = False
                if file.parent.joinpath(deck_model.MEDIA).is_dir():
                    shutil.copytree(file.parent / deck_model.MEDIA, folder / deck_model.MEDIA, dirs_exist_ok=True)
                deck_model.save(deck, folder / poster.POSTER_FILE)
            self.changed('poster', str(folder))
            return {'kind': 'poster', 'project': poster.project_info(folder)}
        got = poster.read_document(data, name)
        if use == 'template':
            with tempfile.TemporaryDirectory() as tmp:
                media_root = Path(tmp)
                (media_root / deck_model.MEDIA).mkdir()
                for file_name, raw_file in (got.get('media') or {}).items():
                    (media_root / deck_model.MEDIA / Path(file_name).name).write_bytes(raw_file)
                doc = {'page': got.get('page'), 'page_limit': got.get('page_limit') or 1,
                       'styles': got.get('styles') or {}, 'html': got['html']}
                target = poster.save_abstract_template(doc, stem, 'Imported from ' + Path(name).name, media_root,
                                                       conf)
            return {'kind': 'abstract', 'template': target.name}
        if project and (self._poster(project) / poster.ABSTRACT_FILE).is_file():
            raise DocError('This project already has an abstract')
        title = got.get('title') or poster.abstract_title({'html': got['html']}) or stem
        folder = self._poster(project) if project else poster.create_project(title, conf=conf)
        poster.store_document(folder, got)
        self.changed('poster', str(folder))
        return {'kind': 'abstract', 'project': poster.project_info(folder)}

    def poster_save_template(self, project: str, kind: str, name: str, description: str = '') -> dict:
        folder = self._poster(project)
        conf = self.conf()
        if kind == 'poster':
            file = poster.poster_file(folder)
            if not file.is_file():
                raise KeyError('This project has no poster yet')
            target = poster.save_poster_template(deck_model.load(file), name, description, media_root=folder, conf=conf)
        else:
            target = poster.save_abstract_template(poster.load_abstract(folder), name, description, folder, conf)
        return {'kind': kind, 'template': target.name}

    def poster_delete_template(self, kind: str, name: str) -> dict:
        poster.delete_template('poster' if kind == 'poster' else 'abstract', name, self.conf())
        return {'ok': True}

    def poster_make(self, project: str, size: str = '', template: str = '', from_abstract: bool = True) -> dict:
        folder = self._poster(project)
        file = poster.make_poster(folder, size, template, from_abstract, self.conf())
        self.changed('poster', str(folder))
        return {'path': str(file), 'project': poster.project_info(folder)}

    def poster_sync(self, project: str) -> dict:
        folder = self._poster(project)
        result = poster.update_poster(folder)
        if result['changed'] or result['added']:
            self.changed('slides', result['path'], by='abstract')
            self.changed('poster', str(folder))
        return result

    # ================================================================ templates and migration
    def import_project(self, kind: str, name: str, data) -> dict:
        """A project sent by SPM Studio (its LaTeX editor's and presentation editor's projects, 0.18)."""
        if kind == 'latex':
            return self.latex_import(data, name)
        return self.slides_import(data, name + '.zip', 'zip')

    # ================================================================ chats
    def chat_for(self, kind: str, path: str) -> dict:
        if kind == 'poster':
            target = str(poster.project_dir(path, self.conf()))
        elif kind == 'cad':                                  # 0.25: a CAD project (its folder)
            from . import cad as cad_model
            folder = cad_model.root(settings.documents_home(self.conf())) / cad_model.safe_name(path)
            if not (folder / cad_model.MODEL).is_file():
                raise DocError('no such CAD project')
            target = str(folder)
        else:
            target = str(self.latex_project(path) if kind == 'latex' else self.deck_path(path).parent)
        store_ = self.engine.store
        from .. import project_links                       # 0.31.4: linked to a project: the chat is in it
        linked = project_links.owner(store_.projects(), target) or {}
        for chat in store_.chats(archived=False):
            doc = chat.get('doc_project') or {}
            if doc.get('path') == target and doc.get('kind') == kind:
                if linked and not chat.get('project'):     # made before it was linked: it joins the project now
                    store_.move_chat(chat['id'], linked['id'])
                    self.engine.chats_changed()
                return {'id': chat['id'], 'created': False}
        chat = store_.new_chat(project=linked.get('id', ''),
                               title={'latex': 'LaTeX: ', 'poster': 'Poster: ', 'cad': 'CAD: '}.get(kind, 'Slides: ') + Path(target).name)
        chat['doc_project'] = {'kind': kind, 'path': target}
        store_.save_chat(chat)
        self.engine.chats_changed()
        return {'id': chat['id'], 'created': True}

    def instructions(self, chat: dict) -> str:
        doc = chat.get('doc_project') or {}
        if not doc:
            return ''
        guide = Path(doc['path']).parent / 'README.md'
        if doc.get('kind') == 'cad':                        # 0.25: a part on the CAD page
            return (f"\n\n## This chat's document\nYou are working on the CAD project `{doc['path']}`, open on Mona's "
                    "CAD page. The part is described by `model.json` (variables and features); edit that file "
                    "directly and the page rebuilds the 3D part on every device. "
                    + (f"Read `{guide}` first: it explains the model, the features and how to check your result "
                       "(`build/status.json` and the pictures in `build/`). " if guide.is_file() else '')
                    + "Pictures the user attaches (hand sketches, photos, drawings) are what to build; they are also "
                      "kept in `sketches/`. Keep the reply short: what you built or changed, the variables to tweak, "
                      "and any dimension you had to guess.")
        if doc.get('kind') == 'poster':                     # 0.21: an abstract and its poster
            return (f"\n\n## This chat's document\nYou are working on the conference project `{doc['path']}`, open on "
                    "Mona's Poster page: `abstract.json` (the abstract, its text as HTML) and `poster.spmdeck` (the "
                    "poster, when there is one). Edit the files directly; the user sees every change at once. "
                    + (f"Read `{guide}` first. " if guide.is_file() else '')
                    + "Keep the user's wording, numbers and references, respect the page limit, and keep the reply "
                      'short: what you changed and why.')
        kind = 'LaTeX project' if doc.get('kind') == 'latex' else 'presentation'
        return (f"\n\n## This chat's document\nYou are working on the {kind} `{doc['path']}`, open on Mona's "
                f"{'LaTeX' if doc.get('kind') == 'latex' else 'Presentations'} page. Edit its files directly (or with "
                f"<mona-doc> requests); the user sees every change at once. "
                + (f"Read `{guide}` first. " if guide.is_file() else '')
                + 'Keep the reply short: what you changed and why.')

    # ================================================================ agent requests
    def execute(self, requests: list[dict], chat: dict | None = None) -> list[tuple[dict, str]]:
        results = []
        for r in requests:
            try:
                text = self._latex_action(r, chat) if r['app'] == 'latex' else self._slides_action(r, chat)
            except Exception as exc:                        # every failure goes back to the agent
                text = f'ERROR: {exc}'
            results.append((r, text))
        return results

    def _target(self, kind: str, chat: dict | None) -> str:
        doc = (chat or {}).get('doc_project') or {}
        if doc.get('kind') == kind and doc.get('path'):
            return doc['path']
        o = self.open.get(kind) or {}
        if o.get('path'):
            return o['path']
        recent = settings.recent(kind)
        if recent:
            return str(recent[0])
        raise DocError('No LaTeX project is open (create one with new_project)' if kind == 'latex' else
                       'No presentation is open (create one with new_presentation)')

    def _bind(self, chat, kind, path):
        if chat is not None and chat.get('id'):
            try:
                c = self.engine.store.get_chat(chat['id'])
                if c is not None:
                    c['doc_project'] = {'kind': kind, 'path': str(path)}
                    self.engine.store.save_chat(c)
            except Exception:
                pass

    def _latex_action(self, r: dict, chat) -> str:
        action = r['action']
        if action == 'new_project':
            info = self.latex_create(r.get('name') or 'Untitled', r.get('template', ''))
            self._bind(chat, 'latex', info['path'])
            return f"Created the LaTeX project {info['name']} ({info['path']}); main file {info['main']}"
        project = self.latex_project(self._target('latex', chat))
        open_ = self.open.get('latex') or {}
        current = open_.get('file') if open_.get('path') == str(project) else ''
        main = latex_project.main_file(project)
        current = current or (main.relative_to(project).as_posix() if main else '')
        if action == 'read':
            files = [f.relative_to(project).as_posix() for f in latex_project.project_files(project)]
            text = self._file(project, current).read_text(encoding='utf8', errors='replace') if current else ''
            numbered = '\n'.join(f'{i + 1:>4}| {line}' for i, line in enumerate(text.split('\n')))
            if len(numbered) > 45000:
                numbered = numbered[:45000] + '\n[…truncated; use read_file for the rest]'
            result = self.results.get(str(project))
            errors = '\n'.join(f"- {e['level']} {e['where']}: {e['message']}" for e in (result or {}).get(
                'entries', [])[:25]) or '- none'
            return (f'Project folder: {project}\nMain document: {main.relative_to(project).as_posix() if main else "?"}'
                    f'\nCompiler: {latex_project.project_meta(project).get("engine") or self.conf()["latex_engine"]}\n'
                    f'Files: {", ".join(files[:200])}\nOpen file: {current or "?"}'
                    + (f" (cursor line {open_.get('line')})" if open_.get('line') else '') +
                    f'\nLast compile: {"none" if result is None else ("ok" if result["ok"] else "failed")}\n'
                    f'Errors and warnings:\n{errors}\n\nContent of the open file (line numbers are not part of it):\n'
                    f'{numbered}')
        if action == 'read_file':
            target = self._file(project, r.get('path', ''))
            if not target.is_file():
                raise DocError(f"No file {r.get('path')} in the project")
            return target.read_text(encoding='utf8', errors='replace')[:60000]
        if action == 'insert':
            if not current:
                raise DocError('No open file')
            target = self._file(project, current)
            text = target.read_text(encoding='utf8', errors='replace')
            piece = r.get('text', '')
            piece = piece if piece.endswith('\n') else piece + '\n'
            at = r.get('at', 'cursor')
            lines = text.split('\n')
            if at == 'end':
                end = text.rfind('\\end{document}')
                offset = end if end >= 0 else len(text)
            else:
                if at.startswith('line:'):
                    n = int(float(at.split(':', 1)[1]))
                else:
                    n = int(open_.get('line') or 0) or len(lines)
                n = max(1, min(len(lines), n))
                offset = sum(len(x) + 1 for x in lines[:n - 1])
            new = text[:offset] + piece + text[offset:]
            self.latex_write(str(project), current, new, by='agent')
            return f'Inserted {len(piece)} characters in {Path(current).name} at line {new[:offset].count(chr(10)) + 1}'
        if action == 'replace':
            rel = r.get('path') or current
            target = self._file(project, rel)
            if not r.get('find'):
                raise DocError('"find" is empty')
            text = target.read_text(encoding='utf8', errors='replace')
            count = text.count(r['find'])
            if count == 0:
                raise DocError('The exact text was not found (read the file again and copy it verbatim)')
            new = text.replace(r['find'], r.get('replace', '')) if r.get('all') else \
                text.replace(r['find'], r.get('replace', ''), 1)
            self.latex_write(str(project), rel, new, by='agent')
            return f"Replaced {count if r.get('all') else 1} occurrence(s) in {Path(rel).name}"
        if action == 'write_file':
            rel = r.get('path', '')
            self._file(project, rel)
            self.latex_write(str(project), rel, r.get('text', ''), by='agent')
            return f"Wrote {rel} ({len(r.get('text', ''))} characters)"
        if action == 'open_file':
            rel = r.get('path', '')
            if not self._file(project, rel).is_file():
                raise DocError(f'No file {rel}')
            self.changed('latex', str(project), by='agent', open=rel)
            return f'Opened {rel}'
        if action == 'compile':
            state = self.latex_compile(str(project), wait=180)
            result = state.get('result') or {}
            if state.get('compiling'):
                return 'Compilation is still running (it takes long); read again later.'
            errors = '\n'.join(f"- {e['level']} {e['where']}: {e['message']}" for e in result.get('entries', [])[:25])
            return f"Compilation {'succeeded' if result.get('ok') else 'failed'}.\n{errors or '- none'}"
        raise DocError(f'Unknown action {action}')

    def _slides_action(self, r: dict, chat) -> str:
        action = r['action']
        if action == 'new_presentation':
            info = self.slides_create(r.get('name') or 'Presentation', r.get('template', ''))
            self._bind(chat, 'slides', info['folder'])
            return f"Created the presentation {info['deck']['title']} ({info['path']})"
        file = self.deck_path(self._target('slides', chat))
        deck = deck_model.load(file)
        open_ = self.open.get('slides') or {}
        current = int(open_.get('slide') or 1) - 1 if open_.get('path') in (str(file), str(file.parent)) else 0
        slides = deck['slides']
        current = max(0, min(len(slides) - 1, current))
        t = deck['theme']
        size = (deck['width'], deck['height'])

        def index_of(value):
            if value in (None, 'current'):
                return current
            if value == 'last':
                return len(slides) - 1
            if value == 'new':
                slides.insert(current + 1, deck_model.new_slide('blank', t, size))
                return current + 1
            i = int(value) - 1
            if not 0 <= i < len(slides):
                raise DocError(f'There is no slide {value} (the presentation has {len(slides)})')
            return i

        def save(message, go=None):
            self.slides_save(str(file), deck, by='agent')
            if go is not None:
                self.changed('slides', str(file), by='agent', go=go + 1)
            return message

        if action == 'read':
            return json.dumps({'title': deck['title'], 'file': str(file), 'size': deck['size'],
                               'width_pt': deck['width'], 'height_pt': deck['height'], 'current_slide': current + 1,
                               'theme': t, 'slides': deck_model.outline(deck)}, ensure_ascii=False, indent=1)[:60000]
        if action == 'add_slide':
            slide = deck_model.new_slide(r.get('layout', 'title_content'), t, size, title=r.get('title', ''))
            if r.get('body') is not None:
                for item in slide['items']:
                    if item.get('role') == 'body':
                        item['html'] = deck_model.text_html(r['body'], size=float(t.get('body_size', 20)),
                                                            color=t.get('text_color', '#1A1D22'),
                                                            font=t.get('body_font', 'Inter'))
                        break
            if r.get('notes'):
                slide['notes'] = r['notes']
            after = r.get('after')
            position = current + 1 if after is None else max(0, min(len(slides), int(after)))
            slides.insert(position, slide)
            return save(f"Added slide {position + 1} ({slide['layout']})", position)
        if action == 'go_to':
            i = index_of(r.get('slide'))
            self.changed('slides', str(file), by='agent', go=i + 1)
            return f'Showing slide {i + 1}'
        if action == 'set_theme':
            old = dict(t)
            for key in ('background_color', 'text_color', 'accent_color', 'title_font', 'body_font', 'title_size',
                        'body_size'):
                if key in r:
                    t[key] = r[key]
            retheme(deck, old, t)
            return save('Theme updated')
        if action == 'delete_slide':
            i = index_of(r.get('slide'))
            if len(slides) <= 1:
                slides[0]['items'] = []
            else:
                slides.pop(i)
            return save(f'Deleted slide {i + 1}')
        i = index_of(r.get('slide'))
        slide = slides[i]
        w, h = size
        if action == 'add_text':
            iw, ih = r.get('w', w - 96), r.get('h', 80.0)
            item = deck_model.make_item('text', r.get('x', 48.0), r.get('y', 140.0), iw, ih, html=deck_model.text_html(
                r.get('text', ''), size=float(r.get('size') or t.get('body_size', 20)),
                color=r.get('color') or t.get('text_color', '#1A1D22'), font=t.get('body_font', 'Inter'),
                bold=bool(r.get('bold'))))
            slide['items'].append(item)
            return save(f"Added text box {item['id']} on slide {i + 1}", i)
        if action == 'add_latex':
            item = deck_model.make_item('latex', r.get('x', 48.0), r.get('y', 160.0), r.get('w', w - 96),
                                        r.get('h', 80.0), source=r.get('source', ''), size=float(r.get('size', 28.0)),
                                        color=r.get('color') or t.get('text_color', '#1A1D22'))
            slide['items'].append(item)
            return save(f"Added LaTeX box {item['id']} on slide {i + 1} (rendering automatically)", i)
        if action == 'add_shape':
            kind = r.get('shape', 'rect')
            line = kind in ('line', 'arrow')
            iw = r.get('w') or (260.0 if line else 240.0)
            ih = r.get('h') or (24.0 if line else 140.0)
            accent = t.get('accent_color', '#0F7C6F')
            item = deck_model.make_item('shape', r.get('x') if r.get('x') is not None else (w - iw) / 2,
                                        r.get('y') if r.get('y') is not None else (h - ih) / 2, iw, ih, shape=kind,
                                        fill_color='' if line else (r.get('fill_color') or accent),
                                        line_color=accent if line else '', line_width=3.0 if line else 0.0)
            slide['items'].append(deck_model.normalise_item(item))
            return save(f"Added shape {item['id']} on slide {i + 1}", i)
        if action == 'set_notes':
            slide['notes'] = r.get('notes', '')
            return save(f'Notes of slide {i + 1} updated', i)
        target = next((it for it in slide['items'] if it['id'] == r.get('item')), None)
        if target is None:
            raise DocError(f"No item {r.get('item')!r} on slide {i + 1} (use read to see the ids)")
        if action == 'delete_item':
            slide['items'].remove(target)
            return save(f"Deleted item {target['id']}", i)
        if action == 'update_item':
            for key in ('x', 'y', 'w', 'h', 'rotation', 'opacity', 'line_width'):
                if key in r:
                    target[key] = float(r[key])
            if target['type'] == 'latex':
                for key in ('source', 'color'):
                    if key in r:
                        target[key] = r[key]
                if 'size' in r:
                    target['size'] = float(r['size'])
            for key in ('fill_color', 'line_color', 'shape'):
                if key in r:
                    target[key] = r[key]
            if 'text' in r and target['type'] in ('text', 'shape'):
                role = target.get('role')
                sz = r.get('size') or (t.get('title_size', 34) if role == 'title' else t.get('body_size', 20))
                target['html'] = deck_model.text_html(r['text'], size=float(sz), color=r.get('color') or
                                                      t.get('text_color'), font=t.get(
                                                          'title_font' if role == 'title' else 'body_font'),
                                                      bold=bool(r.get('bold', role == 'title')),
                                                      align=r.get('align', 'left'))
            return save(f"Updated item {target['id']}", i)
        raise DocError(f'Unknown action {action}')


def retheme(deck: dict, old: dict, new: dict):
    """Text written with the old theme colours and fonts follows the new theme (as in SPM Studio)."""
    import re
    pairs = []
    for key in ('text_color', 'muted_color', 'accent_color'):
        if old.get(key) and new.get(key) and str(old[key]).lower() != str(new[key]).lower():
            pairs.append((old[key], new[key]))
    for key in ('title_font', 'body_font'):
        if old.get(key) and new.get(key) and old[key] != new[key]:
            pairs.append((f"'{old[key]}'", f"'{new[key]}'"))
    if not pairs:
        return
    for slide in deck['slides']:
        for item in slide['items']:
            if item.get('html'):
                text = item['html']
                for a, b in pairs:
                    text = re.sub(re.escape(a), b, text, flags=re.I)
                item['html'] = text
            if item.get('type') == 'latex' and str(item.get('color', '')).lower() == str(old.get('text_color', '')).lower():
                item['color'] = new.get('text_color', item['color'])


def _has_pptx() -> bool:
    try:
        import pptx  # noqa: F401
        return True
    except ImportError:
        return False

