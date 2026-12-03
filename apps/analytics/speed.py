"""Скорость страниц: сколько сервер готовит ответ на настоящие запросы посетителей.

Замер пассивный: middleware засекает время каждого запроса и одним обращением к Redis прибавляет его
к счётчикам минуты и часа. Страница «Скорость» только читает эти счётчики, сама сайт не нагружает.
Время здесь серверное: от прихода запроса в Django до готового ответа, без сети и картинок.
"""

import json
import re
import threading
import time
from bisect import bisect_left
from dataclasses import dataclass, field

from django.conf import settings

# Границы корзин гистограммы, мс. По ним считаем медиану и 95-й процентиль без хранения каждого замера.
BOUNDS_MS = (10, 20, 30, 50, 75, 100, 150, 200, 300, 500, 750, 1000, 1500, 2000, 3000, 5000, 10000)
SLOW_MS = 1000           # медленные запросы попадают в отдельный список
LAST_PER_GROUP = 10      # последних замеров на каждую страницу
SLOW_KEEP = 30
MINUTE_TTL = 3 * 3600    # минутные счётчики живут 3 часа, часовые 8 дней
HOUR_TTL = 8 * 24 * 3600
KEY = "speed"

# Основные страницы в том порядке, в каком их показываем. Остальные адреса идут ниже под своим именем.
LABELS = {
    "competitions:home": "Главная",
    "competitions:home?past": "Главная · прошедшие",
    "competitions:detail?info": "Соревнование",
    "competitions:detail?results": "Соревнование · Результаты",
    "competitions:detail?start": "Соревнование · Старт-листы",
    "competitions:detail?program": "Соревнование · Программа",
    "competitions:detail?team": "Соревнование · Командный зачёт",
    "competitions:detail?entered": "Соревнование · Заявленные",
    "lynx:online": "Онлайн",
    "lynx:online_event": "Онлайн · вид",
    "protocols:results": "Протокол вида",
    "athletes:registry": "Спортсмены",
    "athletes:registry+hx": "Спортсмены · поиск",
    "athletes:detail": "Карточка спортсмена",
    "athletes:coaches": "Тренеры",
    "athletes:coach": "Карточка тренера",
    "athletes:schools": "СУСУ",
    "athletes:school": "Карточка СУСУ",
    "athletes:records": "Рекорды",
    "login": "Вход",
    "entries:my": "Мои заявки",
    "entries:builder": "Заявка",
    "analytics:index": "Аналитика",
    "admin": "Админка",
}
MAIN = list(LABELS)

# У этих страниц вкладки в ?tab=, и вкладки весят по-разному
TAB_VIEWS = {"competitions:detail": "info", "competitions:home": ""}
_TAB_RE = re.compile(r"^[a-z_]{1,16}$")
SKIP_PREFIXES = ("/static/", "/media/", "/ws/", "/favicon")
SKIP_VIEWS = {"analytics:speed"}


def group_of(url_name: str | None, path: str, tab: str = "", htmx: bool = False) -> str | None:
    """Ключ страницы для счётчиков. None: запрос не считаем (статика, сама страница скорости, 404 без вида)."""
    if path.startswith(SKIP_PREFIXES):
        return None
    if path.startswith(("/admin/", "/" + settings.ADMIN_URL)):
        return "admin"
    if not url_name or url_name in SKIP_VIEWS:
        return None
    key = url_name
    if url_name in TAB_VIEWS:
        tab = tab if _TAB_RE.match(tab or "") else ""
        tab = tab or TAB_VIEWS[url_name]
        if tab:
            key = f"{url_name}?{tab}"
    if htmx:
        key += "+hx"
    return key


def label_of(group: str) -> str:
    if group in LABELS:
        return LABELS[group]
    base, hx = (group[:-3], True) if group.endswith("+hx") else (group, False)
    text = LABELS.get(base, base)
    return f"{text} · обновление" if hx else text


def bucket_of(ms: float) -> int:
    """Номер корзины: 0 для ≤50 мс, …, len(BOUNDS_MS) для больше 10 с."""
    return bisect_left(BOUNDS_MS, ms)


def percentile(hist: list[int], p: float) -> float | None:
    """Процентиль по гистограмме с линейной интерполяцией внутри корзины. Последняя корзина без верха: её низ."""
    total = sum(hist)
    if not total:
        return None
    rank = p * total
    seen = 0
    for i, n in enumerate(hist):
        if n and seen + n >= rank:
            lo = BOUNDS_MS[i - 1] if i > 0 else 0
            if i >= len(BOUNDS_MS):
                return float(lo)
            hi = BOUNDS_MS[i]
            return lo + (hi - lo) * (rank - seen) / n
        seen += n
    return float(BOUNDS_MS[-1])


@dataclass
class Stat:
    n: int = 0
    ms: int = 0
    errors: int = 0
    hist: list[int] = field(default_factory=lambda: [0] * (len(BOUNDS_MS) + 1))

    def add_fields(self, fields: dict[str, int]):
        self.n += fields.get("n", 0)
        self.ms += fields.get("ms", 0)
        self.errors += fields.get("e", 0)
        for i in range(len(self.hist)):
            self.hist[i] += fields.get(f"b{i}", 0)

    @property
    def avg(self) -> float | None:
        return self.ms / self.n if self.n else None

    @property
    def p50(self):
        return percentile(self.hist, 0.5)

    @property
    def p95(self):
        return percentile(self.hist, 0.95)

    @property
    def slow_share(self) -> float:
        """Доля ответов дольше секунды."""
        slow = sum(self.hist[bucket_of(SLOW_MS) + 1:])
        return slow / self.n if self.n else 0.0


