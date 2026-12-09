#!/bin/sh
# Автовыкладка без GitHub Actions: сервер сам проверяет main и выкладывается, если появился новый коммит.
# Ставится один раз (из консоли сервера):
#   echo '* * * * * root sh /opt/bfla-portal/deploy/autopull.sh >> /var/log/bfla-autopull.log 2>&1' > /etc/cron.d/bfla-autopull
# Выключить: rm /etc/cron.d/bfla-autopull   (или временно: touch /opt/bfla-portal/.autopull-off)
# Когда GitHub Actions снова работают, cron лучше убрать, чтобы выкладка не шла двумя путями.
# 09.12.2026 GitHub Actions снова работают, выкладывает deploy.yml. Скрипт при первом запуске из cron убирает cron сам.
# Вернуть автовыкладку: удалить три строки ниже и снова поставить cron командой выше.
if [ -f /etc/cron.d/bfla-autopull ]; then
  rm -f /etc/cron.d/bfla-autopull && echo "$(date '+%F %T') cron автовыкладки убран: выкладывает GitHub Actions"
fi
exit 0
cd "$(dirname "$0")/.." || exit 1
[ -f .autopull-off ] && exit 0
# Ночной пересчёт аналитики (обещан на страницах «Аналитики», но cron для него не было): раз в сутки в 3–4 часа
# по времени сервера, в фоне и под своим замком, чтобы не мешать выкладке. Отметка — файл .analytics-warmed.
if [ "$(date +%H)" = "03" ] && [ -z "$(find .analytics-warmed -mmin -1200 2>/dev/null)" ]; then
  touch .analytics-warmed
  ( flock -n 8 || exit 0
    echo "$(date '+%F %T') ночной пересчёт аналитики"
    docker compose -f docker-compose.prod.yml exec -T web python manage.py warm_analytics --bump 2>&1 | tail -3
  ) 8>/tmp/bfla-warm.lock &
fi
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
