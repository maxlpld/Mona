"""Slicing with the slicer installed on this computer (OrcaSlicer or Bambu Studio), driven from its command line: a
separate program with its own licence, found where it is, or downloaded from its makers with one click.

A job is ``{printer: model name, nozzle: '0.4', quality, infill, supports, brim, walls, plate, copies, orient,
filaments: [{type, profile, color, slot}], parts: [{file, filament: 1…}], min_z, title}`` — the parts are .stl files in
one coordinate system, one per colour. The result is a ``.gcode.3mf`` the printers take, with its time and weight."""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

RELEASES = 'https://api.github.com/repos/OrcaSlicer/OrcaSlicer/releases/latest'
FLATPAKS = ('com.orcaslicer.OrcaSlicer', 'io.github.softfever.OrcaSlicer', 'io.github.orcaslicer.OrcaSlicer', 'com.bambulab.BambuStudio')
QUALITY = {'extra-fine': 0.08, 'fine': 0.12, 'optimal': 0.16, 'standard': 0.20, 'draft': 0.24, 'extra-draft': 0.28}
PLATES = {'textured': 'Textured PEI Plate', 'smooth': 'High Temp Plate', 'cool': 'Cool Plate', 'engineering': 'Engineering Plate'}
INFILL = {'grid': 'grid', 'gyroid': 'gyroid', 'honeycomb': 'honeycomb', 'cubic': 'cubic', 'lines': 'line'}
PACKAGES = {'libwebkit2gtk-4.1': 'libwebkit2gtk-4.1-0', 'libwebkit2gtk-4.0': 'libwebkit2gtk-4.0-37', 'libjavascriptcoregtk-4.1': 'libjavascriptcoregtk-4.1-0',
            'libGL.so': 'libgl1', 'libEGL': 'libegl1', 'libOpenGL': 'libopengl0', 'libGLU': 'libglu1-mesa', 'libgstreamer-1.0': 'libgstreamer1.0-0',
            'libgst': 'libgstreamer-plugins-base1.0-0', 'libgtk-3': 'libgtk-3-0', 'libgdk-3': 'libgtk-3-0', 'libsecret-1': 'libsecret-1-0',
            'libSM': 'libsm6', 'libICE': 'libice6', 'libX11': 'libx11-6', 'libxkbcommon': 'libxkbcommon0', 'libwayland': 'libwayland-client0 libwayland-egl1', 'libdbus-1': 'libdbus-1-3',
            'libmanette': 'libmanette-0.2-0', 'libfontconfig': 'libfontconfig1'}


class SliceError(RuntimeError):
    pass


# ================================================================ finding and installing it
def _profiles_near(exe: Path) -> Path | None:
    for base in (exe.parent, exe.parent.parent, exe.parent.parent.parent, exe.parent / 'usr', exe.parent.parent / 'share'):
        for sub in ('resources', 'share/OrcaSlicer', 'share/BambuStudio', 'OrcaSlicer', 'BambuStudio', 'share/OrcaSlicer/resources', 'share/BambuStudio/resources'):
            p = base / sub / 'profiles' / 'BBL'
            if (p / 'machine').is_dir():
                return p
    return None


def find(root: Path | None = None, chosen: str = '') -> dict | None:
    """``{command: [...], profiles: Path, name, path}`` of a usable slicer, or None. ``root``: where Mona installs hers."""
    tries = []
    if chosen:
        p = Path(chosen).expanduser()
        tries += [p / 'AppRun', p] if p.is_dir() else [p]
    if root:
        tries += [Path(root) / 'squashfs-root' / 'AppRun']
    for n in ('orca-slicer', 'OrcaSlicer', 'orcaslicer', 'bambu-studio', 'BambuStudio'):
        w = shutil.which(n)
        if w:
            tries.append(Path(w).resolve())
    tries += [Path('/opt/orca-slicer/bin/orca-slicer'), Path('/opt/OrcaSlicer/AppRun'), Path('/opt/bambustudio-bin/bin/bambu-studio')]
    for p in tries:
        if p.is_file() and os.access(p, os.X_OK) and p.suffix.lower() != '.appimage':
            prof = _profiles_near(p)
            if prof:
                return {'command': [str(p)], 'profiles': prof, 'name': 'Bambu Studio' if 'bambu' in str(p).lower() else 'OrcaSlicer', 'path': str(p)}
    if shutil.which('flatpak'):
        for app in FLATPAKS:
            for base in (Path('/var/lib/flatpak'), Path.home() / '.local/share/flatpak'):
                files = base / 'app' / app / 'current' / 'active' / 'files'
                if files.is_dir():
                    prof = next((p.parent for p in files.glob('**/profiles/BBL/machine')), None)
                    if prof:
                        return {'command': ['flatpak', 'run', '--filesystem=host', app], 'profiles': prof, 'name': 'Bambu Studio' if 'bambu' in app.lower() else 'OrcaSlicer', 'path': app}
    return None


