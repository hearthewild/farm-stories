#!/usr/bin/env bash
# One-time setup of a Farm Stories server on Debian or Ubuntu, any provider (docs/SELF-HOSTING.md). Run as root
# from a copy of this repository's deploy/ folder:   sudo bash setup-server.sh [--own-python]
#   --own-python   for a server that runs other things: install no system packages at all. The farm user gets its own
#                  Python 3.12 from uv (https://docs.astral.sh/uv, a single program kept in the farm user's home), so
#                  the system's Python, SQLite and every other package stay exactly as they are. No socat: the
#                  laptop door (FARM_DOOR_TO) then needs `apt-get install socat` later, which adds only socat.
#   --with-rclone  also fetch rclone (https://rclone.org, one program) into the farm user's home, for backups to
#                  Dropbox, Google Drive, OneDrive... Then once: sudo -u farm -H ~farm/.local/bin/rclone config
# It makes the `farm` user (no password, no sudo beyond starting and stopping its own services), the folders under
# /srv/farmstories, a Python virtual environment, and the systemd units. It installs no private network and opens
# no ports: that is a separate step (Tailscale, WireGuard...). Safe to run again: it changes only what is missing
# or out of date, and never touches the farm itself.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd /   # the farm user can't read the caller's folder; tools that look for settings in it would fail
R=/srv/farmstories
OWN_PY=0
RCLONE=0
for a in "$@"; do
  case "$a" in
    --own-python) OWN_PY=1 ;;
    --with-rclone) RCLONE=1 ;;
    *) echo "unknown option: $a" >&2; exit 2 ;;
  esac
done

[ "$(id -u)" = 0 ] || { echo "Run as root: sudo bash $0" >&2; exit 1; }
command -v apt-get >/dev/null || { echo "This script is for Debian/Ubuntu. On other systems follow docs/SELF-HOSTING.md by hand." >&2; exit 1; }

if [ "$OWN_PY" = 1 ]; then
  echo "== no system packages (--own-python)"
  for c in rsync curl; do command -v $c >/dev/null || { echo "$c is needed and missing: apt-get install $c" >&2; exit 1; }; done
else
  echo "== packages (Python venv, sqlite3, rsync, socat)"
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3-venv sqlite3 rsync socat >/dev/null
fi

echo "== the farm user"
if ! id farm >/dev/null 2>&1; then
  useradd --system --home-dir "$R/home" --shell /bin/bash farm
fi
passwd -l farm >/dev/null 2>&1 || true   # no password: reached only by SSH keys or Tailscale SSH

echo "== folders"
# This runs as root, again and again, on folders the farm user owns. A folder the farm user swapped for a link
# (home/.ssh -> /root/.ssh) would hand root's files to it, so a link anywhere here stops the script.
for p in "$R" "$R/farm" "$R/engine" "$R/deploy" "$R/home" "$R/restore" "$R/backups" "$R/home/.ssh" "$R/venv" "$R/app" "$R/server.env"; do
  if [ -L "$p" ]; then echo "$p is a link, not a folder or file: remove it (and check who made it), then run this again." >&2; exit 1; fi
done
install -d -o root -g farm -m 750 "$R"       # root's: the farm user can't replace what is in it
install -d -o farm -g farm -m 750 "$R/farm" "$R/engine" "$R/deploy" "$R/home" "$R/restore" "$R/venv" "$R/app"
install -d -o farm -g farm -m 700 "$R/backups"
install -d -o farm -g farm -m 700 "$R/home/.ssh"

echo "== deploy files"
rsync -a --delete --exclude '*.pyc' "$HERE/" "$R/deploy/"
chown -R -h farm:farm "$R/deploy"

echo "== settings"
if [ ! -f "$R/server.env" ]; then
  install -o root -g farm -m 640 "$HERE/server.env.example" "$R/server.env"
  echo "   made $R/server.env from the example: fill in FARM_BACKUP_TO (and FARM_DOOR_TO if wanted)"
fi

KEY="$(sed -n 's/^FARM_BACKUP_KEY=//p' "$R/server.env" | tail -1)"
if [ -n "$KEY" ] && [ ! -e "$KEY" ]; then
  echo "== own-key lock for backups: $KEY"
  sudo -u farm bash -c "umask 077 && python3 -c 'import secrets; print(secrets.token_bytes(32).hex())' > '$KEY'"
  echo "   KEEP A COPY of this key somewhere safe (a password manager): without it no snapshot opens."
  echo "   From the laptop: scripts/farm-server.sh copy-key  (puts it on the clipboard without showing it)"
fi

echo "== Python environment"
if [ ! -x "$R/venv/bin/python" ]; then
  if [ "$OWN_PY" = 1 ]; then
    UV="$R/home/.local/bin/uv"
    if [ ! -x "$UV" ]; then
      sudo -u farm -H bash -c "cd && curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh" >/dev/null
    fi
    # Python itself also lives in the farm user's home (~/.local/share/uv/python)
    (cd "$R/home" && sudo -u farm -H "$UV" venv -q --seed --python 3.12 "$R/venv")
  else
    sudo -u farm python3 -m venv "$R/venv"
  fi
  sudo -u farm "$R/venv/bin/pip" install -q --upgrade pip
fi
# The engine's own packages are installed at the first hand-over (they come with the engine); boto3 is for S3.
sudo -u farm "$R/venv/bin/pip" install -q boto3

if [ "$RCLONE" = 1 ] && [ ! -x "$R/home/.local/bin/rclone" ]; then
  echo "== rclone, into the farm user's home"
  case "$(uname -m)" in x86_64) RA=amd64 ;; aarch64|arm64) RA=arm64 ;; *) RA=arm ;; esac
  sudo -u farm -H bash -c "set -e; d=\$(mktemp -d); cd \$d
    curl -fsSLO https://downloads.rclone.org/rclone-current-linux-$RA.zip
    '$R/venv/bin/python' -m zipfile -e rclone-current-linux-$RA.zip .
    mkdir -p ~/.local/bin && install -m 755 rclone-*-linux-$RA/rclone ~/.local/bin/rclone
    cd / && rm -rf \$d"
  sudo -u farm -H "$R/home/.local/bin/rclone" version | head -1
fi

echo "== systemd units"
for u in farmstories.service farm-door.service farmstories-snapshot.service farmstories-snapshot.timer; do
  install -o root -g root -m 644 "$HERE/systemd/$u" "/etc/systemd/system/$u"
done
install -o root -g root -m 440 "$HERE/systemd/sudoers-farmstories" /etc/sudoers.d/farmstories
visudo -cf /etc/sudoers.d/farmstories >/dev/null
systemctl daemon-reload
systemctl enable farmstories.service farmstories-snapshot.timer >/dev/null
systemctl start farmstories-snapshot.timer
if grep -qE '^FARM_DOOR_TO=.+' "$R/server.env"; then
  systemctl enable farm-door.service >/dev/null
fi

echo
echo "Done. Next (docs/SELF-HOSTING.md):"
echo "  1. Fill in FARM_BACKUP_TO in $R/server.env."
echo "  2. Join the private network and publish 127.0.0.1:\$FARM_PORT on it (tailscale serve, or Caddy)."
echo "  3. From the laptop: scripts/farm-server.sh copy-key (save it), then scripts/farm-server.sh hand"
