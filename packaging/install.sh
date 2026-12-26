#!/usr/bin/env bash
# Agent Hub server installer (Linux with systemd). One command does everything; read it before running it.
#
#   curl -fsSL https://github.com/maxlpld/Mona/releases/latest/download/install.sh | sudo bash
#
#   sudo bash install.sh                 # install version @VERSION@ as a system service
#   sudo bash install.sh --docker        # the same in Docker (folder /srv/agent-hub; --dir another folder);
#                                        # run it again to update the image: folder, port and address stay
#   sudo bash install.sh --update        # update to the latest release (later: the Update button does it)
#   sudo bash install.sh --wheel FILE    # install a wheel you downloaded
#   sudo bash install.sh --port 8765     # another local port
#   options: --no-agents (skip Claude Code, Codex) · --no-serve (skip Tailscale Serve) · --no-pair
#            --github (set up GitHub for the agents now) · --no-github (later, in Settings › GitHub; no question)
#
# What it does: installs what is missing (Python venv, git, Node.js) with apt; creates the system user "agenthub"
# (home /home/agenthub), a virtual environment in /opt/agent-hub and the systemd service "agent-hub" that runs the
# engine on 127.0.0.1 only (or, with --docker, a container published on 127.0.0.1 only, with memory and CPU
# limits); installs Claude Code and Codex for that user; gives the engine a private address on your tailnet
# with Tailscale Serve (never Funnel) when Tailscale is set up; prints a pairing code for your first device.
# It opens no port, changes no firewall and touches no other service or container.
set -euo pipefail

VERSION="@VERSION@"
REPO="maxlpld/Mona"
PORT=8765
WHEEL=""
UPDATE=0
DOCKER=0
DIR=""
PORT_SET=0
AGENTS=1
SERVE=1
PAIR=1
GITHUB=ask
SERVICE_USER="agenthub"
PREFIX="/opt/agent-hub"

while [ $# -gt 0 ]; do
  case "$1" in
    --update) UPDATE=1 ;;
    --wheel) WHEEL="$2"; shift ;;
    --port) PORT="$2"; PORT_SET=1; shift ;;
    --version) VERSION="$2"; shift ;;
    --docker) DOCKER=1 ;;
    --dir) DIR="$2"; shift ;;
    --no-agents) AGENTS=0 ;;
    --no-serve) SERVE=0 ;;
    --no-pair) PAIR=0 ;;
    --github) GITHUB=yes ;;
    --no-github) GITHUB=no ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
if [ "$(id -u)" -ne 0 ]; then echo "Run with sudo (it creates a user and a system service)." >&2; exit 1; fi

if [ "$UPDATE" = 1 ] && [ -z "$WHEEL" ]; then
  latest=$(curl -fsSL "https://api.github.com/repos/$REPO/releases/latest" | python3 -c 'import json,sys; print(json.load(sys.stdin)["tag_name"].lstrip("v"))' || true)
  VERSION="${latest:-$VERSION}"
fi

port_busy() { ss -lnt 2>/dev/null | awk '{print $4}' | grep -Eq "(^|:)$1\$"; }

tailscale_name() {
  command -v tailscale >/dev/null || return 0
  tailscale status --json 2>/dev/null | python3 -c 'import json,sys
try: print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))
except Exception: pass' || true
}

serve_https() {   # Tailscale Serve on 443 -> 127.0.0.1:$1, unless 443 already serves something else
  [ "$SERVE" = 1 ] || return 0
  local name; name=$(tailscale_name)
  if [ -z "$name" ]; then
    echo "Tailscale is not set up on this computer: install it and run 'sudo tailscale up', then run this again"
    echo "(or later: sudo tailscale serve --bg --https=443 http://127.0.0.1:$1)."
    return 0
  fi
  local current; current=$(tailscale serve status --json 2>/dev/null || echo '{}')
  if echo "$current" | python3 -c 'import json,sys
d=json.load(sys.stdin) or {}
web=d.get("Web") or {}
used=[h for k,v in web.items() if k.endswith(":443") for h in (v.get("Handlers") or {}).values()]
sys.exit(0 if used and not any(str(h.get("Proxy","")).endswith(":'"$1"'") for h in used) else 1)'; then
    echo "Tailscale Serve already uses port 443 for something else: left as it is."
    echo "Add Agent Hub on another port:  sudo tailscale serve --bg --https=8443 http://127.0.0.1:$1"
    return 0
  fi
  if tailscale serve --bg --https=443 "http://127.0.0.1:$1" >/dev/null 2>&1; then
    ADDRESS="https://$name"
  else
    echo "Tailscale Serve did not start. Turn on HTTPS certificates in your Tailscale settings on the web (DNS › Enable HTTPS),"
    echo "then run:  sudo tailscale serve --bg --https=443 http://127.0.0.1:$1"
  fi
}