def appimages() -> list[str]:
    out = []
    for folder in (Path.home() / 'Applications', Path.home() / 'Downloads', Path.home() / '.local/bin', Path.home() / 'AppImages', Path('/opt')):
        try:
            out += [str(p) for p in folder.iterdir() if re.search(r'(orca.?slicer|bambu.?studio).*\.appimage$', p.name, re.I)]
        except OSError:
            pass
    return out


def missing_libraries(command: str) -> list[str]:
    """System libraries the slicer needs and this computer lacks (only for a slicer unpacked from its AppImage)."""
    root = Path(command).parent
    exe = next((p for p in (root / 'bin' / 'orca-slicer', root / 'bin' / 'bambu-studio', root / 'usr' / 'bin' / 'orca-slicer') if p.is_file()), None)
    if exe is None or not shutil.which('ldd'):
        return []
    env = dict(os.environ, LD_LIBRARY_PATH=':'.join(str(p) for p in (exe.parent, root / 'lib', root / 'usr' / 'lib') if p.is_dir()))
    try:
        r = subprocess.run(['ldd', str(exe)], capture_output=True, text=True, timeout=30, env=env)
    except (OSError, subprocess.SubprocessError):
        return []
    text = r.stdout + r.stderr
    out = re.findall(r'^\s*(\S+) => not found', text, re.M)
    if 'GLIBC' in text:
        out.append('a newer Linux (glibc)')
    return sorted(set(out))


def packages_for(libs: list[str]) -> list[str]:
    out = []
    for lib in libs:
        name = next((p for k, p in PACKAGES.items() if lib.startswith(k)), '')
        out += [n for n in name.split() if n not in out]
    return out


class Install:
    """Downloads the slicer of its makers (one file, checked with its published checksum) and unpacks it."""

    def __init__(self, root: Path, source: str = ''):
        self.root, self.source = Path(root), source
        self.state, self.percent, self.error, self.version = 'running', 0, '', ''
        threading.Thread(target=self._run, daemon=True, name='slicer-install').start()

    def public(self) -> dict:
        return {'state': self.state, 'percent': self.percent, 'error': self.error, 'version': self.version}

    def _run(self):
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            target = self.root / 'slicer.AppImage'
            if self.source:
                shutil.copy2(self.source, target)
            else:
                self._download(target)
            target.chmod(0o755)
            self.percent = 92
            shutil.rmtree(self.root / 'squashfs-root', ignore_errors=True)
            r = subprocess.run([str(target), '--appimage-extract'], cwd=self.root, capture_output=True, text=True, timeout=600)
            target.unlink(missing_ok=True)
            if not (self.root / 'squashfs-root' / 'AppRun').exists():
                raise SliceError('it could not be unpacked: ' + (r.stderr or r.stdout)[-200:].strip())
            (self.root / 'version.txt').write_text(self.version, encoding='utf8')
            self.percent, self.state = 100, 'done'
        except Exception as exc:
            self.state, self.error = 'failed', str(exc)[:400]

    def _download(self, target: Path):
        import hashlib
        with urllib.request.urlopen(urllib.request.Request(RELEASES, headers={'User-Agent': 'Mona', 'Accept': 'application/vnd.github+json'}), timeout=30) as r:
            rel = json.loads(r.read())
        self.version = str(rel.get('tag_name') or '')
        asset = pick_asset(rel.get('assets') or [], platform.machine(), platform.libc_ver()[1])
        if asset is None:
            raise SliceError('there is no download for this kind of computer: install the slicer yourself, then choose it here')
        digest, done, total = hashlib.sha256(), 0, int(asset.get('size') or 0)
        with urllib.request.urlopen(urllib.request.Request(asset['browser_download_url'], headers={'User-Agent': 'Mona'}), timeout=60) as r, open(target, 'wb') as f:
            while True:
                part = r.read(1 << 18)
                if not part:
                    break
                f.write(part)
                digest.update(part)
                done += len(part)
                self.percent = int(90 * done / total) if total else 0
        want = str(asset.get('digest') or '')
        if want.startswith('sha256:') and want[7:] != digest.hexdigest():
            target.unlink(missing_ok=True)
            raise SliceError('the download is damaged: try again')


