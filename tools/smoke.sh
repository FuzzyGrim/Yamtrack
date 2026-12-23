#!/bin/sh
# Crawl an image against a throwaway copy of a SQLite database.
# Usage: tools/smoke.sh IMAGE DB_FILE USERNAME
set -eu
image=$1 db=$2 user=$3
here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
net=ml-smoke-$$
cleanup() {
  docker rm -f "$net-redis" >/dev/null 2>&1 || true
  docker network rm "$net" >/dev/null 2>&1 || true
  rm -rf "$tmp"
}
trap cleanup EXIT
python3 -c 'import sqlite3,sys;s=sqlite3.connect(sys.argv[1]);d=sqlite3.connect(sys.argv[2]);s.backup(d)' "$db" "$tmp/db.sqlite3"
docker network create "$net" >/dev/null
docker run -d --name "$net-redis" --network "$net" redis:8-alpine >/dev/null
docker run --rm --network "$net" -e SECRET=smoke -e REDIS_URL="redis://$net-redis:6379" \
  -v "$tmp:/medialedger/db" -v "$here/smoke_crawl.py:/tmp/smoke_crawl.py:ro" \
  -w /medialedger --entrypoint sh "$image" \
  -c "python manage.py migrate --noinput >/dev/null && python /tmp/smoke_crawl.py $user"
