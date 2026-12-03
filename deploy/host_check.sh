#!/bin/sh
# Только чтение: какие порты слушает сервер и как настроен вход по SSH. Запускается в конце update.sh.
echo "== Слушающие порты (кроме локальных)"
ss -tlnpH 2>/dev/null | awk '$4 !~ /^(127\.|\[::1\])/ {print $4, $6}' | sort -u
echo "== SSH"
sshd -T 2>/dev/null | grep -Ei '^(port|passwordauthentication|permitrootlogin|pubkeyauthentication|kbdinteractiveauthentication) '
echo "ключей в /root/.ssh/authorized_keys: $(grep -c '^ssh-\|^ecdsa-' /root/.ssh/authorized_keys 2>/dev/null || echo 0)"
echo "== Firewall"
(ufw status 2>/dev/null || echo "ufw нет") | head -15
echo "== Порт 2222"
ss -tlnpH 'sport = :2222' 2>/dev/null
docker ps --format '{{.Names}} {{.Ports}}' 2>/dev/null | grep -E '2222' || echo "в docker не найден"