def pick_asset(assets: list[dict], machine: str, libc: str) -> dict | None:
    arm = machine.lower() in ('aarch64', 'arm64')
    items = [a for a in assets if re.search(r'linux.*\.appimage$', a.get('name', ''), re.I) and bool(re.search(r'aarch64|arm64', a['name'], re.I)) == arm]
    if not items:
        return None
    new = tuple(int(x) for x in re.findall(r'\d+', libc or '2.39')[:2]) >= (2, 39)
    items.sort(key=lambda a: ('2404' in a['name']) == new, reverse=True)
    return items[0]


# ================================================================ presets
class Presets:
    """The makers' presets for the printers, made complete (each preset only says how it differs from its parent)."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self._index: dict[str, dict[str, Path]] = {}
        self._raw: dict[tuple, dict] = {}

    def names(self, kind: str) -> dict[str, Path]:
        if kind not in self._index:
            out = {}
            for p in sorted((self.folder / kind).rglob('*.json')):
                try:
                    d = json.loads(p.read_text(encoding='utf8'))
                except (OSError, ValueError):
                    continue
                name = str(d.get('name') or p.stem)              # a name may hold a “/” its file cannot
                out[name] = p
                self._raw[(kind, name)] = d
            self._index[kind] = out
        return self._index[kind]

    def raw(self, kind: str, name: str) -> dict:
        if name not in self.names(kind):
            raise SliceError(f'the slicer has no preset “{name}”')
        return self._raw[(kind, name)]

    def full(self, kind: str, name: str, _deep: int = 0) -> dict:
        d = self.raw(kind, name)
        if _deep > 12:
            raise SliceError('the slicer’s presets go in a circle')
        out = self.full(kind, d['inherits'], _deep + 1) if d.get('inherits') else {}
        for inc in d.get('include') or []:
            out.update({k: v for k, v in self.raw(kind, inc).items() if k not in ('type', 'name', 'from', 'instantiation', 'setting_id')})
        out.update(d)
        for k in ('inherits', 'include', 'instantiation'):
            out.pop(k, None)
        out['name'], out['from'], out['inherits'] = name, 'system', ''
        return out

    def value(self, kind: str, name: str, key: str):
        for _ in range(12):
            d = self.raw(kind, name)
            if key in d:
                return d[key]
            if not d.get('inherits'):
                return None
            name = d['inherits']
        return None

    def usable(self, kind: str, machine: str) -> list[str]:
        out = []
        for n in self.names(kind):
            d = self.raw(kind, n)
            if str(d.get('instantiation')) == 'true' and machine in (self.value(kind, n, 'compatible_printers') or []):
                out.append(n)
        return out

    def machine(self, model: str, nozzle: str = '0.4') -> str:
        name = f'Bambu Lab {model} {nozzle or "0.4"} nozzle'
        if name not in self.names('machine'):
            raise SliceError(f'the slicer does not know the {model} with a {nozzle} mm nozzle: update the slicer')
        return name

    def process(self, machine: str, quality: str) -> str:
        want = QUALITY.get(quality)
        default = str(self.value('machine', machine, 'default_print_profile') or '')
        names = self.usable('process', machine)
        if not names:
            raise SliceError('the slicer has no print settings for this printer')
        if (quality in ('', 'standard') or want is None) and default in names:
            return default

        def rank(n):
            h = float(self.value('process', n, 'layer_height') or 0.2)
            plain = 1 if re.search(r'high quality|strength|balanced|gradient|support', n, re.I) else 0
            return abs(h - want), plain, len(n)
        return min(names, key=rank)

    def filament(self, machine: str, kind: str, profile: str = '') -> str:
        names = self.usable('filament', machine)
        if profile:
            # the printer names a filament GFA00; presets carry it as their filament_id, or inside their own number (GFSA00_02)
            def is_it(n):
                own = str(self.raw('filament', n).get('setting_id') or '')
                return self.value('filament', n, 'filament_id') == profile or (own.startswith('GFS') and 'GF' + own[3:6] == profile)
            same = [n for n in names if is_it(n)]
            if same:
                return min(same, key=len)

        def type_of(n):
            t = self.value('filament', n, 'filament_type')
            return str((t[0] if isinstance(t, list) and t else t) or '').upper()
        base = str(kind or 'PLA').upper()
        for t in dict.fromkeys((base, re.split(r'[-\s]', base)[0])):
            same = [n for n in names if type_of(n) == t]
            if same:
                return min(same, key=lambda n: (not n.lower().startswith('generic'), len(n)))
        raise SliceError(f'the slicer has no settings for {kind} on this printer')


# ================================================================ slicing
def _pct(v) -> str:
    return f'{max(0, min(100, int(float(v))))}%'


def write_job(job: dict, presets: Presets, folder: Path) -> dict:
    """The slicer's input files for a job: {machine, process, filaments: [...], assemble, names}"""
    machine = presets.machine(job['printer'], str(job.get('nozzle') or '0.4'))
    process = presets.process(machine, str(job.get('quality') or 'standard'))
    m, p = presets.full('machine', machine), presets.full('process', process)
    if job.get('infill') not in (None, ''):
        p['sparse_infill_density'] = _pct(job['infill'])
    if job.get('infill_pattern') in INFILL:
        p['sparse_infill_pattern'] = INFILL[job['infill_pattern']]
    if job.get('walls'):
        p['wall_loops'] = str(max(1, min(20, int(job['walls']))))
    if job.get('supports') is not None:
        p['enable_support'] = '1' if job['supports'] else '0'
        if job['supports']:
            p['support_type'] = 'tree(auto)' if job['supports'] in (True, 'tree') else 'normal(auto)'
            if job.get('support_plate_only'):
                p['support_on_build_plate_only'] = '1'
    if job.get('brim') is not None:
        p['brim_type'] = 'outer_only' if job['brim'] else 'no_brim'
    p['curr_bed_type'] = PLATES.get(str(job.get('plate') or 'textured'), PLATES['textured'])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'machine.json').write_text(json.dumps(m), encoding='utf8')
    (folder / 'process.json').write_text(json.dumps(p), encoding='utf8')
    names, files = [], []
    for i, f in enumerate(job['filaments']):
        name = presets.filament(machine, f.get('type') or 'PLA', f.get('profile') or '')
        d = presets.full('filament', name)
        c = (f.get('color') or '#808080').upper()
        d['filament_colour'] = [c]
        d['default_filament_colour'] = [c]
        path = folder / f'filament{i + 1}.json'
        path.write_text(json.dumps(d), encoding='utf8')
        names.append(name)
        files.append(path)
    n = max(1, min(50, int(job.get('copies') or 1)))
    lift = -float(job.get('min_z') or 0)
    objects = [{'path': str(Path(x['file']).resolve()), 'count': n, 'filaments': [int(x['filament'])], 'assemble_index': list(range(1, n + 1)),
                'pos_x': [0.0], 'pos_y': [0.0], 'pos_z': [lift]} for x in job['parts']]
    (folder / 'assemble.json').write_text(json.dumps({'plates': [{'plate_name': '', 'need_arrange': True, 'objects': objects}]}), encoding='utf8')
    return {'machine': machine, 'process': process, 'filaments': names, 'files': files}