# 0.27: GitHub for the agents (push, pull requests, releases), now or later. "Now" installs the GitHub CLI in the
# service user's home (no administrator rights; in Docker on the volume, so updates keep it) and signs in with a
# one-time code typed at github.com/login/device. Asked only when someone is at the terminal; never on an update.
github_setup() {   # $@: the command that runs "agent-hub github setup" as the service user
  [ "$GITHUB" = no ] && return 0
  local tty=0
  { : < /dev/tty; } 2>/dev/null && { : > /dev/tty; } 2>/dev/null && tty=1      # a terminal that can really be opened
  if [ "$GITHUB" = ask ]; then
    [ "$UPDATE" = 0 ] && [ "$tty" = 1 ] || { echo "GitHub for the agents: later, in Settings › GitHub."; return 0; }
    printf '\nSet up GitHub for the agents now (push, pull requests, releases)? [y/N] ' > /dev/tty 2>/dev/null || true
    local answer=''; read -r answer < /dev/tty 2>/dev/null || true
    case "$answer" in y|Y|yes|YES) ;; *) echo "Later: Settings › GitHub, from any device."; return 0 ;; esac
  fi
  if [ "$tty" = 1 ]; then "$@" < /dev/tty || echo "GitHub was not set up: do it later in Settings › GitHub."
  else echo "GitHub needs a terminal for its sign-in: run this later, or use Settings › GitHub:  $*"; fi
  return 0
}

ADDRESS=""
NAME=$(tailscale_name)

