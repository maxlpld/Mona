"""0.33.1: spelling and grammar checked on this computer — LanguageTool, installed and run by Mona, no administrator.

LanguageTool is the open-source checker the LaTeX editor already speaks to (the ``/v2/check`` protocol); its desktop
download "does not contact any server on the internet". Mona installs it into its own data folder (``<data>/tools``):

* **Java** — the one of the computer when it is version 17 or newer, else Eclipse Temurin's JRE 21 from its GitHub
  releases, checked against the SHA-256 published next to it;
* **LanguageTool 6.6** (``LanguageTool-6.6.zip``, 252 MB) from languagetool.org, checked against the SHA-256
  fixed below;
* Mona starts the server on ``127.0.0.1:8092`` when the editor first asks for a check (a few seconds), about 0.8 GB of
  memory with three languages in use, and stops it after 15 quiet minutes. It is never reachable from another computer.

``python -m agent_hub.documents.grammar_local install`` does the same from a terminal.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

PORT = 8092                    # Mona's own (8081 is LanguageTool's usual one, and often taken)
LT_VERSION = '6.6'
LT_URL = f'https://languagetool.org/download/LanguageTool-{LT_VERSION}.zip'
LT_SIZE = 251998221
# LanguageTool publishes no checksum: this one was taken from its download by Mona's CI on 2027-01-01 (0.33.2), and any
# other file is refused
LT_SHA256 = '53600506b399bb5ffe1e4c8dec794fd378212f14aaf38ccef9b6f89314d11631'
TEMURIN = 'https://api.github.com/repos/adoptium/temurin21-binaries/releases?per_page=5'
IDLE_MINUTES = 15
MEMORY = '-Xmx600m'


def folder() -> Path:
    from .tex_install import tools_dir
    f = tools_dir() / 'languagetool'
    f.mkdir(parents=True, exist_ok=True)
    return f


def _java_version(java: str) -> int:
    try:
        out = subprocess.run([java, '-version'], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return 0
    m = re.search(r'version "(\d+)(?:\.(\d+))?', out.stderr + out.stdout)
    if not m:
        return 0
    major = int(m.group(1))
    return int(m.group(2) or 0) if major == 1 else major


def java() -> str:
    """A Java 17+ to run LanguageTool: Mona's own first, then the computer's. '' when there is none."""
    own = next(iter(sorted((folder() / 'jre').glob('*/bin/java'))), None)
    if own and _java_version(str(own)) >= 17:
        return str(own)
    system = shutil.which('java')
    if system and _java_version(system) >= 17:
        return system
    return ''


def server_jar() -> str:
    hit = next(iter(sorted(folder().glob('LanguageTool-*/languagetool-server.jar'))), None)
    return str(hit) if hit else ''


def installed() -> bool:
    return bool(server_jar() and java())


def _open(url: str, timeout: float = 60, accept: str = ''):
    from .. import privacy
    privacy.record_url('Spelling and grammar', url, 'download Java or LanguageTool')
    headers = {'User-Agent': 'Mona'}
    if accept:
        headers['Accept'] = accept
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout)


def _download(url: str, target: Path, progress=None, opener=_open) -> Path:
    part = target.with_suffix(target.suffix + '.part')
    with opener(url, 300) as r, open(part, 'wb') as f:
        total = int(r.headers.get('Content-Length') or 0)
        done = 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(done, total)
    part.replace(target)
    return target


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 22), b''):
            h.update(block)
    return h.hexdigest()


def temurin_asset(opener=_open) -> dict:
    arch = {'x86_64': 'x64', 'amd64': 'x64', 'aarch64': 'aarch64', 'arm64': 'aarch64'}.get(platform.machine().lower(), 'x64')
    wanted = re.compile(rf'OpenJDK21U-jre_{arch}_linux_hotspot_[\w.]+\.tar\.gz')
    with opener(TEMURIN, 30, 'application/vnd.github+json') as r:
        releases = json.load(r)
    for rel in releases:
        assets = {a['name']: a for a in rel.get('assets') or []}
        for name, a in assets.items():
            if wanted.fullmatch(name) and name + '.sha256.txt' in assets:
                return {'name': name, 'url': a['browser_download_url'], 'size': a.get('size') or 0,
                        'sha_url': assets[name + '.sha256.txt']['browser_download_url']}
    raise RuntimeError('no Java 21 for this computer in the latest Temurin releases')


def _inside(root: Path, name: str) -> Path:
    dest = (root / name).resolve()
    if root.resolve() != dest and root.resolve() not in dest.parents:
        raise RuntimeError('unsafe path in the archive')
    return dest


def install(log=print, progress=None, opener=_open) -> dict:
    """Java (when needed) and LanguageTool into Mona's data folder. Returns ``status()``."""
    base = folder()
    if not java():
        a = temurin_asset(opener)
        log(f'Downloading Java 21 (Temurin, {a["size"] / 1e6:.0f} MB)…')
        with opener(a['sha_url'], 30) as r:
            expected = r.read().decode('utf8', 'replace').split()[0].lower()
        archive = _download(a['url'], base / a['name'], progress, opener)
        if _sha256(archive) != expected:
            archive.unlink()
            raise RuntimeError('the Java download does not match its published checksum (removed)')
        jre = base / 'jre'
        jre.mkdir(exist_ok=True)
        with tarfile.open(archive) as t:
            for m in t.getmembers():
                _inside(jre, m.name)
                if (m.issym() or m.islnk()) and jre.resolve() not in (_inside(jre, m.name).parent / m.linkname).resolve().parents:
                    raise RuntimeError('unsafe link in the Java archive')
            t.extractall(jre, filter='data') if sys.version_info >= (3, 12) else t.extractall(jre)
        archive.unlink(missing_ok=True)
        if not java():
            raise RuntimeError('Java could not be started after the download')
    if not server_jar():
        log(f'Downloading LanguageTool {LT_VERSION} ({LT_SIZE / 1e6:.0f} MB)…')
        archive = _download(LT_URL, base / f'LanguageTool-{LT_VERSION}.zip', progress, opener)
        if _sha256(archive) != LT_SHA256:
            archive.unlink()
            raise RuntimeError('the LanguageTool download is not the expected file (removed)')
        with zipfile.ZipFile(archive) as z:
            for name in z.namelist():
                _inside(base, name)
            z.extractall(base)
        archive.unlink(missing_ok=True)
        if not server_jar():
            raise RuntimeError('languagetool-server.jar is missing from the download')
    log('Ready: spelling and grammar are checked on this computer.')
    return status()


