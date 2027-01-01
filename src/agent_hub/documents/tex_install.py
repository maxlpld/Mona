"""0.20 — LaTeX for Mona without an administrator, and packages by name.

**The engine.** When the computer where Mona runs has no LaTeX (a server, a Docker container), one click installs
Tectonic into Mona's own data folder (``<data>/tools``): one program of about 15 MB, no administrator rights,
nothing else on the computer changes. It is a complete LaTeX engine that fetches each package the first time a
document uses it, so there is nothing more to install afterwards. A LaTeX installation of the computer, when there
is one, is always used first.

**Packages by name.** ``search`` looks a name up in CTAN's catalogue (kept for a week); ``install_package``
installs it with what the computer has: its package manager (see ``tex_packages``), nothing to do with Tectonic
(it fetches packages itself), and otherwise the package's ready-made files from CTAN, unpacked into the personal
TeX tree (``TEXMFHOME``, ``~/texmf``), where every LaTeX looks.
"""
from __future__ import annotations

import io
import json
import os
import platform
import re
import stat
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

from . import settings, tex

PROJECT = 'https://github.com/tectonic-typesetting/tectonic/releases'
KNOWN_VERSION = '0.15.0'
CTAN = 'https://ctan.org'
CTAN_FILES = 'https://mirrors.ctan.org'
CATALOGUE_DAYS = 7


class InstallError(RuntimeError):
    pass


def tools_dir() -> Path:
    folder = settings.data_root() / 'tools'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def target(system: str | None = None, machine: str | None = None) -> tuple[str, str]:
    """(target triple, archive extension) of the build for this computer."""
    system = (system or sys.platform).lower()
    machine = (machine or platform.machine()).lower()
    arm = machine in ('arm64', 'aarch64')
    if system.startswith('win'):
        return 'x86_64-pc-windows-msvc', 'zip'
    if system == 'darwin':
        return ('aarch64-apple-darwin' if arm else 'x86_64-apple-darwin'), 'tar.gz'
    if system.startswith('linux'):
        if arm:
            return 'aarch64-unknown-linux-musl', 'tar.gz'
        if machine in ('x86_64', 'amd64'):
            return 'x86_64-unknown-linux-musl', 'tar.gz'
    raise InstallError(f'No ready-made LaTeX engine for this computer ({system}, {machine}). ' + tex.install_hint())


def _open(url: str, timeout: float = 120):
    from .. import privacy
    privacy.record_url('LaTeX', url, 'download the engine or a package you asked for')
    return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mona'}), timeout=timeout)


def latest_version(opener=_open) -> str:
    try:
        with opener(PROJECT + '/latest', 30) as r:
            m = re.search(r'tectonic(?:%40|@)(\d+\.\d+\.\d+)', r.geturl())
            if m:
                return m.group(1)
    except Exception:
        pass
    return KNOWN_VERSION


def asset_url(version: str, triple: str, ext: str) -> str:
    return f'{PROJECT}/download/tectonic%40{version}/tectonic-{version}-{triple}.{ext}'