# ------------------------------------------------------------------ prerequisites
if command -v apt-get >/dev/null; then
  need=()
  command -v python3 >/dev/null || need+=(python3)
  python3 -m venv --help >/dev/null 2>&1 || need+=(python3-venv)
  command -v git >/dev/null || need+=(git)
  command -v curl >/dev/null || need+=(curl)
  if [ "$DOCKER" = 0 ] && [ "$AGENTS" = 1 ] && ! command -v node >/dev/null; then need+=(nodejs npm); fi
  if [ ${#need[@]} -gt 0 ]; then
    say "Installing ${need[*]}"
    apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${need[@]}"
  fi
  # 0.14: Purrview's PDF (WeasyPrint's libraries and a font) and printing (the CUPS client); each one is
  # optional, so a system without one of them still installs
  if [ "$DOCKER" = 0 ]; then
    paper=()
    for pkg in cups-client libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core; do
      dpkg -s "$pkg" >/dev/null 2>&1 || paper+=("$pkg")
    done
    # 0.18: the LaTeX and Presentations pages (compiling, LaTeX boxes of slides); optional too
    for pkg in texlive-latex-recommended texlive-latex-extra texlive-science texlive-fonts-recommended latexmk poppler-utils; do
      dpkg -s "$pkg" >/dev/null 2>&1 || paper+=("$pkg")
    done
    # 0.21: the Poster page: the PDF of an abstract uses fonts with the widths of Times New Roman and Arial, so its
    # lines break as on the page
    for pkg in fonts-liberation; do
      dpkg -s "$pkg" >/dev/null 2>&1 || paper+=("$pkg")
    done
    # 0.22: one set of document fonts on every server, so a page and its PDF show the same font everywhere: the
    # default font of presentations (Inter) and fonts with the widths of Calibri and Cambria
    for pkg in fonts-inter fonts-crosextra-carlito fonts-crosextra-caladea; do
      dpkg -s "$pkg" >/dev/null 2>&1 || paper+=("$pkg")
    done
    # 0.26: the camera of the larger 3D printers; 0.26.2: the libraries of the slicer
    for pkg in libwebkit2gtk-4.1-0 libgtk-3-0 libgl1 libegl1 libopengl0 libglu1-mesa libgstreamer1.0-0 libgstreamer-plugins-base1.0-0 libsecret-1-0 libmanette-0.2-0 libfontconfig1; do
      dpkg -s "$pkg" >/dev/null 2>&1 || dpkg -s "${pkg}t64" >/dev/null 2>&1 || paper+=("$pkg")
    done
    command -v ffmpeg >/dev/null || paper+=(ffmpeg)
    if [ ${#paper[@]} -gt 0 ]; then
      say "Installing what Purrview, the LaTeX page and 3D printers need: ${paper[*]}"
      [ ${#need[@]} -gt 0 ] || apt-get update -qq || true
      for pkg in "${paper[@]}"; do
        DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "$pkg" >/dev/null 2>&1 \
          || echo "note: $pkg is not available here; Purrview's settings say what is missing."
      done
    fi
  fi
fi
command -v python3 >/dev/null || { echo "python3 (3.10 or newer) is required." >&2; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' || { echo "Python 3.10 or newer is required." >&2; exit 1; }

# ------------------------------------------------------------------ Docker
if [ "$DOCKER" = 1 ]; then
  command -v docker >/dev/null && docker compose version >/dev/null 2>&1 \
    || { echo "Docker with the Compose plugin is required for --docker (https://docs.docker.com/engine/install/)." >&2; exit 1; }
  # 0.26.2: run again on a server that has it: the same folder, port and address as before
  if [ -z "$DIR" ]; then
    DIR=$(docker ps -a --filter label=com.docker.compose.service=agent-hub --format '{{.Label "com.docker.compose.project.working_dir"}}' 2>/dev/null | head -1 || true)
    [ -n "$DIR" ] && [ -f "$DIR/docker-compose.yml" ] || DIR="/srv/agent-hub"
  fi
  mkdir -p "$DIR"
  cd "$DIR"
  OLD_HOSTS=""
  if [ -f docker-compose.yml ]; then
    cp -p docker-compose.yml docker-compose.yml.before               # what you changed by hand is still there
    old_port=$(sed -n 's/^ *- *"127\.0\.0\.1:\([0-9]*\):8765".*/\1/p' docker-compose.yml | head -1)
    [ "$PORT_SET" = 0 ] && [ -n "$old_port" ] && PORT="$old_port"
    OLD_HOSTS=$(sed -n 's/^ *AGENT_HUB_SERVE_HOSTS: *"\([^"]*\)".*/\1/p' docker-compose.yml | head -1)
  fi
  say "Agent Hub $VERSION in Docker ($DIR)"
  curl -fsSL -o docker-compose.yml "https://github.com/$REPO/releases/download/v$VERSION/docker-compose.yml"
  curl -fsSL -o SHA256SUMS.txt "https://github.com/$REPO/releases/download/v$VERSION/SHA256SUMS.txt"
  sha256sum --ignore-missing -c SHA256SUMS.txt >/dev/null || { echo "checksum mismatch: not installing" >&2; exit 1; }
  running=$(docker compose ps -q agent-hub 2>/dev/null || true)
  if [ -z "$running" ]; then
    while port_busy "$PORT"; do PORT=$((PORT + 1)); done           # never take a port another program uses
  fi
  sed -i "s#\"127.0.0.1:8765:8765\"#\"127.0.0.1:$PORT:8765\"#" docker-compose.yml
  [ -z "$OLD_HOSTS" ] || sed -i "s#AGENT_HUB_SERVE_HOSTS: \"\"#AGENT_HUB_SERVE_HOSTS: \"$OLD_HOSTS\"#" docker-compose.yml
  if [ ! -f docker-compose.yml.before ] && [ ! -f compose.override.yaml ] && [ ! -f compose.override.yml ] && [ ! -f docker-compose.override.yml ] && [ ! -f docker-compose.override.yaml ]; then                         # your own settings, kept by updates
    mem_kb=$(awk '/MemTotal/ {print $2}' /proc/meminfo)
    mem_mb=$(( mem_kb / 1024 / 3 )); [ "$mem_mb" -lt 1024 ] && mem_mb=1024
    cores=$(nproc); cpus=$(( cores / 2 )); [ "$cpus" -lt 1 ] && cpus=1
    cat > compose.override.yaml <<YAML
services:
  agent-hub:
    environment:
      AGENT_HUB_SERVE_HOSTS: "$NAME"
    mem_limit: ${mem_mb}m
    memswap_limit: $(( mem_mb + 512 ))m
    cpus: "$cpus.0"
    pids_limit: 256
    security_opt:
      - no-new-privileges:true
    cap_drop:
      - ALL
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
YAML
    echo "limits: ${mem_mb} MB of memory, $cpus CPU core(s) (edit $DIR/compose.override.yaml to change)"
  fi
  say "Building and starting (the first time takes a while)"
  docker compose up -d --build
  for _ in $(seq 1 60); do docker compose exec -T agent-hub agent-hub pair --help >/dev/null 2>&1 && break; sleep 2; done
  serve_https "$PORT"
  say "Agent Hub $VERSION is running in Docker on 127.0.0.1:$PORT"
  if [ "$PAIR" = 1 ]; then
    for _ in $(seq 1 30); do docker compose exec -T agent-hub agent-hub pair --qr 2>/dev/null && break; sleep 2; done
  fi
  github_setup docker compose exec agent-hub agent-hub github setup
  echo
  echo "Open ${ADDRESS:-the address of this computer on your tailnet} on your phone or PC (Tailscale connected) and type the code."
  echo "In the app: Settings › AI accounts to add API keys. For a Claude or ChatGPT subscription, once:"
  echo "  cd $DIR && sudo docker compose exec agent-hub claude            (then /login)"
  echo "  cd $DIR && sudo docker compose exec agent-hub codex login --device-auth"
  echo "Updates: Settings › Updates › Update the server, from any device."
  exit 0
fi

# ------------------------------------------------------------------ system service
command -v git >/dev/null || echo "note: git is not installed; agents and worktrees need it (apt install git)."
if command -v node >/dev/null; then
  node -e 'process.exit(parseInt(process.versions.node) >= 20 ? 0 : 1)' \
    || echo "note: Node.js $(node --version) is older than 20; Claude Code and Codex need Node.js 20 or newer."
else
  echo "note: Node.js 20+ is not installed; Claude Code and Codex need it."
fi

if ! id "$SERVICE_USER" >/dev/null 2>&1; then
  useradd --system --create-home --home-dir "/home/$SERVICE_USER" --shell /bin/bash "$SERVICE_USER"
  echo "created user $SERVICE_USER"
fi
sudo -u "$SERVICE_USER" mkdir -p "/home/$SERVICE_USER/github" "/home/$SERVICE_USER/.npm-global"
sudo -u "$SERVICE_USER" bash -c 'command -v npm >/dev/null && npm config set prefix "$HOME/.npm-global" || true'

say "Agent Hub $VERSION"
mkdir -p "$PREFIX"
[ -x "$PREFIX/venv/bin/python" ] || python3 -m venv "$PREFIX/venv"
"$PREFIX/venv/bin/pip" install -q --upgrade pip
if [ -z "$WHEEL" ]; then
  WHEEL="/tmp/agent_hub-$VERSION-py3-none-any.whl"
  curl -fsSL -o "$WHEEL" "https://github.com/$REPO/releases/download/v$VERSION/agent_hub-$VERSION-py3-none-any.whl"
  curl -fsSL -o /tmp/agent-hub-SHA256SUMS.txt "https://github.com/$REPO/releases/download/v$VERSION/SHA256SUMS.txt"
  (cd /tmp && grep " agent_hub-$VERSION-py3-none-any.whl\$" agent-hub-SHA256SUMS.txt | sha256sum -c -) \
    || { echo "checksum mismatch: not installing" >&2; exit 1; }
fi
# the server needs no Qt: the wheel without its desktop dependency, plus what the engine uses
"$PREFIX/venv/bin/pip" install -q --no-deps --force-reinstall "$WHEEL"
"$PREFIX/venv/bin/pip" install -q "cryptography>=41" "segno>=1.5" "keyring>=24"
"$PREFIX/venv/bin/pip" install -q "weasyprint>=60" "pymupdf>=1.23" "pypdf>=4" "pillow>=10" "python-pptx>=0.6.21" \
  || echo "note: Purrview's PDF parts could not be installed; Settings › Purrview › Printing › Repair."
"$PREFIX/venv/bin/pip" install -q "numpy>=1.24" "tifffile>=2023.1" \
  || echo "note: Astrophoto's picture parts could not be installed; the Update button tries again."
chown -R "$SERVICE_USER:$SERVICE_USER" "$PREFIX/venv"      # so the Update button can update it later
ln -sf "$PREFIX/venv/bin/agent-hub" /usr/local/bin/agent-hub

if [ "$AGENTS" = 1 ] && command -v npm >/dev/null; then
  say "Claude Code and Codex for $SERVICE_USER"
  sudo -iu "$SERVICE_USER" npm install -g -s @anthropic-ai/claude-code @openai/codex \
    || echo "note: the agents could not all be installed; the app works with API keys meanwhile."
fi
# 0.24: Mona no longer uses Pi. The Pi that earlier versions of this installer put in place is removed again.
if command -v npm >/dev/null && sudo -iu "$SERVICE_USER" npm ls -g --depth=0 @mariozechner/pi-coding-agent >/dev/null 2>&1; then
  say "Removing Pi (no longer used by Mona)"
  sudo -iu "$SERVICE_USER" npm uninstall -g -s @mariozechner/pi-coding-agent || true
fi

# 0.22: LaTeX out of the box. The TeX Live packages above are used when the system has them; where they could not
# be installed (no apt, a package missing), Mona's own LaTeX engine goes into the service user's data folder.
if sudo -iu "$SERVICE_USER" agent-hub latex status >/dev/null 2>&1; then
  say "LaTeX: installed"
else
  say "LaTeX: not found; installing Mona's own LaTeX engine for $SERVICE_USER (about 15 MB)"
  sudo -iu "$SERVICE_USER" agent-hub latex install \
    || echo "note: LaTeX was not installed; Settings › Code › LaTeX installs it later with one button."
fi

# 0.26.2: the slicer for 3D prints, so a print can be prepared and started from the phone
say "The slicer for 3D prints (about 140 MB, once)"
sudo -iu "$SERVICE_USER" agent-hub slicer install \
  || echo "note: the slicer is not ready; Workshop > Printers says what is missing."

if [ "$UPDATE" = 0 ] || [ ! -f /etc/systemd/system/agent-hub.service ]; then
  if ! systemctl is-active --quiet agent-hub.service; then
    while port_busy "$PORT"; do PORT=$((PORT + 1)); done
  fi
fi

cat > /etc/systemd/system/agent-hub.service <<UNIT
[Unit]
Description=Agent Hub engine (127.0.0.1 only; remote access through Tailscale Serve)
After=network-online.target tailscaled.service
Wants=network-online.target

[Service]
User=$SERVICE_USER
WorkingDirectory=/home/$SERVICE_USER
Environment=PATH=/home/$SERVICE_USER/.npm-global/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=$PREFIX/venv/bin/agent-hub serve --host 127.0.0.1 --port $PORT --tailscale
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now agent-hub.service
systemctl restart agent-hub.service

for _ in $(seq 1 30); do port_busy "$PORT" && break; sleep 1; done
serve_https "$PORT"

say "Agent Hub $VERSION is running on 127.0.0.1:$PORT (user $SERVICE_USER)"
if [ "$PAIR" = 1 ] && [ "$UPDATE" = 0 ]; then
  sleep 2
  sudo -iu "$SERVICE_USER" agent-hub pair --qr || echo "pair later:  sudo -iu $SERVICE_USER agent-hub pair --qr"
fi
github_setup sudo -iu "$SERVICE_USER" agent-hub github setup
echo
echo "Open ${ADDRESS:-the address of this computer on your tailnet} on your phone or PC (Tailscale connected) and type the code."
echo "In the app: Settings › AI accounts to add API keys. For a Claude or ChatGPT subscription, once:"
echo "  sudo -iu $SERVICE_USER claude            (then /login)"
echo "  sudo -iu $SERVICE_USER codex login --device-auth"
echo "Updates: Settings › Updates › Update the server, from any device."
