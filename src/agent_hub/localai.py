"""Local AI (0.33): a model that runs on this computer, offline, through llama.cpp's ``llama-server``. Qt-free.

* ``hardware()`` — what this computer has: RAM, CPU (cores, AVX2/AVX-512), GPU and the memory it can use (an AMD or
  Intel graphics chip shares the RAM: its Vulkan memory is read from ``/sys``), Vulkan present or not. Measured,
  never guessed: what cannot be read is ``None``.
* ``CATALOG`` / ``recommend()`` — the Qwen3.5 small models (Apache 2.0, tool calling, 262K context) in the
  quantization that fits; speeds are *estimates* from memory bandwidth until ``benchmark()`` measured them here.
* ``install()`` — downloads llama.cpp's official ``llama-server`` build (Vulkan when the GPU can use it, else CPU)
  from GitHub and the model from Hugging Face, each checked against its published SHA-256. One command:
  ``python -m agent_hub.localai install`` (or the button in Settings › Privacy & offline AI).
* ``LocalServer`` — Mona starts ``llama-server`` on 127.0.0.1 when a local chat needs it and stops it after a quiet
  while, so the model takes no memory when you do not use it.
* ``benchmark()`` — measured on this computer: time to the first word, words per second (reported by
  llama-server), memory of the server, and a few small tasks (a tool call, a code fix, LaTeX, a calculation).

A model is the file of weights (``.gguf``); the inference engine (llama.cpp) is the program that runs it.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

GB = 1024 ** 3
PORT = 8091                      # Mona's own llama-server (8080 is often taken by something else)
HF = 'https://huggingface.co'
RELEASES = 'https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=8'

# Qwen3.5 small models (Alibaba, 2 March 2026, Apache 2.0): native tool calling, thinking that can be turned off.
# Sizes are those of unsloth's GGUF files (Hugging Face). ``ram_gb``: the model plus a 16K context with an 8-bit KV
# cache, approximately.
CATALOG = [
    {'id': 'qwen3.5-0.8b', 'label': 'Qwen3.5 0.8B', 'params_b': 0.8, 'repo': 'unsloth/Qwen3.5-0.8B-GGUF',
     'file': 'Qwen3.5-0.8B-Q8_0.gguf', 'quant': 'Q8_0', 'gb': 0.87, 'ram_gb': 1.5,
     'note': 'tiny: quick replies and the privacy filter; weak at tools and code'},
    {'id': 'qwen3.5-2b', 'label': 'Qwen3.5 2B', 'params_b': 2.0, 'repo': 'unsloth/Qwen3.5-2B-GGUF',
     'file': 'Qwen3.5-2B-Q4_K_M.gguf', 'quant': 'Q4_K_M', 'gb': 1.28, 'ram_gb': 2.3,
     'note': 'small and quick; simple tool calls, short texts'},
    {'id': 'qwen3.5-4b', 'label': 'Qwen3.5 4B', 'params_b': 4.0, 'repo': 'unsloth/Qwen3.5-4B-GGUF',
     'file': 'Qwen3.5-4B-Q4_K_M.gguf', 'quant': 'Q4_K_M', 'gb': 2.74, 'ram_gb': 4.0,
     'note': 'the best balance on a CPU: good tool calls, small code fixes, LaTeX'},
    {'id': 'qwen3.5-9b', 'label': 'Qwen3.5 9B', 'params_b': 9.0, 'repo': 'unsloth/Qwen3.5-9B-GGUF',
     'file': 'Qwen3.5-9B-Q4_K_M.gguf', 'quant': 'Q4_K_M', 'gb': 5.68, 'ram_gb': 7.2,
     'note': 'the strongest that fits 16 GB; wants a GPU (or patience on a CPU)'},
]


def model(model_id: str) -> dict | None:
    return next((m for m in CATALOG if m['id'] == model_id), None)


# ---------------------------------------------------------------- folders and settings
def folder() -> Path:
    from .paths import data_dir
    f = data_dir() / 'localai'
    f.mkdir(parents=True, exist_ok=True)
    return f


def state_file() -> Path:
    return folder() / 'local.json'


def load_state() -> dict:
    try:
        data = json.loads(state_file().read_text(encoding='utf8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(data: dict) -> dict:
    from .agents.security import atomic_json
    atomic_json(state_file(), data)
    return data


def installed() -> dict | None:
    """``{'model': id, 'path', 'server', 'build'}`` when a model and a server are ready on this computer."""
    s = load_state()
    if s.get('model') and s.get('path') and Path(s['path']).is_file() and s.get('server') and Path(s['server']).is_file():
        return s
    return None


# ---------------------------------------------------------------- hardware (measured)
def _read(path, default=''):
    try:
        return Path(path).read_text(encoding='utf8', errors='replace').strip()
    except OSError:
        return default


def _meminfo() -> dict:
    out = {}
    for line in _read('/proc/meminfo').splitlines():
        k, _, v = line.partition(':')
        parts = v.split()
        if parts and parts[0].isdigit():
            out[k] = int(parts[0]) * 1024
    return out


def _cpu() -> dict:
    info = _read('/proc/cpuinfo')
    name = next((l.split(':', 1)[1].strip() for l in info.splitlines() if l.startswith('model name')), '') \
        or platform.processor() or platform.machine()
    flags = set(next((l.split(':', 1)[1].split() for l in info.splitlines() if l.startswith('flags')), []))
    cores = set()
    phys = core = None
    for line in info.splitlines():
        if line.startswith('physical id'):
            phys = line.split(':', 1)[1].strip()
        elif line.startswith('core id'):
            core = line.split(':', 1)[1].strip()
            cores.add((phys, core))
    return {'name': name, 'threads': os.cpu_count() or 1, 'cores': len(cores) or os.cpu_count() or 1,
            'avx2': 'avx2' in flags, 'avx512': any(f.startswith('avx512') for f in flags)}


_VENDORS = {'0x1002': 'AMD', '0x8086': 'Intel', '0x10de': 'NVIDIA'}


def _drm_gpus(root: str = '/sys/class/drm') -> list[dict]:
    found = []
    for card in sorted(Path(root).glob('card[0-9]*')):
        if '-' in card.name:
            continue
        dev = card / 'device'
        vendor = _VENDORS.get(_read(dev / 'vendor').lower(), '')
        if not vendor:
            continue
        vram = _read(dev / 'mem_info_vram_total')
        gtt = _read(dev / 'mem_info_gtt_total')
        name = _read(dev / 'product_name') or ''
        g = {'vendor': vendor, 'name': name or f'{vendor} graphics', 'card': card.name,
             'vram_bytes': int(vram) if vram.isdigit() else None, 'gtt_bytes': int(gtt) if gtt.isdigit() else None}
        # an integrated chip has a small carve-out (VRAM) and uses the RAM through GTT; a card has its own VRAM
        g['integrated'] = bool(g['vram_bytes'] is not None and g['vram_bytes'] <= 4 * GB and (g['gtt_bytes'] or 0) > g['vram_bytes']) \
            or (vendor == 'Intel')
        found.append(g)
    return found


def _vulkan() -> bool:
    for lib in ('/usr/lib/x86_64-linux-gnu/libvulkan.so.1', '/usr/lib64/libvulkan.so.1', '/usr/lib/libvulkan.so.1',
                '/usr/lib/aarch64-linux-gnu/libvulkan.so.1'):
        if Path(lib).exists():
            return True
    try:
        return 'libvulkan.so.1' in subprocess.run(['ldconfig', '-p'], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return False


def _nvidia() -> list[dict]:
    smi = shutil.which('nvidia-smi')
    if not smi:
        return []
    try:
        out = subprocess.run([smi, '--query-gpu=name,memory.total', '--format=csv,noheader,nounits'],
                             capture_output=True, text=True, timeout=8).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    rows = []
    for line in out.splitlines():
        parts = [x.strip() for x in line.split(',')]
        if len(parts) >= 2 and parts[1].replace('.', '', 1).isdigit():
            rows.append({'vendor': 'NVIDIA', 'name': parts[0], 'vram_bytes': int(float(parts[1]) * 1024 ** 2),
                         'gtt_bytes': None, 'integrated': False})
    return rows


_HW: list = [0.0, None]


def hardware(fresh: bool = False) -> dict:
    """Read at most every ten minutes (the hardware does not change; free memory is read again each time)."""
    if not fresh and _HW[1] is not None and time.monotonic() - _HW[0] < 600:
        return dict(_HW[1], ram_free_bytes=_meminfo().get('MemAvailable'))
    _HW[:] = [time.monotonic(), _hardware()]
    return dict(_HW[1])


def _hardware() -> dict:
    mem = _meminfo()
    gpus = _nvidia() or _drm_gpus()
    dmi = _read('/sys/class/dmi/id/product_name')
    return {'computer': dmi, 'hostname': socket.gethostname(), 'os': platform.platform(terse=True),
            'ram_bytes': mem.get('MemTotal'), 'ram_free_bytes': mem.get('MemAvailable'),
            'cpu': _cpu(), 'gpus': gpus, 'vulkan': _vulkan(), 'measured_at': round(time.time())}


def accelerator(hw: dict) -> dict:
    """Which llama.cpp build fits, and how much memory the model may use.

    * an NVIDIA card or a discrete AMD/Intel card with Vulkan: the GPU build, budget = its VRAM;
    * an integrated AMD/Intel GPU with Vulkan (ROG Ally, most laptops): the Vulkan build, the model lives in the
      shared RAM (GTT), budget = about half of the RAM so the rest of the system keeps working;
    * otherwise the CPU build, budget = about half of the RAM."""
    ram = hw.get('ram_bytes') or 0
    gpus = hw.get('gpus') or []
    vulkan = bool(hw.get('vulkan'))
    card = next((g for g in gpus if not g.get('integrated') and (g.get('vram_bytes') or 0) >= 3 * GB), None)
    if card and (card['vendor'] == 'NVIDIA' or vulkan):
        return {'build': 'vulkan', 'gpu': card['name'], 'budget_bytes': int(card['vram_bytes'] * 0.9),
                'offload': 'all layers on the GPU', 'shared': False}
    igpu = next((g for g in gpus if g.get('integrated')), None)
    if igpu and vulkan and igpu['vendor'] in ('AMD', 'Intel'):
        return {'build': 'vulkan', 'gpu': igpu['name'], 'budget_bytes': int(ram * 0.5),
                'offload': 'all layers on the integrated GPU (shared memory)', 'shared': True}
    return {'build': 'cpu', 'gpu': '', 'budget_bytes': int(ram * 0.45), 'offload': 'CPU only', 'shared': False}


# rough memory bandwidth (GB/s) for the estimate of the speed, when nothing was measured yet
def _bandwidth(hw: dict, acc: dict) -> float:
    name = ((hw.get('cpu') or {}).get('name') or '').lower()
    if 'z1 extreme' in name or '780m' in name or '7840' in name or '8840' in name:
        return 90.0                        # LPDDR5X-7500 shared, about 120 GB/s peak, ~75 % usable
    if acc['build'] == 'vulkan' and not acc['shared']:
        return 250.0
    if any(k in name for k in ('i5-6', 'i5-7', 'i7-6', 'i7-7', 'i3-6', 'i3-7')):
        return 25.0                        # two channels of DDR4-2133/2400, ~34 GB/s peak
    if any(k in name for k in ('i5-8', 'i7-8', 'i5-10', 'i7-10', 'i5-1', 'i7-1')):
        return 28.0
    return 30.0


def estimate(m: dict, hw: dict, acc: dict | None = None) -> dict:
    """Words per second the model may reach here — an ESTIMATE (memory bandwidth ÷ model size), never a
    measurement. ``benchmark()`` replaces it with what llama-server reports."""
    acc = acc or accelerator(hw)
    bw = _bandwidth(hw, acc)
    tps = round(bw / max(0.3, m['gb']) * 0.8, 1)
    return {'tokens_per_s': tps, 'kind': 'estimate', 'basis': f'~{bw:.0f} GB/s memory bandwidth ÷ {m["gb"]} GB'}


def recommend(hw: dict | None = None) -> dict:
    """The model for this computer: the largest that fits the memory budget AND is estimated at 6 words/s or more
    (below that a reply feels stuck); ``alternatives`` lists the others with the reason."""
    hw = hw or hardware()
    acc = accelerator(hw)
    budget = acc['budget_bytes'] / GB
    rows = []
    for m in CATALOG:
        est = estimate(m, hw, acc)
        fits = m['ram_gb'] <= budget + 0.01
        rows.append({**m, 'fits': fits, 'estimate': est,
                     'why': ('fits' if fits else f'needs ~{m["ram_gb"]} GB, about {budget:.1f} GB available for it')})
    usable = [r for r in rows if r['fits'] and r['estimate']['tokens_per_s'] >= 6 and r['id'] != 'qwen3.5-0.8b']
    pick = max(usable, key=lambda r: r['params_b'], default=None) or \
        max((r for r in rows if r['fits']), key=lambda r: r['params_b'], default=None)
    return {'hardware': hw, 'accelerator': acc, 'pick': pick, 'models': rows,
            'context': 16384 if budget >= 6 else 8192}


# ---------------------------------------------------------------- llama-server
def server_args(path: str, hw: dict | None = None, *, port: int = PORT, context: int | None = None) -> list[str]:
    """The options Mona gives ``llama-server`` (all measured choices documented in docs/LOCAL_AI.md):
    ``--jinja`` for tool calls, flash attention and an 8-bit KV cache (half the memory of the context), all layers on
    the GPU when there is one, one thread per physical core on a CPU, local address only."""
    hw = hw or hardware()
    acc = accelerator(hw)
    ctx = context or recommend(hw)['context']
    cores = max(1, int((hw.get('cpu') or {}).get('cores') or 2))
    args = ['-m', str(path), '--host', '127.0.0.1', '--port', str(port), '--jinja', '-c', str(ctx),
            '-fa', 'on', '-ctk', 'q8_0', '-ctv', 'q8_0', '--parallel', '1', '--no-webui',
            '-ngl', '99' if acc['build'] == 'vulkan' else '0']
    if acc['build'] == 'cpu':
        args += ['-t', str(cores)]
    return args


class LocalServer:
    """Mona's own ``llama-server``: started when a local chat needs it, stopped after ``idle_minutes`` without use."""

    def __init__(self):
        self.proc: subprocess.Popen | None = None
        self.last_used = 0.0
        self.lock = threading.Lock()
        self.log_tail = ''
        self._watch = None

    @property
    def base(self) -> str:
        return f'http://127.0.0.1:{int(load_state().get("port") or PORT)}/v1'

    def healthy(self, timeout: float = 1.0) -> bool:
        try:
            with urllib.request.urlopen(self.base.rsplit('/v1', 1)[0] + '/health', timeout=timeout) as r:
                return r.status == 200
        except Exception:
            return False

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def ensure(self, wait: float = 180.0) -> str:
        """Start it when needed; return the address once the model is loaded. Raises RuntimeError with the reason."""
        with self.lock:
            self.last_used = time.monotonic()
            if self.healthy():
                return self.base
            s = installed()
            if not s:
                raise RuntimeError('no local model is installed yet (Settings › Privacy & offline AI › Install)')
            if not self.running():
                env = dict(os.environ)
                libdir = str(Path(s['server']).parent)
                env['LD_LIBRARY_PATH'] = libdir + (':' + env['LD_LIBRARY_PATH'] if env.get('LD_LIBRARY_PATH') else '')
                args = [s['server']] + server_args(s['path'], port=int(s.get('port') or PORT),
                                                    context=int(s.get('context') or 0) or None)
                log = open(folder() / 'server.log', 'wb')
                self.proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                             env=env, start_new_session=True)
                log.close()
                self._start_watch()
            end = time.monotonic() + wait
            while time.monotonic() < end:
                if self.healthy():
                    self.last_used = time.monotonic()
                    return self.base
                if self.proc is not None and self.proc.poll() is not None:
                    tail = _read(folder() / 'server.log')[-600:]
                    raise RuntimeError('the local model server stopped: ' + (tail.splitlines()[-1] if tail else 'no reason given'))
                time.sleep(0.4)
            raise RuntimeError('the local model took too long to load')

    def touch(self):
        self.last_used = time.monotonic()

    def _start_watch(self):
        if self._watch and self._watch.is_alive():
            return

        def watch():
            while self.running():
                idle = float(load_state().get('idle_minutes') or 15)
                if idle > 0 and time.monotonic() - self.last_used > idle * 60:
                    self.stop()
                    return
                time.sleep(20)
        self._watch = threading.Thread(target=watch, daemon=True, name='mona-local-idle')
        self._watch.start()

    def stop(self):
        p, self.proc = self.proc, None
        if p is not None and p.poll() is None:
            p.terminate()
            try:
                p.wait(8)
            except subprocess.TimeoutExpired:
                p.kill()

    def memory_bytes(self) -> int | None:
        """Resident memory of the server process (measured from /proc), or None."""
        pid = self.proc.pid if self.running() else _find_pid()
        if not pid:
            return None
        for line in _read(f'/proc/{pid}/status').splitlines():
            if line.startswith('VmRSS:'):
                return int(line.split()[1]) * 1024
        return None


