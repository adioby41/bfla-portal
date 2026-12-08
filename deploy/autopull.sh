#!/bin/sh
# Автовыкладка без GitHub Actions: сервер сам проверяет main и выкладывается, если появился новый коммит.
# Ставится один раз (из консоли сервера):
#   echo '* * * * * root sh /opt/bfla-portal/deploy/autopull.sh >> /var/log/bfla-autopull.log 2>&1' > /etc/cron.d/bfla-autopull
# Выключить: rm /etc/cron.d/bfla-autopull   (или временно: touch /opt/bfla-portal/.autopull-off)
# Когда GitHub Actions снова работают, cron лучше убрать, чтобы выкладка не шла двумя путями.
cd "$(dirname "$0")/.." || exit 1
[ -f .autopull-off ] && exit 0
exec 9>/tmp/bfla-deploy.lock
flock -n 9 || exit 0                                    # прошлая выкладка ещё идёт
git fetch -q origin main || { echo "$(date '+%F %T') fetch не прошёл"; exit 1; }
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] && exit 0
echo "$(date '+%F %T') новый коммит $(git log -1 --format='%h %s' origin/main), выкладываю"
COMPOSE="docker compose -f docker-compose.prod.yml"
if sh deploy/update.sh; then
  $COMPOSE exec -T web python manage.py clear_page_cache
  $COMPOSE exec -T web python manage.py telegram_setup || true
  echo "$(date '+%F %T') Выложен коммит: $(git log -1 --format='%h %s')"
else
  echo "$(date '+%F %T') ВЫКЛАДКА НЕ ПРОШЛА"
fi
