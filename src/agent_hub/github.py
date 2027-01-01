"""GitHub for the agent, through the official GitHub CLI (``gh``) — Qt-free.

Each user signs in with *their own* GitHub account (``gh auth login`` in a terminal, browser sign-in). The
token stays in gh's own secure storage; Agent Hub never reads it. GitHub itself decides what the account may
do: you can push and publish releases on your repositories; someone else signed in with their account can
only push to theirs, and for a repository they cannot write to the agent forks it and opens a pull request.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def gh_path() -> str:
    found = shutil.which('gh')
    if found:
        return found
    home = Path.home()
    for p in (home / '.local/bin/gh', Path('/usr/local/bin/gh'), Path('/opt/homebrew/bin/gh'),
              Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'GitHub CLI' / 'gh.exe'):
        if p.is_file():
            return str(p)
    return ''


def _run(args: list[str], timeout: float = 20) -> subprocess.CompletedProcess:
    exe = gh_path()
    if not exe:
        raise FileNotFoundError('GitHub CLI (gh) is not installed')
    kwargs = {}
    if os.name == 'nt':
        kwargs['creationflags'] = 0x08000000          # no console window
    env = {k: v for k, v in os.environ.items() if k not in ('GH_TOKEN', 'GITHUB_TOKEN')}
    return subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout, env=env,
                          stdin=subprocess.DEVNULL, **kwargs)


def status() -> dict:
    """``{'installed': bool, 'login': str, 'error': str}`` (never a token)."""
    if not gh_path():
        return {'installed': False, 'login': '', 'error': ''}
    try:
        r = _run(['api', 'user', '--jq', '.login'])
    except (OSError, subprocess.SubprocessError) as exc:
        return {'installed': True, 'login': '', 'error': str(exc)[:200]}
    if r.returncode == 0 and r.stdout.strip():
        return {'installed': True, 'login': r.stdout.strip().splitlines()[0][:60], 'error': ''}
    return {'installed': True, 'login': '', 'error': _short_error((r.stderr or r.stdout).strip())}


def _short_error(text: str) -> str:
    """gh's own message in one short line (its "run gh auth login" advice is on the page already)."""
    low = text.lower()
    if 'gh auth login' in low or 'not logged in' in low or 'authentication' in low or 'gh_token' in low:
        return ''                                         # simply: not signed in
    return ' '.join(text.split())[:100]


def can_push(repo: str) -> bool | None:
    """True / False from GitHub for ``owner/name``; None when it cannot be checked."""
    if not repo or repo.count('/') != 1:
        return None
    try:
        r = _run(['api', f'repos/{repo}', '--jq', '.permissions.push'])
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return r.stdout.strip() == 'true'


def install_hint() -> str:
    if os.name == 'nt':
        return 'winget install --id GitHub.cli'
    if shutil.which('brew'):
        return 'brew install gh'
    if shutil.which('apt'):
        return 'sudo apt install gh'
    return 'See https://cli.github.com for the installer'


def sign_in_script(folder: Path, sign_out: bool = False) -> Path:
    """A small visible script for a terminal: browser sign-in (or sign-out) with gh."""
    from .agents import platform_util as pu
    exe = gh_path() or 'gh'
    if sign_out:
        argv = [exe, 'auth', 'logout', '--hostname', 'github.com']
        banner = 'Agent Hub — sign out of GitHub\n\nConfirm below. Close this window when it is done.\n'
    else:
        argv = [exe, 'auth', 'login', '--hostname', 'github.com', '--git-protocol', 'https', '--web']
        banner = ('Agent Hub — sign in to GitHub for the assistant\n\n'
                  'Copy the one-time code shown below, press Enter: your browser opens.\n'
                  'Sign in with YOUR GitHub account and paste the code.\n'
                  'git then uses this sign-in too (gh auth setup-git).\n'
                  'Close this window when it says "Logged in".\n')
    script = pu.write_terminal_script(folder, 'github-sign-out' if sign_out else 'github-sign-in', {}, argv, banner)
    if not sign_out:
        try:
            newline = '\r\n' if os.name == 'nt' else '\n'
            lines = script.read_text(encoding='utf8').split(newline)
            at = next(i for i, ln in enumerate(lines) if 'auth' in ln and 'login' in ln)
            import shlex
            setup = (f'"{exe}" auth setup-git' if os.name == 'nt'
                     else f'{shlex.quote(exe)} auth setup-git')
            lines.insert(at + 1, setup)
            script.write_text(newline.join(lines), encoding='utf8')
        except (OSError, StopIteration):
            pass
    return script