def _find_pid() -> int | None:
    for p in Path('/proc').glob('[0-9]*'):
        cmd = _read(p / 'cmdline')
        if 'llama-server' in cmd and f'{PORT}' in cmd:
            return int(p.name)
    return None


SERVER = LocalServer()


def detect(timeout: float = 0.6) -> list[dict]:
    """OpenAI-compatible model servers already running on this computer: llama-server (8080, Mona's own port) and
    LM Studio (1234). ``[{'base', 'model', 'server'}]``."""
    out = []
    for port, server in ((8080, 'llama.cpp'), (PORT, 'llama.cpp (Mona)'), (1234, 'LM Studio')):
        base = f'http://127.0.0.1:{port}/v1'
        try:
            with urllib.request.urlopen(base + '/models', timeout=timeout) as r:
                data = json.load(r)
        except Exception:
            continue
        for m in (data.get('data') or [])[:6]:
            if isinstance(m, dict) and m.get('id'):
                out.append({'base': base, 'model': str(m['id'])[:120], 'server': server, 'port': port})
    return out


# ---------------------------------------------------------------- install (network, one time)
def _get(url: str, accept: str = 'application/json', timeout: float = 30):
    from . import privacy
    privacy.record_url('Offline AI', url, 'download the model or llama.cpp')
    req = urllib.request.Request(url, headers={'User-Agent': 'Mona', 'Accept': accept})
    return urllib.request.urlopen(req, timeout=timeout)


