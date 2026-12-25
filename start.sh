#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"
RUNTIME_DIR="$ROOT_DIR/.runtime"
API_PID_FILE="$RUNTIME_DIR/api.pid"
WEB_PID_FILE="$RUNTIME_DIR/web.pid"
API_LOG="$RUNTIME_DIR/api.log"
WEB_LOG="$RUNTIME_DIR/web.log"
API_MARKER="orbit-api-service"
WEB_MARKER="orbit-web-service"
STARTUP_COMPLETE=0
API_STARTED=0
WEB_STARTED=0
API_PID=""
WEB_PID=""

process_is_owned() {
  local pid="$1" marker="$2" pgid args
  [[ "$pid" =~ ^[0-9]+$ ]] || return 1
  pgid="$(ps -p "$pid" -o pgid= 2>/dev/null | tr -d '[:space:]')" || return 1
  [[ "$pgid" == "$pid" ]] || return 1
  args="$(ps -p "$pid" -o args= 2>/dev/null)" || return 1
  [[ "$args" == *"$marker"* ]]
}

terminate_owned_group() {
  local pid="$1" marker="$2" pid_file="$3" attempt
  if process_is_owned "$pid" "$marker"; then
    kill -TERM -- "-$pid" 2>/dev/null || true
    for ((attempt = 0; attempt < 10; attempt++)); do
      kill -0 -- "-$pid" 2>/dev/null || break
      sleep 1
    done
    if kill -0 -- "-$pid" 2>/dev/null; then
      kill -KILL -- "-$pid" 2>/dev/null || true
    fi
  fi
  rm -f -- "$pid_file"
}

cleanup_on_exit() {
  local result=$?
  if (( result != 0 && STARTUP_COMPLETE == 0 )); then
    if (( API_STARTED == 1 )); then
      terminate_owned_group "$API_PID" "$API_MARKER" "$API_PID_FILE"
    fi
    if (( WEB_STARTED == 1 )); then
      terminate_owned_group "$WEB_PID" "$WEB_MARKER" "$WEB_PID_FILE"
    fi
  fi
}
trap cleanup_on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

fail() {
  printf 'start.sh: %s\n' "$*" >&2
  exit 1
}

[[ -f "$ROOT_DIR/.env" ]] || fail "Copy .env.example to .env and configure it first."
set -a
. "$ROOT_DIR/.env"
set +a

PYTHON_BIN="${PYTHON_BIN:-python3}"
API_HOST="${API_HOST:-127.0.0.1}"
API_PORT="${API_PORT:-8000}"
FRONTEND_ORIGIN="${FRONTEND_ORIGIN:-http://localhost:3000}"
NEXT_PUBLIC_API_URL="${NEXT_PUBLIC_API_URL:-http://localhost:${API_PORT}}"
export FRONTEND_ORIGIN NEXT_PUBLIC_API_URL
API_URL="http://${API_HOST}:${API_PORT}"
WEB_URL="http://127.0.0.1:3000"

