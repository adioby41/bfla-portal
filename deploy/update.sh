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
# Адрес админки: если в .env его нет, один раз ставим случайный (иначе админка на стандартном /admin/,
# куда ходят боты перебирать пароли). Адрес печатается в лог выкладки, лог видят только участники репозитория.
if [ -f .env ] && ! grep -q '^DJANGO_ADMIN_URL=' .env; then
  ADMIN_PATH="upr-$(head -c 8 /dev/urandom | od -An -tx1 | tr -d ' \n')/"
  printf '\n# Адрес админки, задан update.sh %s\nDJANGO_ADMIN_URL=%s\n' "$(date +%F)" "$ADMIN_PATH" >> .env
  echo "Новый адрес админки: /$ADMIN_PATH"
fi
docker compose -f docker-compose.prod.yml up -d --build
docker image prune -f >/dev/null
# vote-api и life-api читают код из смонтированной папки: Python держит старую версию в памяти,
# пока контейнер не перезапущен. Перезапускаем, только если server.py изменился с прошлой выкладки.
for svc in vote-api life-api; do
  src="deploy/$svc/server.py"; stamp=".deployed-$svc.sha"
  [ -f "$src" ] || continue
  new="$(sha256sum "$src" | cut -d' ' -f1)"
  if [ "$(cat "$stamp" 2>/dev/null)" != "$new" ]; then
    echo "$src изменился: перезапускаю $svc"
    docker compose -f docker-compose.prod.yml restart "$svc" && echo "$new" > "$stamp"
  fi
done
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
# Ночной пересчёт аналитики: своя задача cron (раньше жила в autopull.sh, который убран 09.12.2026)
NIGHTLY="0 3 * * * root sh $(pwd)/deploy/nightly.sh >> /var/log/bfla-nightly.log 2>&1"
if [ -d /etc/cron.d ] && [ "$(cat /etc/cron.d/bfla-nightly 2>/dev/null)" != "$NIGHTLY" ]; then
  echo "$NIGHTLY" > /etc/cron.d/bfla-nightly && echo "Поставлен cron ночного пересчёта аналитики"
fi
docker compose -f docker-compose.prod.yml ps
# Сводка по открытым портам и входу по SSH (только чтение, ничего не меняет)
sh deploy/host_check.sh || true
