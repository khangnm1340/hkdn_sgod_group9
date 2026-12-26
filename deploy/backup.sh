#!/usr/bin/env bash
# Back up the database and the image/ZIP storage. Keeps the last 7 days.
# Run from the repo root:  bash deploy/backup.sh
# Daily at 03:00 (crontab -e):  0 3 * * * cd $HOME/hkdn_sgod_group9 && bash deploy/backup.sh >> $HOME/backups/backup.log 2>&1
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a

DEST="${BACKUP_DIR:-$HOME/backups}"
STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$DEST"

docker compose -f compose.prod.yaml exec -T db \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" | gzip > "$DEST/db-$STAMP.sql.gz"

docker compose -f compose.prod.yaml exec -T backend \
  tar -czf - -C /data storage > "$DEST/storage-$STAMP.tar.gz"

find "$DEST" -name 'db-*.sql.gz' -mtime +7 -delete
find "$DEST" -name 'storage-*.tar.gz' -mtime +7 -delete
echo "Backup OK: $DEST/db-$STAMP.sql.gz, $DEST/storage-$STAMP.tar.gz"
