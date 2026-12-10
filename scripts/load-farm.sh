#!/usr/bin/env bash
# Load a farm file into the desktop app (dev mode).
# Usage: scripts/load-farm.sh path/to/farm.gpkg
# Writes app/public/farm/ (git-ignored): GeoJSON, plantings.json and a link to the photos.
set -euo pipefail
FARM="${1:?usage: load-farm.sh path/to/farm.gpkg}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/app/public/farm"
rm -rf "$OUT" && mkdir -p "$OUT"
(cd "$ROOT/engine" && python3 -m farmstories export "$FARM" "$OUT")
MEDIA="${FARM%.gpkg}.media"
if [ -d "$MEDIA" ]; then ln -s "$(cd "$MEDIA" && pwd)" "$OUT/$(basename "$MEDIA")"; fi
echo "Loaded $(basename "$FARM") into app/public/farm"
