#!/usr/bin/env bash
# One take of the screencast (V1): a fresh clone of this repo, the review server on a free localhost port, and
# record.mjs walking beats.json. Then `node render.mjs <take-dir> <out-dir>` cuts it.
#
# Usage: take.sh <work-dir>
#   PORT    the review server's port (default 8784; refused if anything listens there)
#   FONTS   a folder with fira-sans-400-latin.woff2, fira-sans-500-latin.woff2 and ibm-plex-mono-400-latin.woff2
#           (both families are SIL OFL, from Google Fonts); default <work-dir>/fonts
#   PW_DIR  a folder with playwright installed (default <work-dir>/node; installed there on first use)
#
# The take uses the demo set only (demo/heather/, the default config). The clone, its out/ and the take stay in <work-dir>.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../../.." && pwd)"
WORK="$(mkdir -p "${1:?work dir}" && cd "$1" && pwd)"
PORT="${PORT:-8784}"
export FONTS="${FONTS:-$WORK/fonts}" PW_DIR="${PW_DIR:-$WORK/node}"

if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then echo "take: port $PORT is in use, pick another (PORT=...)"; exit 2; fi
[ -d "$PW_DIR/node_modules/playwright" ] || npm install --silent --prefix "$PW_DIR" playwright@1.60.0

export CLONE="$WORK/clone" TAKE_DIR="$WORK/take" PORT
rm -rf "$CLONE" "$TAKE_DIR"
git clone -q "$REPO" "$CLONE"
# The review server's config: the demo's own, on this port. The demo command on screen reads the demo's config as is.
{ cat "$CLONE/demo/heather/photocuration.toml"; printf '\n[review]\nhost = "127.0.0.1"\nport = %s\n' "$PORT"; } > "$CLONE/demo/heather/video.toml"

# The review server serves out/, which the demo beat writes on camera; it needs out/galleries/ to start. So it waits
# in the background for the demo's report.json, then starts in the clone on this port.
(
  cd "$CLONE"
  for _ in $(seq 1 1800); do [ -f out/report.json ] && break; sleep 0.2; done
  [ -f out/report.json ] || { echo "take: the demo never finished"; exit 1; }
  exec python3 -m photocuration review --no-open --config demo/heather/video.toml
) &
SERVER=$!
trap 'kill $SERVER 2>/dev/null || true' EXIT

node "$HERE/record.mjs"
rm -rf "$TAKE_DIR/raw"
(cd "$TAKE_DIR" && shasum -a 256 take.webm events.json terminal.log > MANIFEST.sha256)
echo "take: done, $TAKE_DIR"
