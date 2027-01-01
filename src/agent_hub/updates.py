"""Updates of the standalone Agent Hub (Qt-free): check the GitHub releases, show the changelog, download the
wheel and verify it against the release's SHA256SUMS.txt, install it (pipx or pip), restart.

Inside a host app, Agent Hub can be updated on its own too (host contract 1.3, ``Host.agent_hub_versions()``): a
newer release is downloaded, checked against SHA256SUMS.txt and the release pin (wheel hash and package tree hash)
and unpacked into a user folder (``versions.install_wheel``); the host loads it at its next start. The host's own
update check stays on the same page (``Host.update_action()``).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

REPO = 'maxlpld/Mona'
API = os.environ.get('AGENT_HUB_RELEASES_API', f'https://api.github.com/repos/{REPO}/releases/latest')
USER_AGENT = 'agent-hub-updater'


def current_version() -> str:
    from . import __version__
    return __version__


def parse_version(text: str) -> tuple:
    nums = re.findall(r'\d+', str(text or '').split('-')[0].split('+')[0])
    return tuple(int(n) for n in nums[:4]) or (0,)


def newer(latest: str, current: str | None = None) -> bool:
    return parse_version(latest) > parse_version(current or current_version())


def _get(url: str, timeout: float = 20.0) -> bytes:
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/vnd.github+json'})
    from . import privacy
    privacy.record_url('Updates', url, 'look for a new version', coalesce=False)
    with urllib.request.urlopen(req, timeout=timeout) as resp:          # noqa: S310 (https only, fixed host)
        return resp.read()


def check(api_url: str | None = None) -> dict:
    """The latest release: ``{'version', 'tag', 'newer', 'notes', 'url', 'wheel', 'sums', 'error'}``."""
    try:
        data = json.loads(_get(api_url or API).decode('utf8'))
    except Exception as exc:
        return {'version': '', 'newer': False, 'notes': '', 'error': f'Could not reach GitHub: {exc}'}
    tag = str(data.get('tag_name') or '')
    version = tag.lstrip('v')
    assets = {a.get('name', ''): a.get('browser_download_url', '') for a in data.get('assets') or []}
    wheel = next((u for n, u in assets.items() if n.endswith('.whl') and n.startswith('agent_hub')), '')
    return {'version': version, 'tag': tag, 'newer': bool(version) and newer(version),
            'notes': str(data.get('body') or '').strip(), 'url': str(data.get('html_url') or ''),
            'wheel': wheel, 'wheel_name': wheel.rsplit('/', 1)[-1] if wheel else '',
            'sums': assets.get('SHA256SUMS.txt', ''), 'pin': assets.get('agent_hub.pin.json', ''), 'error': ''}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def expected_hash(sums_text: str, name: str) -> str:
    for line in sums_text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[-1].lstrip('*') == name and re.fullmatch(r'[0-9a-f]{64}', parts[0]):
            return parts[0]
    return ''


def download(release: dict, folder: Path, progress=None) -> Path:
    """Download the wheel and verify it. Raises ``ValueError`` when the checksum does not match."""
    if not release.get('wheel') or not release.get('sums'):
        raise ValueError('This release has no wheel or no SHA256SUMS.txt.')
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    name = release['wheel_name']
    target = folder / name
    sums = _get(release['sums']).decode('utf8', 'replace')
    want = expected_hash(sums, name)
    if not want:
        raise ValueError(f'{name} is not listed in SHA256SUMS.txt.')
    if progress:
        progress(10)
    tmp = target.with_suffix('.part')
    if progress:                                   # 0.11: in pieces, so a progress bar can follow the download
        req = urllib.request.Request(release['wheel'], headers={'User-Agent': 'agent-hub-updater'})
        from . import privacy
        privacy.record_url('Updates', release['wheel'], 'download the new version', coalesce=False)
        with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, 'wb') as out:   # noqa: S310
            total = int(resp.headers.get('Content-Length') or 0)
            done = 0
            for block in iter(lambda: resp.read(1 << 16), b''):
                out.write(block)
                done += len(block)
                if total:
                    progress(10 + int(55 * done / total))
    else:
        tmp.write_bytes(_get(release['wheel'], timeout=120))
    got = sha256(tmp)
    if got != want:
        tmp.unlink(missing_ok=True)
        raise ValueError(f'Checksum mismatch for {name}: expected {want[:12]}…, got {got[:12]}…. Not installed.')
    os.replace(tmp, target)
    if progress:
        progress(70)
    return target


def install_for_host(release: dict, folder: Path, needs: tuple, root: Path | None = None, progress=None) -> dict:
    """Inside a host: download and verify the release (SHA256SUMS.txt, then the pin's wheel hash and package tree
    hash) and unpack it into the user versions folder. Raises ``ValueError`` on any mismatch (nothing kept)."""
    from . import versions
    wheel = download(release, folder, progress)
    sums = _get(release['sums']).decode('utf8', 'replace')
    pin = {}
    if release.get('pin'):
        try:
            pin = json.loads(_get(release['pin']).decode('utf8'))
        except (OSError, ValueError) as exc:
            raise ValueError(f'The release pin could not be read: {exc}. Not installed.') from exc
    info = versions.install_wheel(wheel, expected_hash(sums, wheel.name), pin, root=root, needs=needs)
    if progress:
        progress(100)
    return info


def install_command(wheel: Path) -> list[str]:
    """pipx when Agent Hub was installed with pipx, else pip in the running environment."""
    prefix = Path(sys.prefix).resolve()
    if 'pipx' in prefix.parts and shutil.which('pipx'):
        return [shutil.which('pipx'), 'install', '--force', str(wheel)]
    return [sys.executable, '-m', 'pip', 'install', '--upgrade', str(wheel)]


def install(wheel: Path) -> tuple[bool, str]:
    cmd = install_command(wheel)
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    tail = ((done.stdout or '') + (done.stderr or '')).strip()[-1500:]
    return done.returncode == 0, tail


def restart_command() -> list[str]:
    return [sys.executable, '-m', 'agent_hub'] + [a for a in sys.argv[1:] if a.startswith('--')]


def _alive(pid: int) -> bool:
    if os.name == 'nt':
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)        # SYNCHRONIZE
        if not handle:
            return False
        try:
            return ctypes.windll.kernel32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT: still running
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def restart_later() -> list[str]:
    """A detached helper that waits until this process has exited (and released the data folder's lock), then
    starts Agent Hub again. Returns the helper's command line."""
    return [sys.executable, '-m', 'agent_hub.updates', '--wait-pid', str(os.getpid()), '--'] + restart_command()


def _main(argv: list[str]) -> int:
    import time
    if len(argv) >= 3 and argv[0] == '--wait-pid' and '--' in argv:
        pid = int(argv[1])
        cmd = argv[argv.index('--') + 1:]
        end = time.time() + 120
        while _alive(pid) and time.time() < end:
            time.sleep(0.25)
        subprocess.Popen(cmd, start_new_session=True) if os.name != 'nt' else subprocess.Popen(cmd)
        return 0
    return 2


if __name__ == '__main__':
    raise SystemExit(_main(sys.argv[1:]))
