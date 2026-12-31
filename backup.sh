#!/usr/bin/env bash
# Backs up and restores everything the class makes: the Postgres database and every notebook home.
#   ./backup.sh                       back up now, then delete the backups older than 30 days
#   ./backup.sh list                  the backups there are, and the space they take
#   ./backup.sh restore               go back to the newest backup (stop the site first)
#   ./backup.sh restore 2026-12-18    ... to the last one of that day; a full name from the list works too
#   ./backup.sh schedule              back up every night at 11 pm, the server's time (a line in your crontab)
#
# Backups go to ~/cyberai-backups and are of the dev.sh platform. Another folder (a second disk, say),
# or the Docker stack:
#   BACKUP_DIR=/mnt/disk2/cyberai COMPOSE_FILE=deploy/docker-compose.yml ./backup.sh schedule
#
# Not saved: ~/.local and ~/.cache of the homes (packages installed with pip, which can be gigabytes),
# deploy/.env (secrets), and JupyterHub's own list of users (the platform makes it again).
set -euo pipefail
umask 077                                  # backups hold grades, solutions and password hashes: this user only
PATH="$PATH:/usr/local/bin:/snap/bin"      # cron starts with a short PATH

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE_FILE="${COMPOSE_FILE:-$ROOT_DIR/deploy/docker-compose.dev.yml}"
COMPOSE_FILE="$(cd "$(dirname "$COMPOSE_FILE")" && pwd)/$(basename "$COMPOSE_FILE")"
BACKUP_DIR="${BACKUP_DIR:-$HOME/cyberai-backups}"
mkdir -p "$BACKUP_DIR"
BACKUP_DIR="$(cd "$BACKUP_DIR" && pwd)"
HOMES="${HOMES:-jupyterhub-user-}"         # how the volumes of notebook homes start; only the tests change it
IMAGE=postgres:16                          # also runs tar for the homes: it is always on the server already
PARTIAL="$BACKUP_DIR/.partial-$$"
NAMES='20??-??-??_??-??-??*'               # only folders named like this are backups: listed, restored, deleted

fail() { echo "FAILED: $*" >&2; exit 1; }
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
sql() { compose exec -T db psql -U platform -v ON_ERROR_STOP=1 -qtA "$@" </dev/null; }
users_table() { sql -d platform -c "SELECT to_regclass('public.users')"; }    # empty on a new server
db_running() { compose ps --services --status running | grep -x db >/dev/null; }
site_running() { compose ps --services --status running | grep -vx -e db -e '' >/dev/null; }    # '': it prints a blank line for none

confirm() {
  local answer=""
  read -r -p "$1 Type yes to go on: " answer || true
  [ "$answer" = yes ] || { echo "Nothing was restored."; exit 1; }
}

STARTED_DB=""
cleanup() {
  rm -rf "$PARTIAL"
  if [ -n "$STARTED_DB" ] && ! site_running; then compose stop db >/dev/null 2>&1 || true; fi
}
trap cleanup EXIT

# Postgres is down whenever dev.sh is: start it alone, and cleanup stops it again.
start_db() {
  if ! db_running; then
    STARTED_DB=1
    compose up -d db
  fi
  for _ in $(seq 60); do
    # Over TCP: the first start on a new server has a temporary Postgres that only answers on its socket.
    if compose exec -T db pg_isready -q -h 127.0.0.1 -U platform -d platform </dev/null; then return; fi
    sleep 1
  done
  fail "Postgres did not start (docker compose -f $COMPOSE_FILE logs db)."
}

# $1: "-before-restore" for the copy a restore makes first. That one deletes nothing: the backup being
# restored may itself be 30 days old.
backup() {
  local label="${1:-}" name volume
  name="$(date +%Y-%m-%d_%H-%M-%S)$label"
  echo "==> Backup $name"
  # shortcut: every night is a full copy; keep only changed homes when 30 of them no longer fit the disk.
  [ "$(df -Pk "$BACKUP_DIR" | awk 'NR == 2 { print $4 }')" -gt 5242880 ] \
    || fail "less than 5 GB free at $BACKUP_DIR. A full disk would stop the site too."
  start_db
  [ -n "$(users_table)" ] || fail "the database has no platform tables: there is nothing to back up."

  mkdir -p "$PARTIAL/homes"
  compose exec -T db pg_dump -U platform -Fc platform </dev/null > "$PARTIAL/database.dump"
  compose exec -T db pg_restore --list < "$PARTIAL/database.dump" | grep "TABLE DATA public users" >/dev/null \
    || fail "the copy of the database cannot be read back."

  for volume in $(docker volume ls -q | grep "^$HOMES" || true); do
    # tar ends with 1 when a student saved a file while it was being read: the rest is complete.
    docker run --rm --network none -v "$volume:/home:ro" --entrypoint tar "$IMAGE" \
      czf - --exclude=./.local --exclude=./.cache -C /home . > "$PARTIAL/homes/$volume.tar.gz" || [ $? -eq 1 ]
    gzip -t "$PARTIAL/homes/$volume.tar.gz"
  done

  mv "$PARTIAL" "$BACKUP_DIR/$name"        # only a complete backup ever gets a name
  echo "    Saved in $BACKUP_DIR/$name ($(du -sh "$BACKUP_DIR/$name" | cut -f1))"
  # Only after a good backup, so that nights that fail never use up the good ones. 43200 minutes = 30 days.
  if [ -z "$label" ]; then
    find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -mmin +43200 \
      \( -name "$NAMES" -o -name '.partial-*' \) -exec rm -rf {} +
  fi
}

