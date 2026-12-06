#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ -x "$ROOT_DIR/.venv/bin/python" ]]; then
  exec "$ROOT_DIR/.venv/bin/python" "$ROOT_DIR/inconnect_app.py" "$@"
elif command -v python3 >/dev/null 2>&1; then
  exec python3 "$ROOT_DIR/inconnect_app.py" "$@"
else
  echo "Python 3 não encontrado. Crie a virtualenv (.venv) e instale requirements.txt." >&2
  exit 1
fi
