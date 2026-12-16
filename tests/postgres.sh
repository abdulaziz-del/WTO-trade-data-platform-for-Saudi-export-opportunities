#!/bin/sh
set -eu
# Restrict to a local Unix socket and randomly named new databases.
case "${PGHOST:-}" in /*) ;; *) echo "Set PGHOST to an isolated local socket directory"; exit 1;; esac
unset PGSERVICE PGHOSTADDR
export WTO_TEST_DB="wto_test_$(python -c 'import secrets;print(secrets.token_hex(8))')"
export PGDATABASE="$WTO_TEST_DB"
export DATABASE_URL="dbname=$PGDATABASE"
export PYTHONDONTWRITEBYTECODE=1
createdb "$PGDATABASE"
python -m unittest discover -s tests -v
restore="${PGDATABASE}_restore"
createdb "$restore"
dump=$(mktemp)
pg_dump -Fc -f "$dump"
pg_restore --exit-on-error -d "$restore" "$dump"
verify="SELECT md5(string_agg(checksum || payload::text, ',' ORDER BY run_id,identity_key)) FROM trade.members JOIN trade.versions USING(source,identity_key,checksum)"
expected=$(psql -Atc "$verify")
test -n "$expected"
test "$expected" = "$(psql -d "$restore" -Atc "$verify")"
echo "Restored snapshot membership and payloads match"
if [ -n "${BROWSER_PYTHON:-}" ]; then
  export DATABASE_URL="dbname=$restore" PORT="${PORT:-31592}"
  unset WTO_API_KEY CLAUDE_API_KEY OPERATOR_TOKEN ENABLE_WTO_TARIFFS ENABLE_WTO_SERIES
  python -c 'import os, socket; socket.socket().bind(("127.0.0.1", int(os.environ["PORT"])))'
  gunicorn app:app --bind "127.0.0.1:$PORT" --workers 1 --config gunicorn.conf.py &
  pid=$!
  trap 'kill "$pid" 2>/dev/null || true; wait "$pid" || true' EXIT
  curl -fsS --retry 5 --retry-connrefused "http://127.0.0.1:$PORT/api/health"
  kill -0 "$pid"
  "$BROWSER_PYTHON" tests/restored_browser.py
fi