def unpack(data: bytes, ext: str, dest: Path) -> Path:
    """The engine's program out of its archive into ``dest`` (only that one file is taken)."""
    name = 'tectonic.exe' if ext == 'zip' else 'tectonic'
    out = dest / name
    if ext == 'zip':
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            member = next((n for n in z.namelist() if Path(n).name == name), None)
            if member is None:
                raise InstallError('The download does not hold the program.')
            out.write_bytes(z.read(member))
    else:
        with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as t:
            member = next((m for m in t.getmembers() if m.isfile() and Path(m.name).name == name), None)
            if member is None:
                raise InstallError('The download does not hold the program.')
            out.write_bytes(t.extractfile(member).read())
    out.chmod(out.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return out


def install_engine(log=print, opener=_open, run=subprocess.run) -> str:
    """Install the self-contained engine into Mona's data folder; returns its path."""
    triple, ext = target()
    dest = tools_dir()
    errors = []
    for version in dict.fromkeys([latest_version(opener), KNOWN_VERSION]):
        url = asset_url(version, triple, ext)
        log(f'Downloading the LaTeX engine {version} …')
        try:
            with opener(url, 300) as r:
                data = r.read()
            exe = unpack(data, ext, dest)
        except InstallError:
            raise
        except Exception as exc:
            errors.append(f'{version}: {exc}')
            continue
        try:
            done = run([str(exe), '--version'], capture_output=True, text=True, timeout=60)
            ok, said = done.returncode == 0, (done.stdout or done.stderr or '').strip()
        except Exception as exc:
            ok, said = False, str(exc)
        if not ok:
            try:
                exe.unlink()
            except OSError:
                pass
            errors.append(f'{version}: it does not start on this computer ({said[:160]})')
            continue
        log(f'Installed: {said.splitlines()[0] if said else exe.name}. It fetches each LaTeX package the first time '
            'a document uses it.')
        return str(exe)
    raise InstallError('The LaTeX engine could not be installed: ' + '; '.join(errors)[:400] + '. '
                       + tex.install_hint())


# ---------------------------------------------------------------------------------------------- packages by name
def _catalogue_file() -> Path:
    return settings.cache_dir() / 'ctan-packages.json'


def catalogue(opener=_open) -> list[dict]:
    """CTAN's list of packages ``[{key, name, caption}]`` (one download a week, then from Mona's cache)."""
    path = _catalogue_file()
    try:
        if time.time() - path.stat().st_mtime < CATALOGUE_DAYS * 86400:
            return json.loads(path.read_text(encoding='utf8'))
    except (OSError, ValueError):
        pass
    try:
        with opener(CTAN + '/json/2.0/packages', 60) as r:
            rows = json.loads(r.read().decode('utf8'))
        rows = [{'key': str(x.get('key', '')), 'name': str(x.get('name', '')), 'caption': str(x.get('caption', ''))}
                for x in rows if isinstance(x, dict) and x.get('key')]
        path.write_text(json.dumps(rows), encoding='utf8')
        return rows
    except Exception:
        try:
            return json.loads(path.read_text(encoding='utf8'))       # an older copy is better than nothing
        except (OSError, ValueError):
            return []


def search(text: str, limit: int = 12, opener=_open) -> list[dict]:
    """Packages matching ``text``: an exact name first, then names that start with it, then names and
    descriptions that contain it. Each ``{key, name, caption, installed}``."""
    words = [w for w in re.split(r'\s+', str(text or '').strip().lower()) if w]
    if not words:
        return []
    first = words[0]
    scored = []
    for row in catalogue(opener):
        key, name, caption = row['key'].lower(), row['name'].lower(), row['caption'].lower()
        blob = f'{key} {name} {caption}'
        if not all(w in blob for w in words):
            continue
        rank = 0 if first in (key, name) else 1 if key.startswith(first) or name.startswith(first) else \
            2 if first in key or first in name else 3
        scored.append((rank, len(key), row))
    scored.sort(key=lambda t: t[:2])
    out = []
    for _rank, _len, row in scored[:limit]:
        out.append(dict(row, installed=is_installed(row['key'])))
    return out


def is_installed(package: str) -> bool | None:
    """True / False when the computer's LaTeX can tell; None when it cannot (Tectonic fetches on demand)."""
    if not tex.which('kpsewhich'):
        return None
    from . import tex_packages
    return tex_packages.is_installed(package + '.sty') or tex_packages.is_installed(package + '.cls')


def texmf_home() -> Path:
    exe = tex.which('kpsewhich')
    if exe:
        try:
            out = subprocess.run([exe, '-var-value', 'TEXMFHOME'], capture_output=True, text=True, timeout=20,
                                 env=dict(os.environ, PATH=tex.search_path())).stdout.strip()
            if out:
                return Path(out.split(os.pathsep)[0]).expanduser()
        except Exception:
            pass
    return Path.home() / 'texmf'


def install_from_ctan(package: str, log=print, opener=_open) -> bool:
    """The package's ready-made tree from CTAN (``<name>.tds.zip``) into the personal TeX tree."""
    info = {}
    try:
        with opener(f'{CTAN}/json/2.0/pkg/{package}', 60) as r:
            info = json.loads(r.read().decode('utf8'))
    except Exception:
        pass
    ctan_path = str(((info.get('ctan') or {}) if isinstance(info, dict) else {}).get('path') or '').strip('/')
    places = ([f'install/{ctan_path}.tds.zip'] if ctan_path else []) + \
        [f'install/macros/latex/contrib/{package}.tds.zip', f'install/macros/latex/required/{package}.tds.zip']
    home = texmf_home()
    for place in dict.fromkeys(places):
        try:
            with opener(f'{CTAN_FILES}/{place}', 180) as r:
                data = r.read()
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for member in z.namelist():
                    target_path = (home / member).resolve()
                    if not str(target_path).startswith(str(home.resolve())) or member.endswith('/'):
                        continue                              # never outside the personal tree
                    target_path.parent.mkdir(parents=True, exist_ok=True)
                    target_path.write_bytes(z.read(member))
        except Exception:
            continue
        exe = tex.which('mktexlsr') or tex.which('texhash')
        if exe:
            try:
                subprocess.run([exe, str(home)], capture_output=True, timeout=120,
                               env=dict(os.environ, PATH=tex.search_path()))
            except Exception:
                pass
        log(f'{package}: installed into {home}.')
        return True
    return False


def install_package(package: str, log=print) -> tuple[bool, str]:
    """Install one package by its name with what this computer has. (ok, message)."""
    from . import tex_packages
    if not tex_packages.package_name_valid(package):
        return False, 'Not a package name: ' + package
    if is_installed(package):
        return True, f'{package} is already installed.'
    engines = tex.available_engines()
    if tex_packages.manager() in ('miktex', 'tlmgr'):
        ok, message = tex_packages.install([package], False, log=log)
        if ok:
            return True, message or f'{package} installed.'
        log(message)
    if tex.which('kpsewhich') and install_from_ctan(package, log):
        return True, f'{package} installed into your personal TeX folder.'
    if 'tectonic' in engines:
        return True, (f'{package}: nothing to install — Mona\'s LaTeX engine fetches it the first time the document '
                      'is compiled.')
    if tex_packages.manager() == 'apt':
        ok, message = tex_packages.install([package], False, log=log)
        return ok, message
    return False, f'{package} could not be installed. ' + tex.install_hint()
