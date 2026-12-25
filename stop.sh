#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
RUNTIME_DIR="$ROOT_DIR/.runtime"

process_is_owned() {
  local pid="$1" marker="$2" pgid args
  [[ "$pid" =~ ^[0-9]+$ ]] || return 1
  pgid="$(ps -p "$pid" -o pgid= 2>/dev/null | tr -d '[:space:]')" || return 1
  [[ "$pgid" == "$pid" ]] || return 1
  args="$(ps -p "$pid" -o args= 2>/dev/null)" || return 1
  [[ "$args" == *"$marker"* ]]
}

stop_service() {
  local name="$1" marker="$2" pid_file="$3" pid attempt
  if [[ ! -f "$pid_file" ]]; then
    printf '%s is not running (no PID file).\n' "$name"
    return
  fi
  read -r pid < "$pid_file" || pid=""
  if ! process_is_owned "$pid" "$marker"; then
    printf 'Removing stale %s PID file without signaling any process.\n' "$name"
    rm -f -- "$pid_file"
    return
  fi
  kill -TERM -- "-$pid" 2>/dev/null || true
  for ((attempt = 0; attempt < 10; attempt++)); do
    kill -0 -- "-$pid" 2>/dev/null || break
    sleep 1
  done
  if kill -0 -- "-$pid" 2>/dev/null; then
    kill -KILL -- "-$pid" 2>/dev/null || true
  fi
  rm -f -- "$pid_file"
  printf 'Stopped %s process group %s.\n' "$name" "$pid"
}

if [[ ! -d "$RUNTIME_DIR" ]]; then
  printf 'No app runtime directory; nothing to stop.\n'
  exit 0
fi
for tool in ps tr; do
  command -v "$tool" >/dev/null 2>&1 || { printf 'stop.sh: %s is required.\n' "$tool" >&2; exit 1; }
done
stop_service "Next.js" "orbit-web-service" "$RUNTIME_DIR/web.pid"
stop_service "API" "orbit-api-service" "$RUNTIME_DIR/api.pid"
