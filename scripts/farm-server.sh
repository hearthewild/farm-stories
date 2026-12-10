#!/usr/bin/env bash
# Move the farm between this computer (its home) and a server (docs/SELF-HOSTING.md), one writer at a time.
#
#   farm-server.sh hand      before closing the laptop: a clean copy of the farm, its new photos and papers (never
#                            the vault) and this engine go to the server; the server starts serving; a snapshot is
#                            kept; the farm file here is renamed <farm>.gpkg.on-server so nothing here can open it
#   farm-server.sh back      the server stops (a last snapshot), the farm and new photos come home into a temporary
#                            file, it is checked, the old copy goes to "Old copies", and only then is it switched in
#   farm-server.sh status    who holds the farm, the server's services, the last snapshot
#   farm-server.sh restore [NAME|latest]   a snapshot comes back as "Restored farm DATE.gpkg" beside the farm: it
#                            never overwrites; open it to look, switch by hand
#   farm-server.sh snapshot  a snapshot now (while the server holds the farm)
#   farm-server.sh copy-key  put the server's backup key on the clipboard (not shown) for a password manager
#
# Settings: ~/.config/farmstories/server.env (or FARMSTORIES_SERVER_ENV), plain bash, for example:
#   FARM="$HOME/Documents/Farm Stories/farm.gpkg"
#   FARM_SERVER=farm@farm-server          # ssh target (Tailscale SSH or ordinary SSH keys)
#   FARM_REMOTE=/srv/farmstories
#   FARM_URL=https://farm-server.example.ts.net   # only shown, for the phone and the browser
#   FARM_DOOR=1                           # the server passes requests to this laptop while it holds the farm
#   PYTHON=python3                        # any Python 3.10+
#   FARM_VAULT_COPY=1                     # also copy the vault's locked files to the server (it never opens them)
#   FARM_BWLIMIT=500                      # KB/s for transfers, so a big first upload leaves room on the home
#                                         # line for other things (a streaming microphone, video calls)
# Docker or other setups replace the start/stop commands (run on the server):
#   FARM_START="sudo systemctl start farmstories.service"   FARM_STOP="sudo systemctl stop farmstories.service"
#   FARM_SNAP="sudo systemctl start farmstories-snapshot.service"
set -euo pipefail

CONF="${FARMSTORIES_SERVER_ENV:-$HOME/.config/farmstories/server.env}"
[ -f "$CONF" ] || { echo "No settings at $CONF (see the top of $0 and docs/SELF-HOSTING.md)" >&2; exit 1; }
# shellcheck disable=SC1090
. "$CONF"

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENGINE="${ENGINE:-$REPO/engine}"
DEPLOY="$REPO/deploy"
: "${FARM:?FARM is not set in $CONF}" "${FARM_SERVER:?FARM_SERVER is not set in $CONF}"
R="${FARM_REMOTE:-/srv/farmstories}"
PY="${PYTHON:-python3}"
BW=()
if [ -n "${FARM_BWLIMIT:-}" ]; then BW=(--bwlimit="$FARM_BWLIMIT"); fi
FARM_START="${FARM_START:-sudo systemctl start farmstories.service}"
FARM_STOP="${FARM_STOP:-sudo systemctl stop farmstories.service}"
FARM_SNAP="${FARM_SNAP:-sudo systemctl start farmstories-snapshot.service}"
DOOR_START="sudo systemctl start farm-door.service"
DOOR_STOP="sudo systemctl stop farm-door.service"

DIR="$(cd "$(dirname "$FARM")" && pwd)"
BASE="$(basename "$FARM" .gpkg)"
MEDIA="$DIR/$BASE.media"
LOCK="$DIR/$BASE.gpkg.on-server"
NOTE="$DIR/THE FARM IS ON THE SERVER.txt"

say() { printf '\n== %s\n' "$*"; }
die() { printf '\nStopped: %s\n' "$*" >&2; exit 1; }
remote() { ssh -o BatchMode=yes -o ConnectTimeout=20 "$FARM_SERVER" "$@"; }
rpy() { remote "set -a; . $R/server.env; set +a; cd $R/engine && $R/venv/bin/python $*"; }

check_local() {  # a consistent, checked copy of an SQLite file: $1 -> $2
  "$PY" - "$1" "$2" <<'EOF'
import sqlite3, sys
src, dst = sys.argv[1], sys.argv[2]
a = sqlite3.connect(src, timeout=30); b = sqlite3.connect(dst)
a.backup(b); a.close()
b.execute("PRAGMA journal_mode=DELETE")
r = b.execute("PRAGMA integrity_check").fetchone()[0]; b.close()
sys.exit(0 if r == "ok" else "integrity check failed: %s" % r)
EOF
}

check_file() {  # integrity check of a plain (not in use) SQLite file
  "$PY" - "$1" <<'EOF'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1]); r = c.execute("PRAGMA integrity_check").fetchone()[0]; c.close()
sys.exit(0 if r == "ok" else "integrity check failed: %s" % r)
EOF
}

