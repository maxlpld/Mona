"""``agent-hub serve`` (headless engine), ``agent-hub pair`` (a pairing code for a phone or a PC),
``agent-hub service install|remove|status`` (keep running in the background), ``agent-hub tailscale``
(print the Tailscale Serve command), ``agent-hub code allow|deny|status`` (0.13.2: the Code page from paired
devices, decided on the engine's own computer — on a server, the only way to turn it on),
``agent-hub latex status|install`` (0.22: is there a LaTeX here, and install Mona's own engine when there is none —
what the installers run, so LaTeX works out of the box), ``agent-hub slicer status|install|test`` (0.26.2: the slicer
for 3D prints on this computer; ``test`` slices a small cube with it), ``agent-hub github status|install|login|setup``
(0.27: GitHub for the agents)."""
from __future__ import annotations

import argparse
import json
import signal
import sys
import threading
import urllib.request

from .. import __version__


def _local_call(path: str, method: str = 'GET', body: dict | None = None):
    from .runner import connect_local
    info = connect_local()
    if info is None:
        raise SystemExit('No Agent Hub engine is running for this user (start it with: agent-hub serve)')
    req = urllib.request.Request(info['url'] + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Authorization': 'Bearer ' + info['token'],
                                          'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read())


def serve(args) -> int:
    from .runner import start
    from .diagnose import tailscale
    host = args.host
    if args.container:
        import os
        if os.environ.get('AGENT_HUB_CONTAINER') != '1':
            print('--container is only for the Docker image (its port is published on 127.0.0.1).', file=sys.stderr)
            return 2
        host = '0.0.0.0'                             # inside the container's own network namespace
    elif host not in ('127.0.0.1', '::1', 'localhost') and not args.i_understand_this_is_exposed:
        print('Refusing to listen on', host, '- Agent Hub listens on 127.0.0.1 and is reached through '
              'Tailscale Serve. Use --i-understand-this-is-exposed only if you really want this.', file=sys.stderr)
        return 2
    handle = start(host=host, port=args.port, vault=True)
    conf = dict(handle.engine.conf)
    import os
    extra = [h.strip().lower() for h in os.environ.get('AGENT_HUB_SERVE_HOSTS', '').split(',') if h.strip()]
    if extra and not set(extra) <= set(conf.get('serve_hosts', [])):
        conf['serve_hosts'] = sorted(set(conf.get('serve_hosts', [])) | set(extra))
        handle.engine.call(lambda: handle.engine.save_settings(conf))
    if args.tailscale:
        ts = tailscale()
        if ts.get('name') and ts['name'].lower() not in conf.get('serve_hosts', []):
            conf['serve_hosts'] = conf.get('serve_hosts', []) + [ts['name'].lower()]
            handle.engine.call(lambda: handle.engine.save_settings(conf))
    if not conf.get('mode'):
        handle.engine.call(lambda: handle.engine.save_settings(dict(handle.engine.conf, mode='remote')))
    print(f'Agent Hub {__version__} engine on {handle.url} (this machine only)', flush=True)
    names = handle.engine.conf.get('serve_hosts', [])
    if names:
        print('Tailscale names allowed:', ', '.join(names), flush=True)
    print(f'Tailscale: tailscale serve --bg --https=443 http://127.0.0.1:{handle.server.port}', flush=True)
    if args.pair:
        code = handle.server.devices.new_code('first device')
        base = ('https://' + names[0]) if names else handle.url
        print(f"Pairing code (5 minutes): {code['code']}  ·  {base}/#pair={code['code']}", flush=True)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, lambda *_: stop.set())
        except (ValueError, OSError):
            pass
    stop.wait()
    handle.stop()
    return 0


def pair(args) -> int:
    data = _local_call('/api/v1/devices/pairing', 'POST', {'name': args.name or ''})
    print(f"Pairing code: {data['code']} (valid {data['seconds'] // 60} minutes)")
    print('Open on the device:', data['link'])
    if args.qr:
        try:
            import segno
            segno.make(data['link'], error='m').terminal(compact=True)
        except ImportError:
            pass
    return 0


