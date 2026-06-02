#!/bin/bash
# LOF Internal Platform — PostgreSQL Backup
# Usage: bash scripts/backup-db.sh
# Saves a timestamped .sql.gz backup to ./backups/

set -e

source .env

BACKUP_DIR="./backups"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
FILENAME="lof_backup_${TIMESTAMP}.sql.gz"

mkdir -p "$BACKUP_DIR"

echo "Backing up database to ${BACKUP_DIR}/${FILENAME}..."

docker compose exec -T db pg_dump \
  -U "$POSTGRES_USER" \
  "$POSTGRES_DB" | gzip > "${BACKUP_DIR}/${FILENAME}"

echo "Backup complete: ${BACKUP_DIR}/${FILENAME}"

# Keep only last 30 backups
ls -t "${BACKUP_DIR}"/lof_backup_*.sql.gz | tail -n +31 | xargs -r rm
echo "Old backups cleaned up. Total kept: $(ls ${BACKUP_DIR}/lof_backup_*.sql.gz | wc -l)"
