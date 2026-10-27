"""Встречи из Google Календаря для приложения «Жизнь».

Подключение: в Google Календаре «Настройки календаря» → «Секретный адрес в формате iCal».
Адрес вставляется на сайте, хранится только на сервере (/data/calendar.json) и в
общую базу не попадает. Сервер читает календарь не чаще раза в 5 минут.

Разбор iCal без зависимостей: события, весь день, часовые пояса (UTC и Минск),
повторы RRULE (DAILY/WEEKLY/MONTHLY/YEARLY, INTERVAL, COUNT, UNTIL, BYDAY), EXDATE,
перенесённые экземпляры (RECURRENCE-ID).
"""
import json
import os
import re
import threading
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone

import store

CFG = os.path.join(store.DATA_DIR, "calendar.json")
CACHE_SEC = 300
_cache = {"at": 0, "url": "", "events": []}
_lock = threading.Lock()
WD = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}
# Часовые пояса, которые встречаются в календарях пользователя. Остальные считаем местными.
TZ_OFFSETS = {"Europe/Minsk": 3, "Europe/Moscow": 3, "Europe/Kiev": 2, "Europe/Kyiv": 2, "Europe/Warsaw": 1,
              "Europe/Berlin": 1, "Europe/London": 0, "UTC": 0, "Asia/Shanghai": 8, "Asia/Hong_Kong": 8}


def get_url():
    try:
        with open(CFG, encoding="utf-8") as f:
            return json.load(f).get("url", "")
    except Exception:
        return ""


def set_url(url):
    url = (url or "").strip()
    if url and not re.match(r"^(https?|webcal)://", url):
        raise ValueError("Это не похоже на ссылку iCal. Она начинается с https:// и заканчивается на .ics")
    url = re.sub(r"^webcal://", "https://", url)
    os.makedirs(store.DATA_DIR, exist_ok=True)
    with open(CFG, "w", encoding="utf-8") as f:
        json.dump({"url": url}, f)
    _cache["at"] = 0


def _unfold(text):
    return re.sub(r"\r?\n[ \t]", "", text).replace("\r", "").split("\n")


def _parse_dt(value, params):
    """→ (datetime в местном времени без tz, весь_день)."""
    v = value.strip()
    local = store.TZ
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", v):
        return datetime.strptime(v[:8], "%Y%m%d"), True
    dt = datetime.strptime(v[:15], "%Y%m%dT%H%M%S")
    if v.endswith("Z"):
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        tz = params.get("TZID")
        off = TZ_OFFSETS.get(tz) if tz else None
        if off is None:
            return dt, False  # местное время
        dt = dt.replace(tzinfo=timezone(timedelta(hours=off)))
    return dt.astimezone(local).replace(tzinfo=None), False


