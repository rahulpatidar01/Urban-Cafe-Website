#!/usr/bin/env bash
# Daily MySQL backup (cron: 0 3 * * * /path/to/backup.sh). Keeps 14 days.
set -euo pipefail
: "${DB_HOST:?}" "${DB_USER:?}" "${DB_PASSWORD:?}"; DB_NAME="${DB_NAME:-urban_cafe}"
mkdir -p backups
MYSQL_PWD="$DB_PASSWORD" mysqldump -h "$DB_HOST" -u "$DB_USER" --single-transaction --routines "$DB_NAME" | gzip > "backups/urban_cafe_$(date +%F_%H%M).sql.gz"
find backups -name 'urban_cafe_*.sql.gz' -mtime +14 -delete