[[ -n "${DATABASE_URL:-}" ]] || fail "DATABASE_URL is missing in .env."
[[ -n "${JWT_SECRET:-}" && ${#JWT_SECRET} -ge 32 ]] || fail "JWT_SECRET must be at least 32 characters."
[[ "$API_HOST" == "127.0.0.1" || "$API_HOST" == "localhost" ]] || fail "API_HOST must be loopback-only."
[[ "$API_PORT" =~ ^[0-9]+$ ]] && (( API_PORT > 0 && API_PORT < 65536 )) || fail "API_PORT must be between 1 and 65535."

for tool in "$PYTHON_BIN" npm setsid ps curl tr tail; do
  command -v "$tool" >/dev/null 2>&1 || fail "Required executable not found: $tool"
done
[[ -x "$ROOT_DIR/frontend/node_modules/.bin/next" ]] || fail "Next.js is not installed in frontend/node_modules; install frontend dependencies first."
"$PYTHON_BIN" -c 'import fastapi, jwt, psycopg, argon2' \
  || fail "Required Python dependencies are unavailable to $PYTHON_BIN."
"$PYTHON_BIN" -c 'import os, psycopg; c=psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=4); c.execute("SELECT id FROM users LIMIT 0"); c.close()' \
  || fail "PostgreSQL connection/schema check failed; verify DATABASE_URL and apply backend/schema.sql."

mkdir -p -- "$RUNTIME_DIR"
API_RUNNING=0
WEB_RUNNING=0
if [[ -f "$API_PID_FILE" ]]; then
  read -r API_PID < "$API_PID_FILE" || API_PID=""
  if process_is_owned "$API_PID" "$API_MARKER"; then API_RUNNING=1; else rm -f -- "$API_PID_FILE"; fi
fi
if [[ -f "$WEB_PID_FILE" ]]; then
  read -r WEB_PID < "$WEB_PID_FILE" || WEB_PID=""
  if process_is_owned "$WEB_PID" "$WEB_MARKER"; then WEB_RUNNING=1; else rm -f -- "$WEB_PID_FILE"; fi
fi

"$PYTHON_BIN" - "$API_HOST" "$API_PORT" "$API_RUNNING" "127.0.0.1" "3000" "$WEB_RUNNING" <<'PY'
import socket
import sys

for host, port, running in (
    (sys.argv[1], int(sys.argv[2]), sys.argv[3] == "1"),
    (sys.argv[4], int(sys.argv[5]), sys.argv[6] == "1"),
):
    if running:
        continue
    sock = socket.socket()
    try:
        sock.bind((host, port))
    except OSError:
        print(f"Cannot start: {host}:{port} is already in use.", file=sys.stderr)
        raise SystemExit(1)
    finally:
        sock.close()
PY

if (( API_RUNNING == 0 )); then
  setsid bash -c '"$@" & child=$!; wait "$child"' "$API_MARKER" \
    "$PYTHON_BIN" -m uvicorn backend.main:app --host "$API_HOST" --port "$API_PORT" \
    >"$API_LOG" 2>&1 </dev/null &
  API_PID=$!
  printf '%s\n' "$API_PID" > "$API_PID_FILE"
  API_STARTED=1
fi

if (( WEB_RUNNING == 0 )); then
  setsid bash -c '"$@" & child=$!; wait "$child"' "$WEB_MARKER" \
    npm --prefix "$ROOT_DIR/frontend" run dev \
    >"$WEB_LOG" 2>&1 </dev/null &
  WEB_PID=$!
  printf '%s\n' "$WEB_PID" > "$WEB_PID_FILE"
  WEB_STARTED=1
fi

wait_ready() {
  local name="$1" marker="$2" pid="$3" url="$4" log="$5" attempt
  for ((attempt = 0; attempt < 30; attempt++)); do
    if curl --fail --silent --max-time 2 "$url" >/dev/null 2>&1; then
      printf '%s is ready at %s\n' "$name" "$url"
      return 0
    fi
    if ! process_is_owned "$pid" "$marker"; then
      printf '%s exited before becoming ready. Recent log output:\n' "$name" >&2
      tail -n 40 "$log" >&2 || true
      return 1
    fi
    sleep 1
  done
  printf '%s did not become ready at %s. Recent log output:\n' "$name" "$url" >&2
  tail -n 40 "$log" >&2 || true
  return 1
}

if (( API_RUNNING == 0 )); then
  wait_ready "API" "$API_MARKER" "$API_PID" "$API_URL/health" "$API_LOG" || exit 1
else
  curl --fail --silent --max-time 2 "$API_URL/health" >/dev/null || fail "Recorded API process is not responding."
  printf 'API is already running at %s\n' "$API_URL"
fi
if (( WEB_RUNNING == 0 )); then
  wait_ready "Next.js" "$WEB_MARKER" "$WEB_PID" "$WEB_URL" "$WEB_LOG" || exit 1
else
  curl --fail --silent --max-time 2 "$WEB_URL" >/dev/null || fail "Recorded Next.js process is not responding."
  printf 'Next.js is already running at %s\n' "$WEB_URL"
fi

STARTUP_COMPLETE=1
printf 'Both services are running. Logs: %s\n' "$RUNTIME_DIR"
