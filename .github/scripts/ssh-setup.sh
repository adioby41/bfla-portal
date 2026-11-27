#!/bin/bash
# Готовит ~/.ssh для подключения к серверу из секретов DEPLOY_*.
# Секреты часто вставляют из терминала Windows: с \r, без переносов строк или склеенными строками,
# поэтому ключ и known_hosts приводятся к правильному виду.
set -euo pipefail
: "${KEY:?Нет секрета DEPLOY_SSH_KEY}" "${HOST:?Нет секрета DEPLOY_HOST}"
PORT="$(printf '%s' "${PORT:-22}" | tr -d '\r\n\t ')"
HOST="$(printf '%s' "$HOST" | tr -d '\r\n\t ')"
mkdir -p ~/.ssh && chmod 700 ~/.ssh

# Приватный ключ: берём тело между BEGIN и END, убираем все пробелы и переносы, режем по 70 символов
BODY="$(printf '%s' "$KEY" | tr -d '\r' \
  | sed -e 's/-----BEGIN OPENSSH PRIVATE KEY-----//' -e 's/-----END OPENSSH PRIVATE KEY-----//' \
  | tr -d ' \n\t')"
{ echo '-----BEGIN OPENSSH PRIVATE KEY-----'; printf '%s' "$BODY" | fold -w 70; echo; echo '-----END OPENSSH PRIVATE KEY-----'; } > ~/.ssh/deploy
chmod 600 ~/.ssh/deploy
if ! ssh-keygen -y -f ~/.ssh/deploy > ~/.ssh/deploy.pub 2>/dev/null; then
  echo "::error::Секрет DEPLOY_SSH_KEY не читается как ключ. Вставьте заново всё от -----BEGIN до -----END OPENSSH PRIVATE KEY-----"
  exit 1
fi
echo "Ключ: $(ssh-keygen -lf ~/.ssh/deploy.pub | awk '{print $2, $3}')"

# known_hosts: ключ сервера лежит в репозитории (.github/known_hosts, он не секретный).
# Секрет DEPLOY_KNOWN_HOSTS добавляется к нему, если задан и похож на запись known_hosts.
cp "$(dirname "$0")/../known_hosts" ~/.ssh/known_hosts
if [ -n "${KNOWN:-}" ]; then
  printf '%s\n' "$KNOWN" | tr -d '\r' | sed -E 's/[[:space:]]+(\[[0-9.]+\]:[0-9]+ )/\n\1/g' | grep -E ' (ssh-|ecdsa-)' >> ~/.ssh/known_hosts || true
fi
echo "Ключей сервера в known_hosts: $(ssh-keygen -lf ~/.ssh/known_hosts 2>/dev/null | wc -l)"

cat > ~/.ssh/config <<CFG
Host prod
  HostName $HOST
  Port $PORT
  User root
  IdentityFile ~/.ssh/deploy
  IdentitiesOnly yes
  ServerAliveInterval 30
  ConnectTimeout 20
CFG
