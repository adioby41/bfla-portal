#!/bin/sh
# Ночной пересчёт аналитики (обещан на страницах «Аналитики»). cron /etc/cron.d/bfla-nightly ставит update.sh,
# запуск в 03:00 по времени сервера. Под своим замком, чтобы два пересчёта не шли одновременно.
cd "$(dirname "$0")/.." || exit 1
exec 8>/tmp/bfla-warm.lock
flock -n 8 || exit 0
touch .analytics-warmed
echo "$(date '+%F %T') ночной пересчёт аналитики"
docker compose -f docker-compose.prod.yml exec -T web python manage.py warm_analytics --bump 2>&1 | tail -3
