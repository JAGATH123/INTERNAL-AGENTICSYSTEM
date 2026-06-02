#!/bin/bash
# LOF Internal Platform — PostgreSQL Restore
# Usage: bash scripts/restore-db.sh ./backups/lof_backup_20260424_120000.sql.gz
# WARNING: This overwrites the current database.

set -e

source .env

BACKUP_FILE="$1"

if [ -z "$BACKUP_FILE" ]; then
  echo "Usage: bash scripts/restore-db.sh <backup_file.sql.gz>"
  echo "Available backups:"
  ls ./backups/lof_backup_*.sql.gz 2>/dev/null || echo "  No backups found"
  exit 1
fi

echo "WARNING: This will overwrite the current database with ${BACKUP_FILE}"
read -p "Are you sure? (yes/no): " CONFIRM

if [ "$CONFIRM" != "yes" ]; then
  echo "Cancelled."
  exit 0
fi

echo "Restoring from ${BACKUP_FILE}..."

gunzip -c "$BACKUP_FILE" | docker compose exec -T db psql \
  -U "$POSTGRES_USER" \
  "$POSTGRES_DB"

echo "Restore complete."
