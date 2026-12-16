#!/bin/sh
set -eu
export PORT="${PORT:-31591}" PYTHONDONTWRITEBYTECODE=1
unset DATABASE_URL WTO_API_KEY CLAUDE_API_KEY OPERATOR_TOKEN ENABLE_WTO_TARIFFS
python -c 'import os, socket; socket.socket().bind(("127.0.0.1", int(os.environ["PORT"])))'
gunicorn app:app --bind "127.0.0.1:$PORT" --workers 1 --timeout 120 --config gunicorn.conf.py &
pid=$!
trap 'kill "$pid" 2>/dev/null || true; wait "$pid" || true' EXIT
curl -fsS --retry 5 --retry-connrefused "http://127.0.0.1:$PORT/api/health"
kill -0 "$pid"
"${BROWSER_PYTHON:-python}" tests/browser.py