def run(slicer: dict, job: dict, folder: Path, on_line=None, timeout: float = 1800, holder: dict | None = None) -> dict:
    """Slice ``job`` into ``folder``: the finished file and what it says about time, weight and filament."""
    folder = Path(folder)
    out = folder / 'out'
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    w = write_job(job, Presets(slicer['profiles']), folder / 'in')
    cmd = list(slicer['command']) + ['--outputdir', str(out), '--load-settings', f"{folder / 'in' / 'machine.json'};{folder / 'in' / 'process.json'}",
                                     '--load-filaments', ';'.join(str(f) for f in w['files']), '--load-assemble-list', str(folder / 'in' / 'assemble.json'),
                                     '--arrange', '1', '--orient', '1' if job.get('orient') else '0', '--ensure-on-bed', '--curr-bed-type',
                                     PLATES.get(str(job.get('plate') or 'textured'), PLATES['textured']), '--slice', '0', '--export-3mf', 'print.gcode.3mf']
    env = {k: v for k, v in os.environ.items() if k not in ('PYTHONPATH', 'PYTHONHOME', 'QT_QPA_PLATFORM')}
    env.setdefault('LC_ALL', 'C.UTF-8')
    t0 = time.time()
    try:
        proc = subprocess.Popen(cmd, cwd=out, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError as exc:
        raise SliceError(f'the slicer did not start: {exc}') from exc
    if holder is not None:
        holder['proc'] = proc
    timer = threading.Timer(timeout, proc.kill)
    timer.daemon = True
    timer.start()
    tail = []
    for raw in proc.stdout:
        line = raw.decode('utf8', 'replace').strip()
        if line:
            tail = (tail + [line])[-60:]
            if on_line:
                on_line(line)
    code = proc.wait()
    timer.cancel()
    if holder is not None and holder.get('stop'):
        raise SliceError('stopped')
    if time.time() - t0 >= timeout:
        raise SliceError('the slicer took too long and was stopped')
    result = out / 'print.gcode.3mf'
    if not result.is_file():
        result = next(iter(out.rglob('*.3mf')), result)
    if code != 0 or not result.is_file():
        why = ''
        try:
            why = str(json.loads((out / 'result.json').read_text(encoding='utf8')).get('error_string') or '')
        except (OSError, ValueError):
            pass
        text = '\n'.join(tail)
        lib = re.search(r'error while loading shared libraries: (\S+?):|version `(GLIBC_[\d.]+)', text)
        if lib:
            why = f'a system library is missing: {lib.group(1) or lib.group(2)}'
        raise SliceError(why if why and why.lower() != 'success.' else 'the slicer stopped: ' + (tail[-1][:300] if tail else f'code {code}'))
    info = describe(result)
    info.update(file=str(result), presets={k: w[k] for k in ('machine', 'process', 'filaments')}, seconds_slicing=round(time.time() - t0, 1))
    return info


def describe(file) -> dict:
    """What a sliced file says: {seconds, grams, filaments: [{id, type, color, grams, meters}], layers, plate, warnings}"""
    try:
        with zipfile.ZipFile(file) as z:
            names = set(z.namelist())
            plates = sorted(int(m.group(1)) for n in names for m in [re.fullmatch(r'Metadata/plate_(\d+)\.gcode', n)] if m)
            if not plates:
                raise SliceError('this file is not sliced (it has no G-code in it)')
            info = {'plate': plates[0], 'plates': plates, 'seconds': None, 'grams': None, 'filaments': [], 'layers': None, 'warnings': [], 'printer_code': ''}
            if 'Metadata/slice_info.config' in names:
                root = ET.fromstring(z.read('Metadata/slice_info.config'))
                for plate in root.iter('plate'):
                    meta = {m.get('key'): m.get('value') for m in plate.findall('metadata')}
                    if str(meta.get('index', plates[0])) != str(plates[0]):
                        continue
                    info['seconds'] = int(float(meta['prediction'])) if meta.get('prediction') else None
                    info['grams'] = round(float(meta['weight']), 1) if meta.get('weight') else None
                    info['printer_code'] = meta.get('printer_model_id') or ''
                    info['nozzle'] = (meta.get('nozzle_diameters') or '').split(',')[0]
                    info['supports'] = meta.get('support_used') == 'true'
                    for f in plate.findall('filament'):
                        info['filaments'].append({'id': int(f.get('id') or 1), 'type': f.get('type') or '', 'color': (f.get('color') or '')[:7].lower(), 'profile': f.get('tray_info_idx') or '',
                                                  'grams': round(float(f.get('used_g') or 0), 1), 'meters': round(float(f.get('used_m') or 0), 2)})
                    info['warnings'] = [w.get('msg') or '' for w in plate.findall('warning') if w.get('msg')]
            with z.open(f'Metadata/plate_{plates[0]}.gcode') as g:
                head = g.read(20000).decode('utf8', 'replace')
            m = re.search(r'total layer number:\s*(\d+)', head)
            info['layers'] = int(m.group(1)) if m else None
            if info['seconds'] is None:
                m = re.search(r'(?:model printing time|estimated printing time)[^:=]*[:=][^;\n]*?(?:total estimated time:)?\s*((?:\d+[dhms]\s*)+)', head)
                if m:
                    info['seconds'] = sum(int(n) * {'d': 86400, 'h': 3600, 'm': 60, 's': 1}[u] for n, u in re.findall(r'(\d+)([dhms])', m.group(1)))
            return info
    except (zipfile.BadZipFile, ET.ParseError, ValueError) as exc:
        if isinstance(exc, SliceError):
            raise
        raise SliceError('this file cannot be read') from exc


def thumbnail(file) -> bytes:
    try:
        with zipfile.ZipFile(file) as z:
            return z.read(f'Metadata/plate_{describe(file)["plate"]}.png')
    except (KeyError, OSError, zipfile.BadZipFile, SliceError):
        return b''


def add_picture(file, png: bytes):
    """The picture shown on the printer's screen, when the slicer could not draw one (a server has no screen)."""
    if not png:
        return
    with zipfile.ZipFile(file) as z:
        names, plate = set(z.namelist()), describe(file)['plate']
    want = [n for n in (f'Metadata/plate_{plate}.png', f'Metadata/plate_{plate}_small.png') if n not in names]
    if want:
        with zipfile.ZipFile(file, 'a', zipfile.ZIP_STORED) as z:
            for n in want:
                z.writestr(n, png)