def parse(text):
    events, cur = [], None
    for line in _unfold(text):
        if line == "BEGIN:VEVENT":
            cur = {"ex": []}
            continue
        if line == "END:VEVENT":
            if cur and "start" in cur:
                events.append(cur)
            cur = None
            continue
        if cur is None or ":" not in line:
            continue
        head, value = line.split(":", 1)
        name, *ps = head.split(";")
        params = dict(p.split("=", 1) for p in ps if "=" in p)
        if name == "DTSTART":
            cur["start"], cur["allday"] = _parse_dt(value, params)
        elif name == "DTEND":
            cur["end"], _ = _parse_dt(value, params)
        elif name == "DURATION":
            m = re.match(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?", value)
            if m:
                cur["dur"] = timedelta(days=int(m.group(1) or 0), hours=int(m.group(2) or 0), minutes=int(m.group(3) or 0))
        elif name == "SUMMARY":
            cur["title"] = value.replace("\\,", ",").replace("\\;", ";").replace("\\n", " ").strip()
        elif name == "LOCATION":
            cur["loc"] = value.replace("\\,", ",").replace("\\n", " ").strip()
        elif name == "RRULE":
            cur["rrule"] = dict(p.split("=", 1) for p in value.split(";") if "=" in p)
        elif name == "EXDATE":
            for v in value.split(","):
                cur["ex"].append(_parse_dt(v, params)[0])
        elif name == "RECURRENCE-ID":
            cur["recid"] = _parse_dt(value, params)[0]
        elif name == "UID":
            cur["uid"] = value
        elif name == "STATUS":
            cur["status"] = value
    return events


def _occurrences(ev, d_from, d_to):
    start = ev["start"]
    dur = (ev["end"] - start) if ev.get("end") else ev.get("dur", timedelta(days=1) if ev.get("allday") else timedelta(hours=1))
    r = ev.get("rrule")
    if not r:
        if start.date() <= d_to and (start + dur).date() >= d_from:
            yield start, dur
        return
    freq, step = r.get("FREQ"), int(r.get("INTERVAL", 1))
    count = int(r["COUNT"]) if "COUNT" in r else None
    until = _parse_dt(r["UNTIL"], {})[0] if "UNTIL" in r else None
    byday = [WD[x[-2:]] for x in r.get("BYDAY", "").split(",") if x[-2:] in WD] if freq == "WEEKLY" else []
    excl = set(ev.get("ex", []))
    n, k = 0, 0
    while k < 3000:
        if freq == "DAILY":
            cands = [start + timedelta(days=k * step)]
        elif freq == "WEEKLY":
            base = start + timedelta(weeks=k * step)
            monday = base - timedelta(days=base.weekday())
            cands = sorted(monday + timedelta(days=w) for w in (byday or [start.weekday()]))
            cands = [c.replace(hour=start.hour, minute=start.minute) for c in cands if c >= start]
        elif freq == "MONTHLY":
            m = start.month - 1 + k * step
            try:
                cands = [start.replace(year=start.year + m // 12, month=m % 12 + 1)]
            except ValueError:
                cands = []
        elif freq == "YEARLY":
            try:
                cands = [start.replace(year=start.year + k * step)]
            except ValueError:
                cands = []
        else:
            return
        k += 1
        for c in cands:
            if until and c > until:
                return
            n += 1
            if count and n > count:
                return
            if c.date() > d_to:
                return
            if c in excl:
                continue
            if (c + dur).date() >= d_from:
                yield c, dur


def fetch(force=False):
    url = get_url()
    if not url:
        return None
    with _lock:
        if not force and _cache["url"] == url and time.time() - _cache["at"] < CACHE_SEC:
            return _cache["events"]
        req = urllib.request.Request(url, headers={"User-Agent": "life.dziamidzik.online"})
        with urllib.request.urlopen(req, timeout=20) as r:
            text = r.read().decode("utf-8", "replace")
        _cache.update(at=time.time(), url=url, events=parse(text))
        return _cache["events"]


def events(d_from, d_to):
    """Встречи между датами (включительно) в местном времени, по порядку."""
    evs = fetch()
    if evs is None:
        return None
    a, b = date.fromisoformat(d_from), date.fromisoformat(d_to)
    moved = {(e.get("uid"), e["recid"]) for e in evs if e.get("recid")}
    out = []
    for e in evs:
        if e.get("status") == "CANCELLED":
            continue
        for st, dur in _occurrences(e, a, b):
            if not e.get("recid") and (e.get("uid"), st) in moved:
                continue  # этот повтор перенесён отдельным событием
            end = st + dur
            out.append({
                "title": e.get("title") or "(без названия)",
                "loc": e.get("loc", ""),
                "date": st.date().isoformat(),
                "start": "" if e.get("allday") else st.strftime("%H:%M"),
                "end": "" if e.get("allday") else end.strftime("%H:%M"),
                "endDate": (end - timedelta(seconds=1)).date().isoformat() if e.get("allday") else end.date().isoformat(),
                "allday": bool(e.get("allday")),
            })
    out.sort(key=lambda x: (x["date"], not x["allday"], x["start"]))
    return out