def code_cmd(args) -> int:
    """The Code page runs programs and changes files on this computer, so paired devices (phone, laptop, the
    browsers of a server) may use it only when it is allowed here, with this computer's own token."""
    body = {}
    if args.action in ('allow', 'deny'):
        body['code_remote'] = args.action == 'allow'
    if args.python is not None:
        body['code_python'] = args.python.strip()
    conf = _local_call('/api/v1/settings', 'PUT', body) if body else _local_call('/api/v1/settings')
    on = bool(conf.get('code_remote'))
    print('Code page from paired devices:', 'allowed' if on else 'not allowed (only on this computer)')
    print('Python for new virtual environments:', conf.get('code_python') or 'found automatically')
    if args.action == 'allow':
        print('Paired devices can now open folders, change files and run programs here. '
              'Undo with: agent-hub code deny')
    return 0


def latex_cmd(args) -> int:
    """``status``: exit code 0 when a LaTeX engine is found. ``install``: nothing to do when there is one; else
    Mona's own engine goes into its data folder (no administrator, about 15 MB)."""
    from ..documents import settings as doc_settings
    from ..documents import tex, tex_install
    from .runner import data_root
    doc_settings.configure(data_root())
    found = tex.available_engines()
    if found:
        print('LaTeX is installed:', ', '.join(f'{name} ({path})' for name, path in sorted(found.items())))
        return 0
    if args.action == 'status':
        print('LaTeX is not installed on this computer. Install it with: agent-hub latex install')
        return 1
    try:
        path = tex_install.install_engine(print)
    except Exception as exc:
        print('LaTeX could not be installed:', exc, file=sys.stderr)
        print('Mona works without it; Settings › Code › LaTeX installs it later with one button.', file=sys.stderr)
        return 1
    doc_settings.save({'latex_auto_tried': True})
    print('LaTeX is ready:', path)
    return 0


def slicer_cmd(args) -> int:
    """The slicer for 3D prints: is it here, install it, or slice a small cube with it. ``--to`` another folder (the
    Docker image puts it in /opt/mona-slicer)."""
    from pathlib import Path
    from ..printing3d import slicer
    from .runner import data_root
    root = Path(args.to) if args.to else Path(data_root()) / 'printing' / 'slicer'
    tool = slicer.find(root)
    if args.action == 'install' and tool is None:
        print(f'Installing the slicer in {root} (about 140 MB)', flush=True)
        job = slicer.Install(root, wait=True)
        if job.state != 'done':
            print('The slicer could not be installed:', job.error, file=sys.stderr)
            return 1
        tool = slicer.find(root)
    if tool is None:
        print('There is no slicer on this computer. Install it with: agent-hub slicer install')
        return 1
    print('Slicer:', tool['path'])
    missing = slicer.missing_libraries(tool['path'])
    if missing:
        print('It needs: sudo apt install ' + (' '.join(slicer.packages_for(missing)) or ' '.join(missing)))
        return 1
    if args.action != 'status':
        try:
            r = slicer.self_test(tool)
        except slicer.SliceError as exc:
            print(exc, file=sys.stderr)
            return 1
        print(f"It works: a small cube was sliced ({r['layers']} layers, {r['grams']} g, {round((r['seconds'] or 0) / 60)} minutes to print).")
    return 0