def _download(url: str, target: Path, sha256: str = '', progress=None, size: int = 0) -> Path:
    """Resumable download, checked against ``sha256`` when given (the file is removed when it differs)."""
    part = target.with_suffix(target.suffix + '.part')
    have = part.stat().st_size if part.exists() else 0
    from . import privacy
    privacy.record_url('Offline AI', url, 'download the model or llama.cpp')
    req = urllib.request.Request(url, headers={'User-Agent': 'Mona', **({'Range': f'bytes={have}-'} if have else {})})
    with urllib.request.urlopen(req, timeout=60) as r:
        if have and r.status != 206:
            have = 0
        total = int(r.headers.get('Content-Length') or 0) + have or size
        with open(part, 'ab' if have else 'wb') as f:
            done = have
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress and total:
                    progress(done, total)
    if sha256:
        h = hashlib.sha256()
        with open(part, 'rb') as f:
            for block in iter(lambda: f.read(1 << 22), b''):
                h.update(block)
        if h.hexdigest() != sha256.lower():
            part.unlink()
            raise RuntimeError(f'{target.name}: the download does not match its published checksum (removed)')
    part.replace(target)
    return target


def _hf_sha256(repo: str, file: str) -> tuple[str, int]:
    """The SHA-256 and size Hugging Face publishes for a file (its LFS object id)."""
    with _get(f'{HF}/api/models/{repo}/tree/main') as r:
        for item in json.load(r):
            if item.get('path') == file:
                lfs = item.get('lfs') or {}
                return str(lfs.get('oid') or ''), int(lfs.get('size') or item.get('size') or 0)
    raise RuntimeError(f'{file} is not in {repo}')


