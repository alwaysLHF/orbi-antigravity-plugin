#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
PY="$(command -v python3 || command -v python)"
exec "$PY" launcher.py --silent "$@"