def agent_context(login: str) -> str:
    if not gh_path():
        return ('## GitHub\nThe GitHub CLI (gh) is not installed. If the user asks for GitHub work, tell them to '
                'install it and sign in from Settings › GitHub (one button each).')
    if not login:
        return ('## GitHub\nGitHub CLI installed but not signed in. For GitHub work ask the user to sign in '
                '(Settings › GitHub › Sign in).')
    return f"""## GitHub (signed in as `{login}` through the GitHub CLI)
- Use `git` and `gh` for GitHub work. Pushes, releases and pull requests are shown to the user for approval
  unless full access is on.
- Before pushing to `owner/repo`, check `gh api repos/owner/repo --jq .permissions.push`.
  * `true` (the user's own repositories, or ones they were invited to): you may push a branch, open a pull
    request (`gh pr create`) and publish a release (`gh release create vX.Y.Z --notes ...`).
  * `false`: do NOT try to push there. Fork it (`gh repo fork owner/repo --clone=false`), push the branch to
    `{login}/repo` and open a pull request to the original (`gh pr create --repo owner/repo --head {login}:branch`).
- Never change repository visibility, ownership, collaborators, branch protection or secrets, never force-push
  to a default branch, and never commit API keys, tokens or private files.
- Private repositories stay private: say clearly which repository (public or private) you push to."""


# ---------------------------------------------------------------------------------------------- 0.27: set-up from Mona
# Settings › GitHub (and ``agent-hub github …`` on a server): install the GitHub CLI for this user without
# administrator rights, sign in with GitHub's device code (no password, no token typed into Mona), let git use that
# sign-in, and give commits a name and an address. Works the same in Docker: everything lands in the user's home
# (the container's volume), so an update of the image keeps it.
DEVICE_URL = 'https://github.com/login/device'
_CODE = __import__('re').compile(r'\b([A-Z0-9]{4}-[A-Z0-9]{4})\b')


def local_bin() -> Path:
    return Path.home() / '.local' / 'bin'


def path_env(env: dict | None = None) -> dict:
    """The environment with ~/.local/bin on PATH (where Mona installs gh), so agents find gh too."""
    env = dict(os.environ if env is None else env)
    extra = str(local_bin())
    if extra not in env.get('PATH', '').split(os.pathsep):
        env['PATH'] = extra + os.pathsep + env.get('PATH', '')
    return env


def _git(*args: str, timeout: float = 10) -> str:
    try:
        r = subprocess.run(['git', *args], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return r.stdout.strip() if r.returncode == 0 else ''
    except (OSError, subprocess.SubprocessError):
        return ''


def identity() -> dict:
    return {'name': _git('config', '--global', 'user.name'), 'email': _git('config', '--global', 'user.email'),
            'git': bool(shutil.which('git'))}


def set_identity(name: str = '', email: str = '') -> dict:
    import re
    name, email = str(name or '').strip(), str(email or '').strip()
    if name:
        if len(name) > 100 or '\n' in name:
            raise ValueError('That name is too long.')
        _git('config', '--global', 'user.name', name)
    if email:
        if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email) or len(email) > 200:
            raise ValueError('That is not an e-mail address.')
        _git('config', '--global', 'user.email', email)
    return identity()


def git_uses_gh() -> bool:
    helpers = _git('config', '--global', '--get-all', 'credential.https://github.com.helper')
    return 'gh' in helpers and 'auth git-credential' in helpers


def full_status() -> dict:
    """Everything Settings › GitHub shows (never a token)."""
    out = status()
    out.update(path=gh_path(), version='', identity=identity(), git_uses_gh=git_uses_gh(),
               can_install=sys.platform.startswith('linux'), device_url=DEVICE_URL)
    if out['installed']:
        try:
            r = _run(['--version'], timeout=10)
            out['version'] = (r.stdout.splitlines() or [''])[0].replace('gh version ', '').split(' ')[0]
        except (OSError, subprocess.SubprocessError):
            pass
    return out