def _llama_asset(build: str) -> dict:
    arch = {'x86_64': 'x64', 'amd64': 'x64', 'aarch64': 'arm64', 'arm64': 'arm64'}.get(platform.machine().lower(), 'x64')
    wanted = re.compile(rf'llama-b\d+-bin-ubuntu{"-vulkan" if build == "vulkan" else ""}-{arch}\.tar\.gz')
    with _get(RELEASES) as r:
        releases = json.load(r)
    for rel in releases:
        for a in rel.get('assets') or []:
            if wanted.fullmatch(str(a.get('name') or '')):
                digest = str(a.get('digest') or '')
                return {'tag': rel.get('tag_name', ''), 'name': a['name'], 'url': a['browser_download_url'],
                        'sha256': digest.split(':', 1)[1] if digest.startswith('sha256:') else '', 'size': a.get('size') or 0}
    raise RuntimeError(f'no {build} build of llama.cpp for this computer in the latest releases')


def _safe_extract(archive: Path, target: Path):
    target.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive) as t:
        for m in t.getmembers():
            dest = (target / m.name).resolve()
            if target.resolve() not in dest.parents and dest != target.resolve():
                raise RuntimeError('unsafe path in the llama.cpp archive')
            if m.issym() or m.islnk():
                link = (dest.parent / m.linkname).resolve()
                if target.resolve() not in link.parents:
                    raise RuntimeError('unsafe link in the llama.cpp archive')
        t.extractall(target, filter='data') if sys.version_info >= (3, 12) else t.extractall(target)


