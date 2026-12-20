#!/bin/bash
# A PostgreSQL 16 server of its own for the KST runs: own data folder, own port, socket only.
# Usage: kst_server.sh start | stop | status | env
# The server on port 5432 belongs to another experiment and is never touched.
set -euo pipefail
PGBIN="/opt/homebrew/opt/postgresql@16/bin"
DATA="${KST_PGDATA:-$HOME/research_data/sqlrisk_kst/pg_official}"
SOCK="${KST_PGSOCK:-$DATA}"
PORT="${KST_PGPORT:-5441}"
export LC_ALL="en_US.UTF-8"
[ "$PORT" != "5432" ] || { echo "REFUSED: port 5432"; exit 1; }
case "${1:-}" in
  start)
    if [ ! -f "$DATA/PG_VERSION" ]; then
      "$PGBIN/initdb" -D "$DATA" -U kst --auth=trust --locale=C -E UTF8 > /dev/null
      echo "created $DATA"
    fi
    "$PGBIN/pg_ctl" -D "$DATA" -l "$DATA/server.log" -w \
      -o "-p $PORT -c listen_addresses='' -c unix_socket_directories='$SOCK' -c log_lock_waits=on" start | tail -1
    "$PGBIN/psql" -h "$SOCK" -p "$PORT" -U kst -d postgres -Atc \
      "SELECT 'CREATE DATABASE sqlrisk_kst' WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'sqlrisk_kst')" |
      "$PGBIN/psql" -q -h "$SOCK" -p "$PORT" -U kst -d postgres
    "$PGBIN/psql" -h "$SOCK" -p "$PORT" -U kst -d sqlrisk_kst -Atc \
      "SELECT current_database() || ' on port ' || current_setting('port') || ', ' || split_part(version(), ' on ', 1)"
    ;;
  stop) "$PGBIN/pg_ctl" -D "$DATA" -w -m fast stop ;;
  status) "$PGBIN/pg_ctl" -D "$DATA" status ;;
  env) echo "export PGHOST='$SOCK' PGPORT=$PORT PGUSER=kst" ;;
  *) echo "usage: kst_server.sh start | stop | status | env"; exit 1 ;;
esac
