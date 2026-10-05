#!/bin/sh
# Ежедневный дамп базы, хранится 7 дней. Вызывается из cron.
set -e
cd "$(dirname "$0")/.."
DIR=/var/backups/bfla
mkdir -p "$DIR"
docker compose -f docker-compose.prod.yml exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' | gzip > "$DIR/bfla-$(date +%F).sql.gz"
find "$DIR" -name 'bfla-*.sql.gz' -mtime +7 -delete