set_meta() {  # note in a (closed) farm file where it went, for the desktop's "Where is my farm": $1 file, then key=value...
  "$PY" - "$@" <<'PYEOF'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
c.executemany("INSERT OR REPLACE INTO farm_meta (key, value) VALUES (?, ?)", [a.split("=", 1) for a in sys.argv[2:]])
c.commit(); c.close()
PYEOF
}

in_use() { command -v lsof >/dev/null && lsof -t -- "$FARM" >/dev/null 2>&1; }

wait_ready() {
  local port; port="$(remote "sed -n 's/^FARM_PORT=//p' $R/server.env" | tail -1)"
  for _ in $(seq 1 45); do
    if remote "curl -fsS -m 3 http://127.0.0.1:${port:-8788}/sync/hello >/dev/null"; then return 0; fi
    sleep 2
  done
  return 1
}

cmd_hand() {
  [ -e "$LOCK" ] && die "the farm is already on the server ($LOCK is here). Run: $0 back"
  [ -f "$FARM" ] || die "no farm file at $FARM"
  in_use && die "the farm is open on this computer. Quit Farm Stories (or stop 'farmstories serve') and try again."
  [ -s "$FARM-wal" ] && die "the farm wasn't closed cleanly (a -wal file is beside it). Open Farm Stories, quit it, try again."
  remote "test ! -e $R/farm/HELD" || die "the server already holds a farm. Run: $0 back (or check with: $0 status)"

  TMPD="$(mktemp -d)"
  trap 'rm -rf "$TMPD"' EXIT
  say "A clean, checked copy of the farm"
  check_local "$FARM" "$TMPD/farm.gpkg"
  set_meta "$TMPD/farm.gpkg" "handed_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)" "server_url=${FARM_URL:-}"

  say "Locking the farm on this computer while it is away ($BASE.gpkg -> $BASE.gpkg.on-server)"
  mv "$FARM" "$LOCK"
  # anything below fails: undo the lock and leave the server as it was
  trap 'rc=$?; if [ $rc -ne 0 ]; then echo "Undoing: the farm stays here." >&2; mv "$LOCK" "$FARM" 2>/dev/null || true; remote "rm -f $R/farm/HELD $R/farm/farm.gpkg.incoming; $FARM_STOP" >/dev/null 2>&1 || true; fi; rm -rf "$TMPD"' EXIT

  say "The engine and the server tools (the same ones this computer runs)"
  rsync -az ${BW[@]+"${BW[@]}"} --delete --exclude .venv --exclude __pycache__ --exclude '*.pyc' --exclude tests --exclude .dockerignore \
    "$ENGINE/" "$FARM_SERVER:$R/engine/"
  rsync -az --delete --exclude '*.pyc' "$DEPLOY/" "$FARM_SERVER:$R/deploy/"
  remote "cmp -s $R/engine/requirements.txt $R/venv/.engine-requirements.txt || \
    { $R/venv/bin/pip install -q -r $R/engine/requirements.txt && cp $R/engine/requirements.txt $R/venv/.engine-requirements.txt; }"

  if [ -d "$MEDIA" ]; then
    say "New photos and papers"
    rsync -a ${BW[@]+"${BW[@]}"} --partial --exclude '.*' "$MEDIA/" "$FARM_SERVER:$R/farm/farm.media/"
  fi
  VAULT="${FARM%.gpkg}.vault"
  if [ "${FARM_VAULT_COPY:-0}" = 1 ] && [ -d "$VAULT" ]; then
    # Only the locked files: the vault password and the opened vault stay here, and a --remote server refuses to
    # open it. The copy is for backups and for a second copy off this computer.
    say "The vault's locked files (a copy; it opens only on this computer)"
    rsync -a ${BW[@]+"${BW[@]}"} --delete --exclude '.*' "$VAULT/" "$FARM_SERVER:$R/farm/farm.vault/"
  fi

  say "The farm file"
  rsync -a ${BW[@]+"${BW[@]}"} "$TMPD/farm.gpkg" "$FARM_SERVER:$R/farm/farm.gpkg.incoming"
  remote "set -e; cd $R/farm
    $R/venv/bin/python -c \"import sqlite3,sys; r=sqlite3.connect('farm.gpkg.incoming').execute('PRAGMA integrity_check').fetchone()[0]; sys.exit(0 if r=='ok' else r)\"
    if [ -e farm.gpkg ]; then mv -f farm.gpkg farm.gpkg.previous; fi
    rm -f farm.gpkg-wal farm.gpkg-shm
    mv farm.gpkg.incoming farm.gpkg
    $DOOR_STOP >/dev/null 2>&1 || true
    touch HELD
    $FARM_START"
  wait_ready || die "the server's engine didn't answer (look with: ssh $FARM_SERVER journalctl -u farmstories -n 50)"

  say "A snapshot of the farm as it arrived"
  remote "$FARM_SNAP" || echo "   (the snapshot failed: the farm is served, but check backups with: $0 status)" >&2

  printf 'The farm is on the server since %s.\nBring it home with: %s back\nDo not rename %s.gpkg.on-server yourself.\n' \
    "$(date '+%Y-%m-%d %H:%M')" "$0" "$BASE" > "$NOTE"
  trap 'rm -rf "$TMPD"' EXIT
  say "Done. The server holds the farm."
  echo "Phone and browser: ${FARM_URL:-the private address of the server} (same pairing code)."
  echo "Bring it home with: $0 back"
}

