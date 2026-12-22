#!/usr/bin/env bash
# 0.14 — the Docker image's Purrview parts, checked on CI in the image's own base (node:22-trixie-slim):
# the system packages of packaging/docker-compose.yml, Mona with Purrview's Python parts, a real PDF made by
# WeasyPrint, then printing without CUPS (a clear message, no crash) and with CUPS on its socket (a printer found,
# chosen and printed to, in colour and in black and white).
#   docker run --rm -v "$PWD:/src:ro" node:22-trixie-slim bash /src/tools/check_printing_image.sh
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
step() { printf '\n== %s\n' "$*"; }

step "The image's system packages (as in packaging/docker-compose.yml)"
pkgs=$(grep -o 'cups-client libpango[^\\]*' /src/packaging/docker-compose.yml | head -1)
echo "$pkgs"
apt-get update -qq
apt-get install -y -qq --no-install-recommends python3 python3-venv ca-certificates $pkgs >/dev/null

step "Mona with Purrview's Python parts"
cp -r /src /tmp/src
python3 -m venv /opt/v
/opt/v/bin/pip install -q --upgrade pip
/opt/v/bin/pip install -q /tmp/src "weasyprint>=60" "pymupdf>=1.23" "pypdf>=4"
export CUPS_SERVER=/run/cups/cups.sock
mkdir -p /run/cups

step "PDF without any printer, and printing without CUPS running"
/opt/v/bin/python - <<'PY'
from pathlib import Path
from agent_hub.newspaper import render, printing
info = render.renderer_info()
assert info['renderer'] == 'weasyprint' and not info['weasyprint_error'], info
pdf = render.test_pdf('A4')
assert pdf[:4] == b'%PDF' and len(pdf) > 1000, len(pdf)
Path('/tmp/test.pdf').write_bytes(pdf)
c = printing.check({})
print('check without CUPS:', c['problems'])
assert c['renderer'] == 'weasyprint' and c['cups_client'] and not c['cups_server'], c
assert any('cannot be reached' in p for p in c['problems']), c['problems']
r = printing.print_file(Path('/tmp/test.pdf'), {})
assert r['ok'] is False and 'cannot be reached' in r['error'], r
print('OK: the PDF is made, and printing without CUPS says what to do:', r['error'][:90])
PY

step "CUPS on its socket, with a test printer"
apt-get install -y -qq --no-install-recommends cups >/dev/null 2>&1 || apt-get install -y -qq cups
grep -q '^FileDevice' /etc/cups/cups-files.conf || echo 'FileDevice Yes' >> /etc/cups/cups-files.conf
cupsd
for _ in $(seq 1 30); do [ -S /run/cups/cups.sock ] && break; sleep 0.5; done
ls -l /run/cups/cups.sock
lpadmin -p TestPrinter -E -v file:///tmp/printed.out -m raw 2>&1 | grep -v -i deprecat || true
cupsenable TestPrinter; cupsaccept TestPrinter

/opt/v/bin/python - <<'PY'
import time
from pathlib import Path
from agent_hub.newspaper import printing
c = printing.check({'printer': 'TestPrinter'})
print('check with CUPS:', {k: c[k] for k in ('printers', 'default', 'selected', 'selected_state', 'problems')})
assert c['cups_server'] and 'TestPrinter' in c['printers'] and c['selected_state'] in ('ready', 'printing'), c
assert not any('cannot be reached' in p for p in c['problems']), c['problems']
nodefault = printing.check({})                      # no default printer, none chosen: said clearly
assert any('No printer is chosen' in p for p in nodefault['problems']), nodefault['problems']
for color in (True, False):
    r = printing.print_file(Path('/tmp/test.pdf'), {'printer': 'TestPrinter', 'print_color': color, 'duplex': False})
    assert r['ok'], r
missing = printing.print_file(Path('/tmp/test.pdf'), {'printer': 'NoSuchPrinter'})
assert not missing['ok'] and 'NoSuchPrinter' in missing['error'], missing
import subprocess
jobs = ''
for _ in range(60):                                 # CUPS took both jobs (and, with its file device, finished them)
    jobs = subprocess.run(['lpstat', '-W', 'all', '-o', 'TestPrinter'], capture_output=True, text=True).stdout
    done = subprocess.run(['lpstat', '-W', 'completed', '-o', 'TestPrinter'], capture_output=True, text=True).stdout
    if len([l for l in done.splitlines() if l.strip()]) >= 2:
        break
    time.sleep(0.5)
print('jobs:', jobs.strip() or '(none)')
print('completed:', done.strip() or '(none)')
if len([l for l in done.splitlines() if l.strip()]) < 2:
    print(open('/var/log/cups/error_log').read()[-3000:] if Path('/var/log/cups/error_log').exists() else 'no CUPS log')
assert len([l for l in jobs.splitlines() if l.strip()]) >= 2, 'CUPS did not receive the two jobs'
print('OK: printer found, chosen, printed to (colour and black and white); a missing printer is explained')
PY
step "All checks passed"
