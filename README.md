# Портал БФЛА

## Как начать

1. Установи Claude Code.
   - macOS, Linux: `curl -fsSL https://claude.ai/install.sh | bash`
   - Windows (PowerShell): `irm https://claude.ai/install.ps1 | iex`
2. Поставь Docker Desktop и Git.
3. Открой терминал в этой папке и запусти `claude`. При первом запуске войди своим аккаунтом Claude.
4. Открой `docs/PLAN.md`, скопируй задачу «Этап 0» и вставь в Claude Code.

Claude Code сам читает `CLAUDE.md` в начале каждой сессии. Там правила проекта и вся предметка.

## Запуск

**Docker** (PostgreSQL + Redis):

```
copy .env.example .env
docker compose up --build
```

Сайт на http://localhost:8000.

**Без Docker** (SQLite, для разработки и тестов, команды для PowerShell):

```
py -3.13 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m pytest
$env:DJANGO_DEBUG=1; .venv\Scripts\python manage.py runserver
```

## Что где лежит

- `CLAUDE.md` правила проекта для Claude Code
- `docs/TZ.md` техническое задание
- `docs/PLAN.md` этапы с готовыми задачами
- `docs/mockups/` макеты экранов (открываются в браузере как есть)
- `docs/sources/` положение, судейский Excel, протоколы ЧРБ 2026, файлы Lynx и eTiming, примеры World Athletics
- `tests/fixtures/` эталонные результаты для тестов

## Советы

- Одна задача на сессию. Между этапами `/clear`.
- Перед большой задачей можно нажать Shift+Tab и включить режим плана: Claude сначала покажет план, ты подтвердишь.
- Если что-то посчитано не так, дай ему конкретный протокол и строку, где расхождение.
