#!/bin/bash
# End-to-end check of Kibo.app's real window, with no person at the keyboard. It builds the shell with the test-only
# `e2e` feature, runs it in a throwaway HOME and checks what drive.js reports:
#   welcome  — a new Mac: Core installed from this clone, a relative and a non-empty vault folder refused, the
#              vault created, models, the quick check, the interface, an external link sent to the browser;
#   update   — v0.2.0 finds a signed v0.2.1 on a local server, updates itself, relaunches, and the version check
#              reinstalls Core. Needs the updater key in ~/.tauri/kibo-updater.key.
# Usage: app/e2e/run.sh [welcome|update|all]. Models and uv come from your caches (~/.cache), so it downloads little.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/opt/rustup/bin:$PATH"
repo=$(cd .. && pwd)
# The real path: the Tauri updater refuses an app whose path goes through a symlink (/var → /private/var).
work=$(cd "$(mktemp -d "${TMPDIR:-/tmp}/kibo-e2e.XXXX")" && pwd -P)
version=$(jq -r .version src-tauri/tauri.conf.json)
local_updates='"plugins":{"updater":{"endpoints":["http://127.0.0.1:8799/latest.json"],"dangerousInsecureTransportProtocol":true}}'
fail() { echo "FAIL: $*"; exit 1; }
trap 'pkill -f "$work/.*Kibo.app/Contents/MacOS/kibo-app" || true; [ -n "${server:-}" ] && kill "$server" 2>/dev/null; true' EXIT

build() {  # build <dest folder> <extra config> → <dest>/Kibo.app (+ updater files when signing)
  rm -f src-tauri/target/release/bundle/macos/Kibo.app.tar.gz*
  npm run build -- --features e2e --config "{$2}" > "$work/build.log" 2>&1 || { tail -20 "$work/build.log"; fail build; }
  mkdir -p "$1" && ditto src-tauri/target/release/bundle/macos/Kibo.app "$1/Kibo.app"
  cp src-tauri/target/release/bundle/macos/Kibo.app.tar.gz* "$1/" 2>/dev/null || true
}

launch() {  # launch <home> <app> <log> <folders json>
  sed "s|__FOLDERS__|$4|g" e2e/drive.js > "$1/drive.js"
  env -i HOME="$1" PATH=/usr/bin:/bin UV_CACHE_DIR="$HOME/.cache/uv" HF_HOME="$HOME/.cache/huggingface" \
    KIBO_INSTALL_FROM="$repo" KIBO_E2E_JS="$1/drive.js" KIBO_E2E_LOG="$3" \
    "$2/Contents/MacOS/kibo-app" > "$1/app.out" 2>&1 &
}

wait_for() {  # wait_for <log> <regex> <seconds>
  for _ in $(seq 1 "$3"); do grep -qE "$2" "$1" 2>/dev/null && return 0; grep -q " failed " "$1" 2>/dev/null && break; sleep 1; done
  cat "$1"; fail "no «$2» in $1"
}

stop_app() {  # SIGTERM, as a crash or a logout would: its kibo serve must go too
  pkill -f "$1/Contents/MacOS/kibo-app" || true
  for _ in $(seq 1 10); do pgrep -f "$2/.local/bin/kibo serve" > /dev/null || return 0; sleep 1; done
  fail "kibo serve outlived the app"
}

welcome() {
  local home="$work/welcome" log="$work/welcome.log"
  mkdir -p "$home/full" && echo hola > "$home/full/note.md"
  build "$work/A" "$local_updates"
  launch "$home" "$work/A/Kibo.app" "$log" "[\"kibo-vault\", \"$home/full\", \"~/kibo-vault\"]"
  wait_for "$log" "^e2e [0-9]+ still 127\.0\.0\.1" 900
  grep -q "welcome-error Escribe la ruta completa" "$log" || fail "relative folder not refused"
  grep -q "welcome-error .*no está vacía" "$log" || fail "non-empty folder not refused"
  [ -f "$home/kibo-vault/AGENTS.md" ] || fail "vault not created"
  grep -q "^option+space registered: true" "$log" || fail "Option+Space not registered"
  grep -q "^open https://github.com/GustavoD1/kibo$" "$log" || fail "link not sent to the browser"
  stop_app "$work/A/Kibo.app" "$home"
  echo "ok welcome"
}

update() {
  local home="$work/update" log="$work/update.log"
  [ -f "$HOME/.tauri/kibo-updater.key" ] || fail "no ~/.tauri/kibo-updater.key"
  export TAURI_SIGNING_PRIVATE_KEY="$(cat "$HOME/.tauri/kibo-updater.key")" TAURI_SIGNING_PRIVATE_KEY_PASSWORD=""
  local next="${version%.*}.$(( ${version##*.} + 1 ))"
  [ -d "$work/A" ] || build "$work/A" "$local_updates"
  build "$work/B" "\"version\":\"$next\",\"bundle\":{\"createUpdaterArtifacts\":true},$local_updates"
  jq -n --arg v "$next" --rawfile sig "$work/B/Kibo.app.tar.gz.sig" \
    '{version: $v, pub_date: "2026-01-01T00:00:00Z", platforms: {"darwin-aarch64": {signature: ($sig | rtrimstr("\n")), url: "http://127.0.0.1:8799/Kibo.app.tar.gz"}}}' \
    > "$work/B/latest.json"
  (cd "$work/B" && exec python3 -I -m http.server 8799 --bind 127.0.0.1 > /dev/null 2>&1) &
  server=$!
  # A user who already has Core and a vault, and the app at $version in a folder of their own.
  mkdir -p "$home/apps" && ditto "$work/A/Kibo.app" "$home/apps/Kibo.app"
  env -i HOME="$home" PATH=/usr/bin:/bin UV_CACHE_DIR="$HOME/.cache/uv" "$(command -v uv)" tool install -q --python 3.13 "$repo" > /dev/null
  env -i HOME="$home" PATH="$home/.local/bin:/usr/bin:/bin" "$home/.local/bin/kibo" init "$home/kibo-vault" > /dev/null
  launch "$home" "$home/apps/Kibo.app" "$log" '["~/unused"]'
  # The relaunch can beat drive.js's note of «Actualizar»: the proof is the offer the relaunched app makes.
  wait_for "$log" "yes Kibo Core está en la versión $version y la app en la $next" 180
  wait_for "$log" "^e2e [0-9]+ interface 127\.0\.0\.1" 300
  [ "$(plutil -extract CFBundleShortVersionString raw "$home/apps/Kibo.app/Contents/Info.plist")" = "$next" ] \
    || fail "bundle not updated"
  kill "$server"
  stop_app "$home/apps/Kibo.app" "$home"
  echo "ok update ($version → $next)"
}

case "${1:-all}" in
  welcome) welcome ;;
  update) update ;;
  all) welcome; update ;;
  *) echo "usage: $0 [welcome|update|all]"; exit 2 ;;
esac
echo "logs in $work"