def install(dest: Path | None = None, opener=None) -> dict:
    """Download the newest GitHub CLI release for this Linux computer, check it against the release's checksums and
    put ``gh`` in ~/.local/bin (no administrator rights; in Docker it stays on the volume)."""
    import hashlib
    import io
    import json
    import platform
    import tarfile
    import urllib.request
    if not sys.platform.startswith('linux'):
        raise RuntimeError('Install the GitHub CLI yourself on this system: ' + install_hint())
    arch = {'x86_64': 'amd64', 'amd64': 'amd64', 'aarch64': 'arm64', 'arm64': 'arm64', 'armv7l': 'armv6'}.get(
        platform.machine().lower())
    if not arch:
        raise RuntimeError(f'No GitHub CLI build for this processor ({platform.machine()}).')
    get = opener or (lambda url: urllib.request.urlopen(urllib.request.Request(
        url, headers={'User-Agent': 'Mona', 'Accept': 'application/octet-stream, application/json'}), timeout=60).read())
    from . import privacy
    privacy.record_url('GitHub', 'https://api.github.com/', 'download the GitHub program you asked for')
    release = json.loads(get('https://api.github.com/repos/cli/cli/releases/latest'))
    version = str(release.get('tag_name', '')).lstrip('v')
    assets = {a.get('name'): a.get('browser_download_url') for a in release.get('assets') or []}
    name = f'gh_{version}_linux_{arch}.tar.gz'
    if name not in assets or f'gh_{version}_checksums.txt' not in assets:
        raise RuntimeError(f'The GitHub CLI {version} has no build named {name}.')
    sums = get(assets[f'gh_{version}_checksums.txt']).decode('utf8', 'replace')
    expected = next((line.split()[0] for line in sums.splitlines() if line.strip().endswith(' ' + name)), '')
    data = get(assets[name])
    if not expected or hashlib.sha256(data).hexdigest() != expected:
        raise RuntimeError('The download does not match its checksum: nothing was installed.')
    dest = Path(dest or local_bin())
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as tar:
        member = next((m for m in tar.getmembers() if m.isfile() and m.name.endswith('/bin/gh')), None)
        if member is None:
            raise RuntimeError('The archive has no gh program.')
        blob = tar.extractfile(member).read()
    target = dest / 'gh'
    tmp = dest / '.gh.part'
    tmp.write_bytes(blob)
    tmp.chmod(0o755)
    tmp.replace(target)
    return {'installed': True, 'path': str(target), 'version': version}


class DeviceLogin:
    """``gh auth login --web`` without a browser on this computer: GitHub shows a one-time code; you type it at
    github.com/login/device on any device. When it is done, git uses the sign-in (setup-git) and commits get a name."""

    def __init__(self, on_done=None):
        self.on_done = on_done
        self.code = ''
        self.state = 'idle'            # idle · waiting · done · failed
        self.error = ''
        self.proc = None

    def start(self, wait: float = 20.0) -> dict:
        import threading
        import time
        exe = gh_path()
        if not exe:
            raise RuntimeError('Install the GitHub CLI first.')
        if self.proc is not None and self.proc.poll() is None:
            return self.snapshot()
        env = path_env({k: v for k, v in os.environ.items() if k not in ('GH_TOKEN', 'GITHUB_TOKEN')})
        env.update(GH_BROWSER='true', BROWSER='true', GH_PROMPT_DISABLED='', NO_COLOR='1')
        self.code, self.error, self.state = '', '', 'waiting'
        self.proc = subprocess.Popen([exe, 'auth', 'login', '--hostname', 'github.com', '--git-protocol', 'https',
                                      '--web', '--scopes', 'workflow'],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, env=env, bufsize=1)
        lines = []

        def read():
            for line in self.proc.stdout:
                lines.append(line)
                m = _CODE.search(line)
                if m and not self.code:
                    self.code = m.group(1)
                    try:                          # "Press Enter to open github.com in your browser"
                        self.proc.stdin.write('\n')
                        self.proc.stdin.flush()
                    except OSError:
                        pass
            rc = self.proc.wait()
            if rc == 0:
                try:
                    _run(['auth', 'setup-git', '--hostname', 'github.com'], timeout=30)
                    default_identity()
                except (OSError, subprocess.SubprocessError):
                    pass
                self.state = 'done'
            else:
                self.state = 'failed'
                self.error = ' '.join(''.join(lines[-4:]).split())[:300] or 'The sign-in did not finish.'
            if self.on_done:
                self.on_done(self.snapshot())
        threading.Thread(target=read, daemon=True).start()
        end = time.time() + wait
        while time.time() < end and not self.code and self.proc.poll() is None:
            time.sleep(0.1)
        if not self.code and self.state == 'waiting' and self.proc.poll() is not None:
            time.sleep(0.2)
        return self.snapshot()

    def cancel(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
        self.state = 'idle'

    def snapshot(self) -> dict:
        return {'state': self.state, 'code': self.code, 'url': DEVICE_URL, 'error': self.error}


def default_identity() -> dict:
    """A commit name and GitHub's private no-reply address, when git has none yet."""
    now = identity()
    if now['name'] and now['email']:
        return now
    try:
        r = _run(['api', 'user', '--jq', '[.login, .id, (.name // "")] | @tsv'], timeout=20)
        login, uid, name = (r.stdout.strip().split('\t') + ['', '', ''])[:3] if r.returncode == 0 else ('', '', '')
    except (OSError, subprocess.SubprocessError):
        login = uid = name = ''
    if login:
        set_identity(name=now['name'] or name or login, email=now['email'] or f'{uid}+{login}@users.noreply.github.com')
    return identity()


def sign_out() -> dict:
    if gh_path():
        try:
            _run(['auth', 'logout', '--hostname', 'github.com'], timeout=20)
        except (OSError, subprocess.SubprocessError):
            pass
    return full_status()
