"""Хранилище приложения «Жизнь»: один JSON-файл с номером версии rev.

Сайт, Telegram-бот и ИИ-разбор читают и пишут базу только через эти функции,
поэтому версия растёт одинаково и устройства подтягивают изменения бота.
"""
import json
import os
import shutil
import threading
from datetime import date, datetime, timedelta, timezone

DATA_DIR = os.environ.get("LIFE_DATA", "/data")
STATE = os.path.join(DATA_DIR, "state.json")
BACKUPS = os.path.join(DATA_DIR, "backups")
KEEP_BACKUPS = 60
TZ = timezone(timedelta(hours=float(os.environ.get("LIFE_TZ", "3"))))  # Минск, UTC+3
lock = threading.RLock()


class Conflict(Exception):
    def __init__(self, current):
        super().__init__("conflict")
        self.current = current


def now():
    return datetime.now(TZ)


def today():
    return now().date().isoformat()


def add_days(iso, n):
    return (date.fromisoformat(iso) + timedelta(days=n)).isoformat()


def read_state():
    with lock:
        if not os.path.exists(STATE):
            return {}
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)


def _backup():
    os.makedirs(BACKUPS, exist_ok=True)
    target = os.path.join(BACKUPS, f"state-{today()}.json")
    if os.path.exists(STATE) and not os.path.exists(target):
        shutil.copy2(STATE, target)
        old = sorted(f for f in os.listdir(BACKUPS) if f.startswith("state-"))
        for f in old[:-KEEP_BACKUPS]:
            os.remove(os.path.join(BACKUPS, f))


def _write(data):
    os.makedirs(DATA_DIR, exist_ok=True)
    _backup()
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, STATE)


def write_state(data, expected_rev):
    """Сохранить версию с сайта. expected_rev — версия, которую видело устройство."""
    with lock:
        current = read_state()
        cur_rev = int(current.get("rev") or 0)
        if current and int(expected_rev or 0) != cur_rev:
            raise Conflict(current)
        data["rev"] = cur_rev + 1
        _write(data)
        return data["rev"]


def update_state(fn):
    """Изменить базу на сервере (бот, ИИ): fn получает состояние и правит его на месте."""
    with lock:
        data = read_state()
        if not data.get("v"):
            return None
        result = fn(data)
        data["rev"] = int(data.get("rev") or 0) + 1
        _write(data)
        return result


def day_log(state, d):
    log = state.setdefault("log", {})
    if d not in log:
        log[d] = {"h": {}, "mood": "", "score": 0, "pages": 0, "note": "", "bad": "", "grat": ""}
    log[d].setdefault("h", {})
    return log[d]


def day_score(entry):
    if not entry:
        return 0
    if entry.get("score"):
        return int(entry["score"])
    return {"Отлично": 9, "Нормально": 6, "Плохо": 3}.get(entry.get("mood"), 0)