def github_cmd(args) -> int:
    """0.27: ``agent-hub github status|install|login|setup`` — the same as Settings › GitHub, in a terminal (setup =
    install when missing, sign in when needed, let git use the sign-in, give commits a name)."""
    from .. import github
    import subprocess
    if args.action in ('install', 'setup') and (args.action == 'install' or not github.gh_path()):
        try:
            r = github.install()
            print(f"GitHub CLI {r['version']} installed in {r['path']}")
        except Exception as exc:
            print('Could not install the GitHub CLI:', exc, file=sys.stderr)
            return 1
    if args.action in ('login', 'setup'):
        if not github.gh_path():
            print('Install the GitHub CLI first: agent-hub github install', file=sys.stderr)
            return 1
        if args.action == 'login' or not github.status().get('login'):
            env = github.path_env({k: v for k, v in __import__('os').environ.items() if k not in ('GH_TOKEN', 'GITHUB_TOKEN')})
            rc = subprocess.call([github.gh_path(), 'auth', 'login', '--hostname', 'github.com', '--git-protocol', 'https',
                                  '--web', '--scopes', 'workflow'], env=env)
            if rc != 0:
                return rc
        github._run(['auth', 'setup-git', '--hostname', 'github.com'], timeout=30)
        github.default_identity()
    st = github.full_status()
    print(json.dumps({k: st[k] for k in ('installed', 'version', 'path', 'login', 'git_uses_gh', 'identity', 'error')}, indent=1))
    try:                                             # a running engine tells its agents at once
        _local_call('/api/v1/github')
    except BaseException:
        pass
    return 0


def service_cmd(args) -> int:
    from . import service
    if args.action == 'install':
        print(json.dumps(service.install(args.port), indent=1))
    elif args.action == 'remove':
        print(json.dumps(service.uninstall(), indent=1))
    else:
        print(json.dumps(service.status(), indent=1))
    return 0


def main(argv) -> int:
    parser = argparse.ArgumentParser(prog='agent-hub')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('serve', help='run the engine without a window (home server, VPS, background service)')
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=8765)
    p.add_argument('--tailscale', action='store_true', help="allow this machine's Tailscale name")
    p.add_argument('--pair', action='store_true', help='print a pairing code at start')
    p.add_argument('--data', help='data folder')
    p.add_argument('--i-understand-this-is-exposed', action='store_true', help=argparse.SUPPRESS)
    p.add_argument('--container', action='store_true', help=argparse.SUPPRESS)
    p = sub.add_parser('pair', help='a pairing code for a new device')
    p.add_argument('--name', default='')
    p.add_argument('--qr', action='store_true')
    p = sub.add_parser('code', help='let paired devices use the Code page (it runs programs on this computer)')
    p.add_argument('action', choices=['allow', 'deny', 'status'])
    p.add_argument('--python', default=None, help='Python used to create virtual environments ("" = found)')
    p = sub.add_parser('latex', help='is LaTeX installed here? install Mona\'s own engine when it is not')
    p.add_argument('action', choices=['status', 'install'])
    p.add_argument('--data', help='data folder')
    p = sub.add_parser('slicer', help='the slicer for 3D prints on this computer: is it here, install it, try it')
    p.add_argument('action', choices=['status', 'install', 'test'])
    p.add_argument('--to', default='', help='install it in (or look in) this folder')
    p.add_argument('--data', help='data folder')
    p = sub.add_parser('github', help='GitHub for the agents: install the GitHub CLI, sign in, let git use it')
    p.add_argument('action', choices=['status', 'install', 'login', 'setup'])
    p = sub.add_parser('service', help='background service (keep running after the window closes)')
    p.add_argument('action', choices=['install', 'remove', 'status'])
    p.add_argument('--port', type=int, default=8765)
    args = parser.parse_args(argv)
    if args.command == 'serve':
        import os
        os.environ['AGENT_HUB_HEADLESS'] = '1'          # the Update button restarts a headless engine itself
        if args.container:
            from .selfupdate import use_runtime
            use_runtime(argv)                           # a newer version installed by the Update button
    if getattr(args, 'data', None):
        import os
        os.environ['AGENT_HUB_DATA'] = args.data
    return {'serve': serve, 'pair': pair, 'service': service_cmd, 'code': code_cmd, 'latex': latex_cmd, 'slicer': slicer_cmd,
            'github': github_cmd}[args.command](args)
