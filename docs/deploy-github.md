# Выкладка и разовые скрипты через GitHub Actions

Два workflow заходят на боевой сервер по SSH:

- **«Выкладка на сервер»** (`.github/workflows/deploy.yml`): после слияния в `main` и зелёных тестов
  выполняет `sh deploy/update.sh` и сбрасывает кэш redis. Можно запустить и вручную: Actions → Run workflow.
- **«Разовый скрипт на сервере»** (`.github/workflows/oneoff.yml`): запускает `tools/oneoff/*.py`
  через `manage.py shell`. По умолчанию пробный прогон; с флажком «Записать» сначала делает бэкап
  `/var/backups/bfla/before-<имя>-<дата>.sql.gz`, потом запись и сброс кэша. Вывод скрипта виден в логе запуска.
  В скрипте должна быть строка `DRY = True`: workflow сам ставит её в True или False.

Оба workflow не идут одновременно (общая очередь `production`).

## Настройка (один раз)

### 1. На сервере: отдельный ключ для GitHub

Зайти на сервер как обычно и выполнить:

    ssh-keygen -t ed25519 -N "" -C github-actions-deploy -f ~/.ssh/github_actions
    cat ~/.ssh/github_actions.pub >> ~/.ssh/authorized_keys
    chmod 600 ~/.ssh/authorized_keys

Показать приватную часть (её скопировать целиком, от `-----BEGIN` до `-----END ...-----` включительно):

    cat ~/.ssh/github_actions

Ключ самого сервера (чтобы GitHub не подключился к подменённому) уже лежит в `.github/known_hosts`.
Если сервер переустановят и ключ сменится, обновить этот файл выводом
`ssh-keyscan -p 22022 -t ed25519 127.0.0.1 | sed 's/127\.0\.0\.1/93.125.82.105/'`.

Ключ никому не пересылать, в чат не вставлять.

### 2. В GitHub: секреты

Репозиторий → Settings → Secrets and variables → Actions → New repository secret. Создать три:

| Имя | Значение |
|---|---|
| `DEPLOY_SSH_KEY` | вывод `cat ~/.ssh/github_actions` |
| `DEPLOY_HOST` | `93.125.82.105` |
| `DEPLOY_PORT` | `22022` |

После этого файл `~/.ssh/github_actions` на сервере можно удалить (`rm ~/.ssh/github_actions`),
публичная часть в `authorized_keys` остаётся.

### 3. Порт 22022

GitHub подключается с меняющихся адресов. Если на сервере или у хостера фаервол пускает на 22022
только с определённых IP, порт нужно открыть для всех. Проверить: `ufw status` (если ufw включён).

### 4. Проверка

Actions → «Выкладка на сервер» → Run workflow. Зелёная галочка значит, что всё настроено.

## Отозвать доступ

Удалить строку `github-actions-deploy` из `~/.ssh/authorized_keys` на сервере и секрет `DEPLOY_SSH_KEY` в GitHub.
