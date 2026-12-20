#!/bin/bash
# Throwaway PostgreSQL 16 for tests/pg_lock_facts.py (toy statements only).
# Usage: run_pg_lock_facts.sh PYTHON SHORT_SOCKET_DIR
set -eu
export LC_ALL=C
HERE="$(cd "$(dirname "$0")" && pwd)"
BIN=/opt/homebrew/opt/postgresql@16/bin
DATA="$HERE/_pgtmp"
mkdir -p "$2"
test ! -e "$DATA"
"$BIN/initdb" -D "$DATA" -U toy -A trust --locale=C -E UTF8 > "$2/initdb.log"
trap '"$BIN/pg_ctl" -D "$DATA" -m fast stop > /dev/null; rm -r "$DATA"' EXIT
"$BIN/pg_ctl" -D "$DATA" -w -l "$2/log" -o "-k $2 -p 55931 -c listen_addresses=''" start > /dev/null
"$1" -B "$HERE/tests/pg_lock_facts.py" "host=$2 port=55931 dbname=postgres user=toy"