# 0.33.2: one install at a time, in the background: from Settings, or the first time the LaTeX editor checks a text
JOB: dict = {'kind': 'grammar', 'running': False, 'lines': [], 'percent': 0, 'error': ''}
_job_lock = threading.Lock()


def start_install(on_change=None) -> dict:
    """Install in the background; returns the job. ``on_change(job)`` after each line and percent."""
    def tell():
        if on_change:
            on_change(dict(JOB))

    def log(line):
        JOB['lines'] = (JOB['lines'] + [str(line)])[-20:]
        tell()

    def progress(done, total):
        pct = int(100 * done / max(1, total))
        if pct != JOB['percent']:
            JOB['percent'] = pct
            tell()

    def work():
        try:
            install(log=log, progress=progress)
        except Exception as exc:
            JOB['error'] = str(exc)[:300] or type(exc).__name__
        finally:
            JOB['running'] = False
            tell()
    with _job_lock:
        if not JOB['running']:
            JOB.update(running=True, lines=[], percent=0, error='')
            threading.Thread(target=work, daemon=True, name='mona-grammar-install').start()
    return dict(JOB)


def auto_install() -> dict:
    """The install the editor starts when it first needs the checker; after a failure only Settings tries again."""
    return dict(JOB) if JOB['running'] or JOB['error'] else start_install()


class Server:
    """Mona's own LanguageTool server on 127.0.0.1, started on first use, stopped when quiet."""

    def __init__(self):
        self.proc: subprocess.Popen | None = None
        self.last_used = 0.0
        self.lock = threading.Lock()

    @property
    def url(self) -> str:
        return f'http://127.0.0.1:{PORT}'

    def healthy(self, timeout: float = 0.5) -> bool:
        try:
            with urllib.request.urlopen(self.url + '/v2/languages', timeout=timeout) as r:
                return r.status == 200
        except Exception:
            return False

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def ensure(self) -> str:
        """The address once it answers; '' while it is still starting (the caller asks again a little later)."""
        with self.lock:
            self.last_used = time.monotonic()
            if self.healthy():
                return self.url
            if not installed():
                return ''
            if not self.running():
                log = open(folder() / 'server.log', 'wb')
                self.proc = subprocess.Popen(
                    [java(), MEMORY, '-cp', server_jar(), 'org.languagetool.server.HTTPServer', '--port', str(PORT)],
                    cwd=str(Path(server_jar()).parent), stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                    start_new_session=True)
                log.close()
                threading.Thread(target=self._watch, daemon=True, name='mona-grammar-idle').start()
            return ''

    def _watch(self):
        while self.running():
            if time.monotonic() - self.last_used > IDLE_MINUTES * 60:
                self.stop()
                return
            time.sleep(20)

    def stop(self):
        p, self.proc = self.proc, None
        if p is not None and p.poll() is None:
            p.terminate()
            try:
                p.wait(8)
            except subprocess.TimeoutExpired:
                p.kill()


SERVER = Server()


def status() -> dict:
    return {'installed': installed(), 'java': java(), 'languagetool': server_jar(), 'running': SERVER.healthy(0.3),
            'version': LT_VERSION, 'size_mb': round(LT_SIZE / 1e6), 'job': dict(JOB)}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ['install']:
        install(progress=lambda d, t: print(f'\r  {100 * d // max(1, t):3d} %', end='', flush=True))
        print()
    else:
        print(json.dumps(status(), indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