def install(model_id: str = '', log=print, progress=None, hw: dict | None = None) -> dict:
    """Download llama-server and a model for this computer (about 1–6 GB, once). Returns the saved state."""
    hw = hw or hardware()
    rec = recommend(hw)
    m = model(model_id) if model_id else rec['pick']
    if not m:
        raise RuntimeError('no model fits this computer\'s memory')
    acc = rec['accelerator']
    base = folder()
    log(f'Computer: {hw.get("computer") or hw.get("hostname")}, {((hw.get("ram_bytes") or 0) / GB):.1f} GB RAM, '
        f'{acc["offload"]}.')
    asset = _llama_asset(acc['build'])
    server_dir = base / 'llama.cpp' / asset['tag'] / acc['build']
    server = next(iter(server_dir.rglob('llama-server')), None) if server_dir.exists() else None
    if server is None:
        log(f'Downloading llama.cpp {asset["tag"]} ({acc["build"]} build, {asset["size"] / 1e6:.0f} MB)…')
        archive = _download(asset['url'], base / asset['name'], asset['sha256'], progress, asset['size'])
        _safe_extract(archive, server_dir)
        archive.unlink(missing_ok=True)
        server = next(iter(server_dir.rglob('llama-server')), None)
        if server is None:
            raise RuntimeError('llama-server is missing from the llama.cpp archive')
        server.chmod(0o755)
    models = base / 'models'
    models.mkdir(exist_ok=True)
    target = models / m['file']
    if not target.exists():
        sha, size = _hf_sha256(m['repo'], m['file'])
        log(f'Downloading {m["label"]} {m["quant"]} ({m["gb"]} GB)…')
        _download(f'{HF}/{m["repo"]}/resolve/main/{m["file"]}', target, sha, progress, size)
    if acc['build'] == 'vulkan' and not hw.get('vulkan'):
        log('Vulkan is missing: on Ubuntu, install it with: sudo apt install mesa-vulkan-drivers libvulkan1')
    state = dict(load_state(), model=m['id'], label=m['label'], path=str(target), server=str(server),
                 build=acc['build'], llama=asset['tag'], port=PORT, context=rec['context'],
                 idle_minutes=int(load_state().get('idle_minutes') or 15), installed_at=round(time.time()))
    save_state(state)
    log(f'Ready: {m["label"]} runs on this computer, offline. Pick "Local · {m["label"]}" in the message box.')
    return state


