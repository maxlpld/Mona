"""0.33.2: Mona's spelling and grammar checker for real (CI): ``install`` downloads it as Mona does; ``check`` runs it
and finds mistakes in English, French and German. CI runs ``check`` in a network namespace that has only the loopback:
it works with no network at all, so no text can leave."""
import hashlib
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from agent_hub.documents import grammar, grammar_local as gl  # noqa: E402

gl.shutil.which = lambda name: None          # as on a computer without Java: Mona's own is used
CASES = {'en-GB': ('This is a sentense whith mistakes.', 'sentense'), 'fr': ('Une phrase avec une erreure simple.', 'erreure'),
         'de-CH': ('Das ist ein Satz mit einem Fehlr darin.', 'Fehlr')}

if sys.argv[1] == 'install':
    real = gl._download

    def download(url, target, *a, **k):
        path = real(url, target, *a, **k)
        print('SHA-256', path.name, hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_size)
        return path
    gl._download = download
    gl.install()
else:
    try:
        socket.create_connection(('github.com', 443), timeout=3)
        raise SystemExit('this check must run without a network')
    except OSError:
        print('no network here: good')
    end = time.time() + 120
    while not (url := gl.SERVER.ensure()):
        assert time.time() < end, (gl.folder() / 'server.log').read_text()[-2000:]
        time.sleep(1)
    for lang, (text, wrong) in CASES.items():
        t = time.time()
        found = [text[m['offset']:m['offset'] + m['length']] for m in grammar.check(text, lang, url)['matches']]
        print(lang, found, f'{time.time() - t:.1f} s')
        assert wrong in found, (lang, found)
    print('memory', next(x for x in Path(f'/proc/{gl.SERVER.proc.pid}/status').read_text().splitlines() if x.startswith('VmRSS')))
    gl.SERVER.stop()
    assert not gl.SERVER.healthy()
