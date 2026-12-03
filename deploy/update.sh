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
# Caddyfile подключён в контейнер файлом: после pull Caddy видит старую версию, пока контейнер не пересоздан.
# Пересоздаём только если файл изменился и новая версия проходит проверку (иначе работает старый Caddy).
COMPOSE="docker compose -f docker-compose.prod.yml"
if ! $COMPOSE exec -T caddy cat /etc/caddy/Caddyfile 2>/dev/null | cmp -s - deploy/Caddyfile; then
  if docker run --rm -v "$(pwd)/deploy/Caddyfile:/etc/caddy/Caddyfile:ro" caddy:2 \
       caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1; then
    echo "Caddyfile изменился: пересоздаю caddy"
    $COMPOSE up -d --force-recreate caddy
  else
    echo "ВНИМАНИЕ: новый Caddyfile с ошибкой, caddy оставлен на старой версии" >&2
  fi
fi
# Лимиты nginx (deploy/nginx): применяем без перезапуска, только если конфиг проходит проверку
if $COMPOSE exec -T limiter nginx -t >/dev/null 2>&1; then
  $COMPOSE exec -T limiter nginx -s reload
else
  echo "ВНИМАНИЕ: конфиг nginx с ошибкой, ограничитель оставлен на старой версии" >&2
fi
docker compose -f docker-compose.prod.yml ps