# ---------------------------------------------------------------- benchmark (measured here)
TASKS = [
    {'id': 'chat', 'prompt': 'In two sentences: why is the sky blue?', 'check': r'scatter|Rayleigh|wavelength'},
    {'id': 'code', 'prompt': 'Fix the bug and return only the corrected Python function:\n'
                             'def mean(xs):\n    return sum(xs) / len(xs) + 1', 'check': r'return\s+sum\(xs\)\s*/\s*len\(xs\)\s*(?:\n|$|`)'},
    {'id': 'latex', 'prompt': 'Write a LaTeX equation environment with the Gaussian integral equal to sqrt(pi). '
                              'Only the LaTeX.', 'check': r'\\begin\{equation\*?\}[\s\S]*\\int[\s\S]*\\sqrt\{\\pi\}[\s\S]*\\end\{equation'},
    {'id': 'data', 'prompt': 'Temperatures: 12, 15, 11, 18, 14. What is their mean? Answer with the number only.',
     'check': r'\b14(?:\.0+)?\b'},
    {'id': 'tool', 'prompt': 'What files are in the folder "docs"? Use the tool.', 'tool': True,
     'check': 'list_files'},
]
_BENCH_TOOL = [{'type': 'function', 'function': {'name': 'list_files', 'description': 'List the files of a folder.',
                'parameters': {'type': 'object', 'properties': {'path': {'type': 'string'}}, 'required': ['path']}}}]


