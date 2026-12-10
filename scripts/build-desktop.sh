#!/usr/bin/env bash
# Build the desktop app. Extra arguments go to `tauri build` (for example `--bundles app`).
# On a Mac that has a code-signing certificate named "Farm Stories local signing" (or the name in
# FARM_STORIES_SIGNING), the app is signed with it. macOS then keeps the app's folder permissions from one build
# to the next; an ad-hoc signature changes with every build, so macOS would ask again. Without the certificate,
# or when APPLE_SIGNING_IDENTITY is already set, Tauri signs as it always does.
set -euo pipefail
cd "$(dirname "$0")/../app"
NAME="${FARM_STORIES_SIGNING:-Farm Stories local signing}"
if [ "$(uname)" = Darwin ] && [ -z "${APPLE_SIGNING_IDENTITY:-}" ] \
   && security find-identity -p codesigning 2>/dev/null | grep -qF "\"$NAME\""; then
  export APPLE_SIGNING_IDENTITY="$NAME"
  echo "Signing with \"$NAME\""
fi
exec npx tauri build "$@"
