#!/bin/sh
# Обновление сервера до последнего main: ./deploy/update.sh
set -e
cd "$(dirname "$0")/.."
SELF="$(pwd)/deploy/update.sh"
# После pull скрипт запускает сам себя заново, чтобы выполнялась уже новая версия этого файла
if [ "$1" != "--pulled" ]; then
  git pull --ff-only
  exec sh "$SELF" --pulled
fi
# Версия для подвала сайта: короткий коммит и время последнего изменения (в образе нет .git)
git log -1 --format='%h|%cI' > VERSION
docker compose -f docker-compose.prod.yml up -d --build
docker image prune -f >/dev/null
docker compose -f docker-compose.prod.yml ps