list() {
  (cd "$BACKUP_DIR" && du -sh $NAMES 2>/dev/null) || echo "No backups yet."
  echo "In $BACKUP_DIR, $(df -h "$BACKUP_DIR" | awk 'NR == 2 { print $4 }') free on that disk."
}

find_backup() {   # $1: a full name, a day, or nothing for the newest
  if [ -n "$1" ] && [ -d "$BACKUP_DIR/$1" ]; then echo "$1"; return; fi
  (cd "$BACKUP_DIR" && ls -d $NAMES 2>/dev/null) | grep "^$1" | grep -v before-restore | tail -n 1
}

restore() {
  local name from has_data archive volume servers
  name="$(find_backup "${1:-}")" || fail "no such backup. See: ./backup.sh list"
  from="$BACKUP_DIR/$name"
  if site_running; then
    fail "the site is running. Stop it first: Ctrl+C in dev.sh's terminal, or: docker compose -f $COMPOSE_FILE stop"
  fi
  echo "This puts the platform back to $name: accounts, lessons, assignments, submissions, grades and notebooks."
  echo "What was done on the site after that is undone (a copy of it is saved first)."
  confirm "Restore $name?"

  start_db
  has_data="$(users_table)"                # on its own line: an error here stops the restore
  if [ -n "$has_data" ]; then
    # A process of its own, so that any error in it counts.
    COMPOSE_FILE="$COMPOSE_FILE" BACKUP_DIR="$BACKUP_DIR" "$ROOT_DIR/backup.sh" backup -before-restore </dev/null \
      || confirm "The current state could NOT be saved, and restoring replaces it for good."
  fi

  echo "==> Restoring the database"
  # Into a new database that takes the old one's place once it is complete: a restore that fails
  # changes nothing, and tables newer than the backup do not stay behind to break the migrations.
  sql -d postgres -c "SET client_min_messages = warning" -c "DROP DATABASE IF EXISTS platform_restore" \
    -c "DROP DATABASE IF EXISTS platform_old" -c "CREATE DATABASE platform_restore TEMPLATE template0"
  compose exec -T db pg_restore -U platform --exit-on-error -d platform_restore < "$from/database.dump" \
    || fail "this backup could not be read. Nothing was changed: try another one."
  sql -d postgres -c "ALTER DATABASE platform RENAME TO platform_old; ALTER DATABASE platform_restore RENAME TO platform" \
    || fail "something still uses the database (the backend, or a psql window). Nothing was changed: close it and try again."
  sql -d postgres -c "DROP DATABASE platform_old"

  echo "==> Restoring the notebooks"
  for archive in "$from"/homes/*.tar.gz; do
    [ -e "$archive" ] || continue          # a backup without any homes
    volume="$(basename "$archive" .tar.gz)"
    servers="$(docker ps -q --filter "volume=$volume")"
    [ -z "$servers" ] || docker stop $servers >/dev/null    # an open notebook would save over the restored one
    docker run --rm -i --network none -v "$volume:/restore" --entrypoint tar "$IMAGE" xzf - -C /restore < "$archive"
  done

  echo "==> Restored $name. Now start the site:"
  case "$COMPOSE_FILE" in
    *docker-compose.dev.yml) echo "    ./dev.sh --lan" ;;
    *) echo "    docker compose -f '$COMPOSE_FILE' up -d"
       echo "    docker compose -f '$COMPOSE_FILE' exec backend alembic -c ../sql/alembic.ini upgrade head" ;;
  esac
}

schedule() {
  local line="0 23 * * * COMPOSE_FILE='$COMPOSE_FILE' BACKUP_DIR='$BACKUP_DIR' '$ROOT_DIR/backup.sh' >> '$BACKUP_DIR/backup.log' 2>&1"
  { crontab -l 2>/dev/null | grep -vF "'$ROOT_DIR/backup.sh'" || true; echo "$line"; } | crontab -
  echo "Every night at 23:00 $(date +%Z) (it is $(date +%H:%M) on this computer now) a backup goes to $BACKUP_DIR,"
  echo "and those older than 30 days are deleted. What each night did: $BACKUP_DIR/backup.log"
  echo "To stop it: crontab -e, and delete the line with backup.sh."
}

case "${1:-backup}" in
  backup) backup "${2:-}" ;;
  list) list ;;
  restore) restore "${2:-}" ;;
  schedule) schedule ;;
  *) sed -n '2,11p' "${BASH_SOURCE[0]}"; exit 1 ;;
esac