cmd_back() {
  [ -e "$LOCK" ] || die "the farm isn't on the server (no $BASE.gpkg.on-server here)"
  [ -e "$FARM" ] && die "a $BASE.gpkg is already here beside the locked one: move one of them away first"
  TMPD="$(mktemp -d "$DIR/.farm-back.XXXXXX")"
  trap 'rm -rf "$TMPD"' EXIT

  say "Stopping the farm on the server (it folds its log into the farm file)"
  remote "$FARM_STOP"
  remote "test ! -s $R/farm/farm.gpkg-wal" || die "the server's farm file still has a log beside it; try again in a minute"

  if remote "test -e $R/farm/HELD"; then
    say "A last snapshot"
    remote "$FARM_SNAP" || echo "   (the snapshot failed; carrying on: the copy below is checked)" >&2
  fi

  say "The farm and new photos come home"
  rsync -a ${BW[@]+"${BW[@]}"} "$FARM_SERVER:$R/farm/farm.gpkg" "$TMPD/farm.gpkg"
  check_file "$TMPD/farm.gpkg"
  set_meta "$TMPD/farm.gpkg" "back_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  if remote "test -d $R/farm/farm.media"; then
    mkdir -p "$MEDIA"
    rsync -a ${BW[@]+"${BW[@]}"} --partial --exclude '.*' "$FARM_SERVER:$R/farm/farm.media/" "$MEDIA/"
  fi

  say "Switching: the copy from before goes to Old copies"
  mkdir -p "$DIR/Old copies"
  mv "$LOCK" "$DIR/Old copies/$BASE.before-server-$(date +%Y%m%d-%H%M).gpkg"
  mv "$TMPD/farm.gpkg" "$FARM"
  rm -f "$NOTE"
  # keep the three newest before-server copies
  ls -1t "$DIR/Old copies/$BASE.before-server-"*.gpkg 2>/dev/null | tail -n +4 | while IFS= read -r f; do rm -f -- "$f"; done

  remote "rm -f $R/farm/HELD"
  if [ "${FARM_DOOR:-0}" = 1 ]; then remote "$DOOR_START" || true; fi
  say "Done. The farm is home. Open Farm Stories."
}

cmd_status() {
  if [ -e "$LOCK" ]; then echo "This computer: the farm is AWAY (on the server)"; else echo "This computer: the farm is HOME"; fi
  remote "cd $R/farm 2>/dev/null && { test -e HELD && echo 'Server: holds the farm' || echo 'Server: does not hold the farm'; }
    printf 'Engine: '; systemctl is-active farmstories.service || true
    printf 'Door to the laptop: '; systemctl is-active farm-door.service || true
    printf 'Snapshot timer: '; systemctl is-active farmstories-snapshot.timer || true
    df -h $R | tail -1 | awk '{print \"Server disk: \" \$5 \" used, \" \$4 \" free\"}'"
  echo "Newest snapshots:"
  rpy "-m farmstories.snapshot list" 2>/dev/null | head -3 || echo "   (none, or no backup store set)"
}

cmd_restore() {
  local name="${1:-latest}" stamp out
  stamp="$(date '+%Y-%m-%d %H%M')"
  out="$DIR/Restored farm $stamp.gpkg"
  [ -e "$out" ] && die "$out already exists"
  say "Fetching snapshot '$name' on the server and checking it"
  remote "rm -f $R/restore/farm.gpkg"
  rpy "-m farmstories.snapshot get '$name' $R/restore/farm.gpkg"
  rsync -a "$FARM_SERVER:$R/restore/farm.gpkg" "$out.part"
  check_file "$out.part"
  mv "$out.part" "$out"
  remote "rm -f $R/restore/farm.gpkg"
  say "Restored into: $out"
  echo "Nothing else changed. Open it in Farm Stories to look; switch to it only if it is the one you want."
}

cmd_snapshot() { remote "test -e $R/farm/HELD" || die "the server doesn't hold the farm"; remote "$FARM_SNAP"; echo "Snapshot made."; }

cmd_copy_key() {
  command -v pbcopy >/dev/null || die "no clipboard tool here (pbcopy); read it on the server instead"
  local k; k="$(remote "sed -n 's/^FARM_BACKUP_KEY=//p' $R/server.env | tail -1")"
  [ -n "$k" ] || die "the server has no FARM_BACKUP_KEY set"
  remote "cat '$k'" | tr -d '\n' | pbcopy
  echo "The backup key is on the clipboard (not shown). Paste it into your password manager now,"
  echo "named 'Farm Stories server backup key'. Without it no snapshot can be opened."
}

case "${1:-}" in
  hand) cmd_hand ;;
  back) cmd_back ;;
  status) cmd_status ;;
  restore) shift; cmd_restore "${1:-latest}" ;;
  snapshot) cmd_snapshot ;;
  copy-key) cmd_copy_key ;;
  *) sed -n '2,25p' "$0"; exit 2 ;;
esac
