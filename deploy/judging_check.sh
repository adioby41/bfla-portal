#!/bin/sh
# Проверка этапа 0 судейства на КОПИИ рабочей базы. Рабочую базу и сайт не трогает:
# берёт свежий дамп, поднимает отдельный временный PostgreSQL, применяет миграции ветки judging,
# печатает цифры связывания людей и всё удаляет. Запуск на сервере: sh deploy/judging_check.sh
set -e
# Запуск из папки портала или как файл deploy/judging_check.sh
[ -f docker-compose.prod.yml ] || cd "$(dirname "$0")/.."
[ -f docker-compose.prod.yml ] || { echo "Запустите из папки портала (/opt/bfla-portal)"; exit 1; }
WORK=$(mktemp -d /tmp/judging-check.XXXX)
NET=judging-check-net
DB=judging-check-db
cleanup() {
  docker rm -f "$DB" >/dev/null 2>&1 || true
  docker network rm "$NET" >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap cleanup EXIT

echo "1/5 Дамп рабочей базы (только чтение)"
docker compose -f docker-compose.prod.yml exec -T db sh -c 'pg_dump --no-owner --no-privileges -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$WORK/dump.sql"

echo "2/5 Код ветки judging"
git fetch -q origin judging
git worktree add -q --detach "$WORK/src" origin/judging

echo "3/5 Временная база"
docker network create "$NET" >/dev/null
docker run -d --name "$DB" --network "$NET" -e POSTGRES_PASSWORD=check -e POSTGRES_DB=check postgres:16 >/dev/null
until docker exec "$DB" pg_isready -U postgres -d check >/dev/null 2>&1; do sleep 1; done
sleep 2
docker exec -i "$DB" psql -q -U postgres -d check < "$WORK/dump.sql" >/dev/null

echo "4/5 Сборка и миграции ветки judging на копии"
docker build -q -t judging-check "$WORK/src" >/dev/null
RUN="docker run --rm --network $NET -e DJANGO_SECRET_KEY=check-only -e POSTGRES_HOST=$DB -e POSTGRES_DB=check \
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=check judging-check"
START=$(date +%s)
$RUN python manage.py migrate --noinput
echo "Миграции заняли $(( $(date +%s) - START )) с"

echo "5/5 Очередь «Правки» и цифры"
START=$(date +%s)
$RUN python manage.py people_queue
echo "Очередь собрана за $(( $(date +%s) - START )) с"
$RUN python manage.py people_report

git worktree remove --force "$WORK/src"
docker image rm judging-check >/dev/null 2>&1 || true
echo "Готово. Временная база удалена, рабочая не менялась."