def _chat_once(base: str, model_name: str, prompt: str, tools=None, timeout: float = 300) -> dict:
    body = {'model': model_name, 'stream': True, 'temperature': 0.2, 'max_tokens': 400,
            'chat_template_kwargs': {'enable_thinking': False}, 'stream_options': {'include_usage': True},
            'messages': [{'role': 'user', 'content': prompt}]}
    if tools:
        body['tools'] = tools
    req = urllib.request.Request(base.rstrip('/') + '/chat/completions', data=json.dumps(body).encode(),
                                 method='POST', headers={'Content-Type': 'application/json'})
    t0 = time.monotonic()
    first = None
    text, calls, timings, usage = [], [], {}, {}
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            line = raw.decode('utf8', 'replace').strip()
            if not line.startswith('data:'):
                continue
            data = line[5:].strip()
            if data == '[DONE]':
                break
            try:
                ev = json.loads(data)
            except ValueError:
                continue
            timings = ev.get('timings') or timings
            usage = ev.get('usage') or usage
            for ch in ev.get('choices') or []:
                d = ch.get('delta') or {}
                if (d.get('content') or d.get('tool_calls')) and first is None:
                    first = time.monotonic() - t0
                if d.get('content'):
                    text.append(d['content'])
                for tc in d.get('tool_calls') or []:
                    name = (tc.get('function') or {}).get('name')
                    if name:
                        calls.append(name)
    return {'text': ''.join(text), 'calls': calls, 'ttft_s': round(first, 2) if first is not None else None,
            'total_s': round(time.monotonic() - t0, 2), 'timings': timings, 'usage': usage}