def parse_hash(raw: dict) -> dict[str, dict[str, int]]:
    """Поля хеша Redis вида «группа|n» → {группа: {n: …}}."""
    out: dict[str, dict[str, int]] = {}
    for k, v in raw.items():
        k = k.decode() if isinstance(k, bytes) else k
        group, _, name = k.rpartition("|")
        if group:
            out.setdefault(group, {})[name] = int(v)
    return out


def merge(hashes: list[dict]) -> dict[str, Stat]:
    stats: dict[str, Stat] = {}
    for raw in hashes:
        for group, fields in parse_hash(raw).items():
            stats.setdefault(group, Stat()).add_fields(fields)
    return stats


def total(stats: dict[str, Stat]) -> Stat:
    out = Stat()
    for s in stats.values():
        out.n += s.n
        out.ms += s.ms
        out.errors += s.errors
        out.hist = [a + b for a, b in zip(out.hist, s.hist)]
    return out


def ordered(stats: dict[str, Stat]) -> list[tuple[str, Stat]]:
    """Сначала основные страницы в порядке MAIN, потом остальные по числу запросов."""
    main = [(g, stats[g]) for g in MAIN if g in stats]
    rest = sorted(((g, s) for g, s in stats.items() if g not in LABELS), key=lambda x: -x[1].n)
    return main + rest


# ---------- хранилище ----------

class MemoryStore:
    """Без Redis (разработка, тесты): счётчики в памяти процесса."""

    def __init__(self):
        self.lock = threading.Lock()
        self.hashes: dict[str, dict[str, int]] = {}
        self.lists: dict[str, list[str]] = {}

    def record(self, ops: list[tuple]):
        with self.lock:
            for op in ops:
                if op[0] == "hincrby":
                    h = self.hashes.setdefault(op[1], {})
                    h[op[2]] = h.get(op[2], 0) + op[3]
                elif op[0] == "lpush":
                    lst = self.lists.setdefault(op[1], [])
                    lst.insert(0, op[2])
                    del lst[op[3]:]

    def hashes_get(self, keys: list[str]) -> list[dict]:
        with self.lock:
            return [dict(self.hashes.get(k, {})) for k in keys]

    def lists_get(self, keys: list[str]) -> list[list[str]]:
        with self.lock:
            return [list(self.lists.get(k, [])) for k in keys]

    def clear(self):
        with self.lock:
            self.hashes.clear()
            self.lists.clear()


class RedisStore:
    """Все изменения одного запроса уходят в Redis одним пакетом."""

    def __init__(self, client, prefix: str):
        self.client = client
        self.prefix = prefix

    def _k(self, key):
        return f"{self.prefix}:{key}"

    def record(self, ops: list[tuple]):
        pipe = self.client.pipeline(transaction=False)
        for op in ops:
            if op[0] == "hincrby":
                pipe.hincrby(self._k(op[1]), op[2], op[3])
            elif op[0] == "expire":
                pipe.expire(self._k(op[1]), op[2])
            elif op[0] == "lpush":
                pipe.lpush(self._k(op[1]), op[2])
                pipe.ltrim(self._k(op[1]), 0, op[3] - 1)
        pipe.execute()

    def hashes_get(self, keys: list[str]) -> list[dict]:
        pipe = self.client.pipeline(transaction=False)
        for k in keys:
            pipe.hgetall(self._k(k))
        return pipe.execute()

    def lists_get(self, keys: list[str]) -> list[list[str]]:
        pipe = self.client.pipeline(transaction=False)
        for k in keys:
            pipe.lrange(self._k(k), 0, -1)
        return [[x.decode() if isinstance(x, bytes) else x for x in lst] for lst in pipe.execute()]


_memory = MemoryStore()


def store():
    """Redis, если сайт работает с ним (общий кэш), иначе память процесса."""
    from django.core.cache import cache

    client_holder = getattr(cache, "_cache", None)
    get_client = getattr(client_holder, "get_client", None)
    if get_client is not None:
        try:
            return RedisStore(get_client(write=True), f"{getattr(cache, 'key_prefix', '') or 'bfla'}:{KEY}")
        except Exception:
            pass
    return _memory


def record_ops(group: str, ms: float, status: int, path: str, now: float) -> list[tuple]:
    """Что записать про один запрос. Чистая функция: время передаётся снаружи."""
    minute, hour = int(now // 60), int(now // 3600)
    ms_int = int(round(ms))
    fields = [("n", 1), ("ms", ms_int), (f"b{bucket_of(ms)}", 1)]
    if status >= 500:
        fields.append(("e", 1))
    ops: list[tuple] = []
    for key, ttl in ((f"m:{minute}", MINUTE_TTL), (f"h:{hour}", HOUR_TTL)):
        ops += [("hincrby", key, f"{group}|{name}", inc) for name, inc in fields]
        ops.append(("expire", key, ttl))
    item = json.dumps({"t": int(now), "ms": ms_int, "s": status, "p": path[:200]}, ensure_ascii=False)
    ops.append(("lpush", f"last:{group}", item, LAST_PER_GROUP))
    if ms >= SLOW_MS or status >= 500:
        ops.append(("lpush", "slow", json.dumps({"t": int(now), "ms": ms_int, "s": status, "p": path[:200],
                                                  "g": group}, ensure_ascii=False), SLOW_KEEP))
    return ops


# ---------- запросы в работе (этот процесс) ----------

_inflight_lock = threading.Lock()
_inflight = 0


def inflight_enter():
    global _inflight
    with _inflight_lock:
        _inflight += 1


def inflight_leave():
    global _inflight
    with _inflight_lock:
        _inflight -= 1


def inflight() -> int:
    return _inflight


def now() -> float:
    return time.time()
