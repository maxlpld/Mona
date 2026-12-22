#!/usr/bin/env bash
# 0.26.2: the Docker image as a server gets it (packaging/docker-compose.yml), built with the Mona of this checkout instead
# of a release, then used as on a server: no capabilities, no new privileges, its own user. The slicer in it slices a
# cube and a model of two colours for real, the engine answers, and a chat's tool draws on a board.
#   bash tools/check_image.sh          (needs Docker and python3 with pyyaml and build)
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d); trap 'rm -rf "$tmp"; docker rm -f mona-check >/dev/null 2>&1 || true' EXIT
python3 -m pip wheel --no-deps -q -w "$tmp" .
python3 - "$tmp" <<'PY'
import re, sys, pathlib, yaml
tmp = pathlib.Path(sys.argv[1])
wheel = next(tmp.glob('agent_hub-*.whl')).name
text = yaml.safe_load(open('packaging/docker-compose.yml'))['services']['agent-hub']['build']['dockerfile_inline'].replace('$$', '$')
new, n = re.subn(r'RUN curl -fsSL -o /tmp/agent_hub\S+ \\\n\s*"https://github.com\S+" \\\n\s*&& ', f'COPY {wheel} /tmp/\nRUN ', text)
assert n == 1, 'the line that downloads Mona was not found'
(tmp / 'Dockerfile').write_text(new)
(tmp / 'version').write_text(wheel.split('-')[1])
PY
docker build -q -t mona-check --build-arg AGENT_HUB_VERSION="$(cat "$tmp/version")" "$tmp"
docker run -d --name mona-check --cap-drop ALL --security-opt no-new-privileges:true --memory 3g --pids-limit 256 mona-check
docker exec mona-check agent-hub slicer test
for _ in $(seq 1 60); do docker exec mona-check agent-hub pair >/dev/null 2>&1 && break; sleep 1; done
docker exec mona-check agent-hub pair
docker exec -i mona-check /opt/agent-hub/bin/python - <<'PY'
import tempfile
from pathlib import Path
from agent_hub.engine.runner import connect_local
from agent_hub.printing3d import slicer
import json, urllib.request
info = connect_local()
def api(method, path, body=None):
    r = urllib.request.Request(info['url'] + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                               headers={'Authorization': 'Bearer ' + info['token'], 'Content-Type': 'application/json'})
    return json.loads(urllib.request.urlopen(r, timeout=120).read())
s = api('GET', '/api/v1/printers')['slicer']
print('the page says:', s)
assert s['ready'] and s['where'] == 'here' and not s['missing'], s
tool = slicer.find(None)
with tempfile.TemporaryDirectory() as t:
    a, b = Path(t) / 'a.stl', Path(t) / 'b.stl'
    slicer.cube(a, 20, 4)
    slicer.cube(b, 10, 8)
    for printer in ('P1S', 'A1', 'A1 mini', 'X1 Carbon', 'P2S', 'H2S'):
        r = slicer.run(tool, {'printer': printer, 'quality': 'standard', 'copies': 2, 'supports': True, 'filaments': [{'type': 'PLA', 'color': '#ff0000'}, {'type': 'PLA', 'color': '#ffffff'}],
                              'parts': [{'file': str(a), 'filament': 1}, {'file': str(b), 'filament': 2}]}, Path(t) / 'job')
        assert len(r['filaments']) == 2 and r['grams'] > 1, r
        print(printer, r['seconds'], 's', r['grams'], 'g')
chat = api('POST', '/api/v1/chats', {'title': 'check'})['id']
r = api('POST', '/api/v1/desk/tool', {'chat': chat, 'tool': 'board_draw', 'args': {'svg': '<circle r="40" stroke="red"/>'}})
assert r['content'][1]['type'] == 'image', r
print('All good in the image')
PY
