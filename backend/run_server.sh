#!/bin/sh
set -eu

# Keep the local launch path aligned with the documented 1000-user capacity
# profile while still allowing deployment-specific overrides.
: "${QIGUA_WORKER_THREADS:=64}"
: "${QIGUA_MAX_INFLIGHT:=1000}"
: "${QIGUA_REQUEST_QUEUE:=2048}"
: "${QIGUA_HISTORY_MODE:=async}"
: "${QIGUA_STONE_REPORT_MODE:=async}"
: "${QIGUA_STONE_REPORT_MAX_TOKENS:=1024}"
export QIGUA_WORKER_THREADS QIGUA_MAX_INFLIGHT QIGUA_REQUEST_QUEUE QIGUA_HISTORY_MODE QIGUA_STONE_REPORT_MODE QIGUA_STONE_REPORT_MAX_TOKENS

# Prefer the project environment because the system Python on some macOS
# setups has an incompatible vendored cryptography build.  QIGUA_PYTHON can
# override it when a deployment has its own managed interpreter.
if [ -n "${QIGUA_PYTHON:-}" ] && [ -x "$QIGUA_PYTHON" ]; then
  exec "$QIGUA_PYTHON" backend/server.py
fi
if [ -x ".stone-venv/bin/python" ]; then
  exec ".stone-venv/bin/python" backend/server.py
fi
exec python3 backend/server.py