def benchmark(base: str = '', model_name: str = '', log=print) -> dict:
    """Runs the five small tasks on the local model and keeps the result (per computer) in ``bench.json``.
    Every number here is measured on this computer; tokens per second are llama-server's own timings."""
    if not base:
        base = SERVER.ensure()
    model_name = model_name or (load_state().get('label') or 'local')
    rows = []
    for task in TASKS:
        try:
            out = _chat_once(base, model_name, task['prompt'], _BENCH_TOOL if task.get('tool') else None)
        except Exception as exc:
            rows.append({'task': task['id'], 'ok': False, 'error': str(exc)[:200]})
            continue
        t = out['timings'] or {}
        ok = (task['check'] in out['calls']) if task.get('tool') else bool(re.search(task['check'], out['text'], re.I))
        rows.append({'task': task['id'], 'ok': ok, 'ttft_s': out['ttft_s'], 'total_s': out['total_s'],
                     'decode_tps': round(float(t['predicted_per_second']), 1) if t.get('predicted_per_second') else None,
                     'prefill_tps': round(float(t['prompt_per_second']), 1) if t.get('prompt_per_second') else None,
                     'output_tokens': t.get('predicted_n') or (out['usage'] or {}).get('completion_tokens')})
        log(f'  {task["id"]:<6} {"ok " if ok else "miss"} first word {out["ttft_s"]} s, '
            f'{rows[-1].get("decode_tps") or "?"} tokens/s')
    speeds = [r['decode_tps'] for r in rows if r.get('decode_tps')]
    result = {'computer': socket.gethostname(), 'model': model_name, 'at': round(time.time()),
              'build': load_state().get('build', ''), 'memory_bytes': SERVER.memory_bytes(),
              'decode_tps': round(sum(speeds) / len(speeds), 1) if speeds else None,
              'ttft_s': min((r['ttft_s'] for r in rows if r.get('ttft_s')), default=None),
              'passed': sum(1 for r in rows if r.get('ok')), 'tasks': rows, 'kind': 'measured'}
    bench = folder() / 'bench.json'
    from .agents.security import atomic_json
    atomic_json(bench, {'runs': ([result] + benchmarks())[:20]})
    return result


def benchmarks() -> list[dict]:
    try:
        data = json.loads((folder() / 'bench.json').read_text(encoding='utf8'))
        return list(data.get('runs') or []) if isinstance(data, dict) else []
    except (OSError, ValueError):
        return []


def status() -> dict:
    """What Settings shows: the hardware, the recommended model, what is installed and running, the last
    measurements."""
    rec = recommend()
    s = installed()
    return {'recommendation': rec, 'installed': s, 'running': SERVER.healthy(0.5),
            'memory_bytes': SERVER.memory_bytes(), 'servers': detect(0.4), 'benchmarks': benchmarks()[:5],
            'idle_minutes': int(load_state().get('idle_minutes') or 15)}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else 'status'
    if cmd == 'hardware':
        print(json.dumps(hardware(fresh=True), indent=2))
    elif cmd == 'recommend':
        rec = recommend()
        acc = rec['accelerator']
        print(f'{acc["offload"]}, about {acc["budget_bytes"] / GB:.1f} GB for the model')
        for m in rec['models']:
            mark = '→' if rec['pick'] and m['id'] == rec['pick']['id'] else ' '
            print(f' {mark} {m["label"]:<13} {m["quant"]:<7} {m["gb"]:>5} GB  ~{m["estimate"]["tokens_per_s"]:>5} tok/s '
                  f'(estimate)  {"fits" if m["fits"] else m["why"]}')
    elif cmd == 'install':
        install(argv[1] if len(argv) > 1 else '',
                progress=lambda d, t: print(f'\r  {100 * d // max(1, t):3d} %', end='', flush=True))
        print()
    elif cmd == 'bench':
        r = benchmark()
        print(json.dumps({k: v for k, v in r.items() if k != 'tasks'}, indent=2))
        SERVER.stop()
    else:
        print(json.dumps(status(), indent=2, default=str))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
