"""Публичные онлайн-результаты: расписание со статусом каждого круга и страница вида со стартовым списком,
неофициальными данными из Lynx и утверждёнными результатами.

Что видит публика (как на OpenTrack, Roster Athletics, Omega):
- до старта стартовый список: дорожка или порядок, номер, спортсмен, команда, ЛР и СБ;
- во время вида данные из FinishLynx и FieldLynx с пометкой «неофициально», кто сейчас на секторе и кто следом;
- после утверждения секретарём результаты из протокола: места, Q/q, NR/PB/SB, попытки.

В соревновании без заявок ручной ввод (операторы на секторах, секретарь) виден сразу с пометкой «неофициально».
В остальных результаты, которые секретарь ввёл вручную, но ещё не утвердил, публике не показываются (как во вкладке «Результаты»)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.athletes.services import records
from apps.competitions.services import rounds as round_rows
from apps.lynx.models import LiveAttempt, LiveRun, LiveState
from apps.lynx.services import ingest
from apps.lynx.services import marks as mark_flags
from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import advance

TECH = ("jump_h", "jump_v", "throw")
TRACK = ("run", "hurdles", "steeple", "walk", "relay")
LIVE_WINDOW = timedelta(minutes=15)       # данные свежее этого: вид идёт сейчас
FIELD_WINDOW = timedelta(minutes=2)       # техника: 2 минуты без попыток и вызовов, и вид уходит из «Идёт»
MANUAL_TRACK_WINDOW = timedelta(minutes=5)  # бег с ручным вводом: забеги идут раз в ~5 минут, раньше круг не гасим
FIELD_DONE_HOLD = timedelta(minutes=1)    # техника: все попытки сделаны, через минуту вид уходит из «Идёт»
RESULT_HOLD = timedelta(seconds=30)       # забег с результатами ещё столько висит в «Сейчас идёт»

STATUS = {
    "soon": "Скоро",
    "start": "Стартовый список",
    "live": "Идёт",
    "unofficial": "Неофициально",
    "official": "Официально",
}


@dataclass
class LiveIndex:
    """Онлайн-данные соревнования одним проходом: что пришло из Lynx по каждому виду и кругу."""

    runs: dict = field(default_factory=dict)          # (event_no, round) -> [LiveRun]
    attempts: dict = field(default_factory=dict)      # (event_no, round) -> последнее обновление
    on_sector: set = field(default_factory=set)       # номера видов Lynx, где спортсмен вызван недавно
    field_rows: dict = field(default_factory=dict)    # (event_no, round) -> [(bib, attempt, mark, cell, height)]
    active_run_id: int | None = None                  # последний открытый забег без результатов: он на дорожке
    clock_running: bool = False                       # бегущее время забега FinishLynx менялось меньше минуты назад
    newest_track: tuple | None = None                  # (вид, круг) последнего забега, открытого в FinishLynx
    manual: dict = field(default_factory=dict)        # без заявок: (id вида, круг) -> последний ручной ввод
    fouls: dict = field(default_factory=dict)         # (event_no, круг, номер, попытка) -> адрес кадра заступа

    @classmethod
    def load(cls, competition, now: datetime) -> "LiveIndex":
        """Из кеша, пока данные соревнования не менялись (версия push) и не прошло 5 секунд: индекс читает все
        записи соревнования, а нужен каждому виду на странице онлайна."""
        from django.conf import settings
        from django.core.cache import cache

        from apps.lynx.services import push

        if not getattr(settings, "GUEST_PAGE_CACHE", True):
            return cls._load(competition, now)
        key = f"liveidx:{competition.pk}:{push.version(competition.pk)}:{int(now.timestamp() // 5)}"
        try:
            index = cache.get(key)
        except Exception:  # noqa: BLE001
            index = None
        if index is None:
            index = cls._load(competition, now)
            try:
                cache.set(key, index, 30)
            except Exception:  # noqa: BLE001
                pass
        return index

    @classmethod
    def _load(cls, competition, now: datetime) -> "LiveIndex":
        index = cls()
        # У вида с одним кругом круг из Lynx не важен (как в ingest._live_filter): данные идут в его единственный круг
        single = {}
        for number, multi, rnd in (Heat.objects.filter(event__competition=competition, event__lynx_number__isnull=False)
                                   .values_list("event__lynx_number", "event__multi_round", "round")):
            if not multi:
                single[number] = min(rnd, single.get(number, rnd))
        groups = dict(competition.events.filter(lynx_number__isnull=False)
                     .values_list("lynx_number", "discipline__group"))
        for run in LiveRun.objects.filter(competition=competition).order_by("event_no", "round", "heat"):
            if groups.get(run.event_no) in TECH:
                continue                     # забег FinishLynx с номером технического вида: не его данные
            index.runs.setdefault((run.event_no, single.get(run.event_no, run.round)), []).append(run)
        from apps.lynx.services.ingest import clock_running

        index.clock_running = clock_running(competition.pk, now)
        waiting = [r for rs in index.runs.values() for r in rs if not r.finished]
        if waiting and index.clock_running:      # открытый забег «на дорожке», только пока идёт его время
            index.active_run_id = max(waiting, key=lambda r: r.updated_at).pk
        every = [(r.updated_at, key) for key, rs in index.runs.items() for r in rs]
        if every:
            index.newest_track = max(every, key=lambda x: x[0])[1]
        for a in LiveAttempt.objects.filter(competition=competition).values(
                "event_no", "round", "updated_at", "bib", "attempt", "mark", "cell", "height", "photo"):
            if a["event_no"] in groups and groups[a["event_no"]] not in TECH:
                continue                     # попытки FieldLynx с номером бегового вида: не его данные
            key = (a["event_no"], single.get(a["event_no"], a["round"]))
            index.field_rows.setdefault(key, []).append((a["bib"], a["attempt"], a["mark"], a["cell"], a["height"]))
            if a["photo"]:
                from django.core.files.storage import default_storage

                index.fouls[(*key, a["bib"], a["attempt"])] = default_storage.url(a["photo"])
            if key not in index.attempts or a["updated_at"] > index.attempts[key]:
                index.attempts[key] = a["updated_at"]
        for s in LiveState.objects.filter(competition=competition, bib__isnull=False):
            if s.called_at and now - s.called_at < FIELD_WINDOW:
                index.on_sector.add(s.event_no)
        if competition.is_open_mode:
            for event_id, round_no, stamp, value, status, attempts in HeatEntry.objects.filter(
                    heat__event__competition=competition).values_list(
                    "heat__event_id", "heat__round", "updated_at", "result_value", "status", "attempts"):
                if value is None and not status and not attempts:
                    continue
                key = (event_id, round_no)
                stamp = stamp or now - LIVE_WINDOW
                if key not in index.manual or stamp > index.manual[key]:
                    index.manual[key] = stamp
        return index

    def last_update(self, event_no, round_no) -> datetime | None:
        stamps = [r.updated_at for r in self.runs.get((event_no, round_no), [])]
        if (event_no, round_no) in self.attempts:
            stamps.append(self.attempts[(event_no, round_no)])
        return max(stamps, default=None)


def field_complete(group: str, rows: list[tuple]) -> bool:
    """Все попытки технического вида сделаны (по данным FieldLynx).

    Длина, тройной, метания: у каждого, кто выступал, три попытки, у финалистов (8 лучших или все с результатом,
    если их меньше) шесть. Высота и шест: все выбыли после трёх неудач подряд; один оставшийся это победитель."""
    if not rows:
        return False
    if group == "jump_v":
        cells: dict = {}
        for bib, _, _, cell, height in rows:
            cells.setdefault(bib, []).append((height, cell or ""))
        still_in = 0
        for items in cells.values():
            line = "".join(c for _, c in sorted(items)).upper().replace("-", "")
            if not line.endswith("XXX"):
                still_in += 1
        return still_in == 0 or (still_in == 1 and len(cells) > 1)
    made: dict = {}
    scored = set()
    for bib, attempt, mark, _, _ in rows:
        made.setdefault(bib, set()).add(attempt)
        if mark is not None and attempt <= 3:
            scored.add(bib)
    if any(len(a) < 3 for a in made.values()):
        return False
    finalists = min(8, len(scored))
    return sum(1 for a in made.values() if len(a) >= 6) >= finalists


def is_round_official(event, round_no: int | None) -> bool:
    if not event.results_official_at:
        return False
    if not event.multi_round or round_no is None:
        return True
    return event.official_round is not None and round_no <= event.official_round


def _review(event, status: str) -> bool:
    """Утверждённый круг вида на пересмотре (протест): всем виден красный статус «Пересмотр»."""
    return status == "official" and bool(getattr(event, "review_at", None))


def status_label(event, status: str) -> str:
    return "Пересмотр" if _review(event, status) else STATUS[status]


def manual_leads(event, round_no, index: "LiveIndex") -> bool:
    """Технику ведут вводом результатов: ввод есть и он не старше последней попытки FieldLynx по виду.
    Поправили во вводе — онлайн по вводу; дальше пошёл FieldLynx — снова по FieldLynx (Дима 21.12)."""
    manual = index.manual.get((event.pk, round_no))
    if manual is None:
        return False
    lynx = index.attempts.get((event.lynx_number, round_no)) if event.lynx_number is not None else None
    return lynx is None or manual >= lynx


def round_status(event, round_no: int | None, has_heats: bool, index: LiveIndex, start_published: bool,
                 now: datetime) -> str:
    """Статус круга: Скоро, Стартовый список, Идёт, Неофициально, Официально."""
    if has_heats and is_round_official(event, round_no):
        return "official"
    number = event.lynx_number
    stamp = index.last_update(number, round_no) if number is not None and round_no is not None else None
    if event.discipline.group in TECH and manual_leads(event, round_no, index):
        stamp = None                       # техника с ручным вводом: статус по вводу результатов, не по FieldLynx
    if stamp is not None:
        fresh = now - stamp < LIVE_WINDOW
        if event.discipline.group in TECH:
            on_sector = number in index.on_sector and round_no == _current_round(event)
            if not (now - stamp < FIELD_WINDOW or on_sector):
                return "unofficial"
            done = field_complete(event.discipline.group, index.field_rows.get((number, round_no), []))
            return "unofficial" if done and now - stamp >= FIELD_DONE_HOLD else "live"
        runs = index.runs.get((number, round_no), [])
        heats_total = sum(1 for h in event.heats.all() if h.round == round_no)
        if any(not r.finished and r.pk == index.active_run_id for r in runs):
            return "live"                  # забег на дорожке
        if index.newest_track == (number, round_no) and fresh:
            # финиш висит 30 секунд; между забегами круг «идёт», только пока на табло бежит время следующего
            held = any(r.finished and now - r.updated_at < RESULT_HOLD for r in runs)
            if held or (len({r.heat for r in runs}) < heats_total and index.clock_running):
                return "live"
        return "unofficial"
    manual = index.manual.get((event.pk, round_no))
    if manual is not None:
        # без заявок: операторы вводят результаты; техника 2 минуты, бег 5 минут без ввода — круг закончился
        window = FIELD_WINDOW if event.discipline.group in TECH else MANUAL_TRACK_WINDOW
        return "live" if now - manual < window else "unofficial"
    if has_heats and start_published:
        return "start"
    return "soon"


def _current_round(event) -> int | None:
    rounds = [h.round for h in event.heats.all()]
    return max(rounds) if rounds else None


def filter_kind(group: str) -> str:
    """Фильтр расписания: бег (с барьерами, стипль-чезом, ходьбой и эстафетами), прыжки, метания; многоборье
    отдельно, его видно в «Все виды»."""
    if group in ("jump_h", "jump_v"):
        return "jump"
    if group == "throw":
        return "throw"
    if group == "combined":
        return "combined"
    return "track"


def _search_text(event, names) -> str:
    return " ".join([event.short_label, event.discipline.name, *names]).lower()


def schedule(competition, now: datetime | None = None) -> dict:
    """Расписание онлайн по дням: строка на каждый круг вида со статусом и ссылкой на страницу вида."""
    now = now or timezone.now()
    index = LiveIndex.load(competition, now)
    published = bool(competition.start_published_at)
    events = (competition.events.select_related("discipline", "age_group", "competition")
              .prefetch_related("heats__entries__athlete"))
    days: dict = {}
    for event in events:
        heats = list(event.heats.all())
        athletes = {i.athlete_id: i.athlete.full_name for h in heats for i in h.entries.all()}
        items = round_rows.rows(event) or ([{"start": event.start_at, "label": "", "key": "single"}]
                                           if event.start_at else [])
        for item in items:
            if item["key"] == "single":
                round_no = min((h.round for h in heats), default=None)
            else:
                round_no = item["key"][0]
            in_round = [h for h in heats if h.round == round_no]
            status = round_status(event, round_no, bool(in_round), index, published, now)
            count = sum(len(h.entries.all()) for h in in_round) or None
            day = timezone.localtime(item["start"]).date() if item["start"] else None
            days.setdefault(day, []).append({
                "event": event, "round": round_no, "label": item["label"], "start": item["start"],
                "status": status, "status_label": status_label(event, status), "review": _review(event, status),
                "count": count,
                "kind": filter_kind(event.discipline.group), "sex": event.sex,
                "athletes": ",".join(str(i) for i in athletes),
                "search": _search_text(event, athletes.values()),
                "title": f"{event.short_label} {event.discipline.name}".lower(),
                "people": "|".join(sorted(athletes.values())),
                # когда пришёл последний результат (Lynx или ручной ввод): по нему «Последние результаты»
                "updated": max(filter(None, (
                    index.last_update(event.lynx_number, round_no) if event.lynx_number else None,
                    index.manual.get((event.pk, round_no)))), default=None),
                "on_air": (track_on_air(event, round_no, index, now)
                           if event.discipline.group in TRACK and status == "live" else None),
            })
    out = {}
    for day in sorted(days, key=lambda d: (d is None, d)):
        # сверху то, что идёт, дальше предстоящее по времени, прошедшее (результаты есть) в самом низу
        order = {"live": 0, "start": 1, "soon": 1, "unofficial": 2, "official": 2}
        out[day] = sorted(days[day], key=lambda i: (order[i["status"]], i["start"] is None, i["start"], i["event"].pk))
    return out


def pick_day(days, today) -> object:
    """День, открытый по умолчанию: сегодняшний, если соревнование идёт, иначе первый."""
    keys = [d for d in days if d is not None]
    live = [d for d in keys if any(i["status"] == "live" for i in days[d])]
    if live:
        return live[-1]          # открываем день, где сейчас что-то идёт
    if today in keys:
        return today
    future = [d for d in keys if d > today]
    if keys and not future:
        return keys[-1]          # соревнование прошло: последний день
    return keys[0] if keys else None


def track_on_air(event, round_no, index: LiveIndex, now: datetime) -> dict | None:
    """Какой забег круга сейчас на дорожке, для плашки «Сейчас идёт»: открытый забег, финиш последнего
    (30 секунд, потом плашка обновится сама) или следующий забег круга, пока его не открыли."""
    runs = index.runs.get((event.lynx_number, round_no), []) if event.lynx_number is not None else []
    if not runs:
        return None
    total = max(sum(1 for h in event.heats.all() if h.round == round_no), len({r.heat for r in runs}))
    last = max(runs, key=lambda r: r.updated_at)
    if not last.finished:
        if not index.clock_running:
            return None                    # забег открыт, но время не идёт (пробный запуск, забыли закрыть)
        return {"heat": last.heat, "total": total, "finished": False, "refresh_in": None}
    left = RESULT_HOLD - (now - last.updated_at)
    if left.total_seconds() > 0:
        return {"heat": last.heat, "total": total, "finished": True, "refresh_in": int(left.total_seconds()) + 1}
    done = {r.heat for r in runs}
    following = next((n for n in range(1, total + 1) if n not in done), None)
    if following is None:
        return None
    return {"heat": following, "total": total, "finished": False, "refresh_in": None, "next": True}


def now_running(days: dict) -> list[dict]:
    """Плашки «Сейчас идёт»: те же круги, что со статусом «Идёт» в расписании."""
    return [i for items in days.values() for i in items if i["status"] == "live"]


def latest(days: dict, limit: int = 4) -> list[dict]:
    """Последние законченные круги: свежие сверху, с победителем."""
    done = [i for items in days.values() for i in items if i["status"] in ("unofficial", "official")]
    done.sort(key=lambda i: i["updated"] or i["event"].results_official_at or i["start"] or timezone.now(),
              reverse=True)
    out = []
    # Круг без мест (время вышло, а результатов нет) не показываем: без фраз-заглушек (Дима 15.12.2026)
    for item in done[:limit * 3]:
        leaders = round_leaders(item["event"], item["round"])
        if leaders:
            out.append({**item, "leaders": leaders})
        if len(out) == limit:
            break
    return out


# --- страница вида ------------------------------------------------------------------------------------------

def _affiliation(item: HeatEntry, competition) -> str:
    row = item.entry_row
    if row.athlete_id == item.athlete_id and "athlete" not in row._state.fields_cache:
        row.athlete = item.athlete            # спортсмен уже загружен с регионами: без запроса на каждую строку
    return row.affiliation(competition)


def qualifiers(event, round_no: int) -> dict[int, str]:
    """Кто из круга прошёл дальше: entry_row_id -> Q, q, qА, qБ. Прошедшие видны по составу следующего круга."""
    later = (HeatEntry.objects.filter(heat__event=event, heat__round__gt=round_no)
             .values_list("entry_row_id", "heat__name"))
    if not later:
        return {}
    dest_of = {}
    for row_id, name in later:
        dest_of.setdefault(row_id, name)
    tiers = [t for t in advance.rules(event) if advance.DEST_ROUND[t["dest"]] > round_no]
    by_place = max((t["place"] for t in tiers), default=0)
    field_event = event.discipline.group in TECH
    standard = next((t.get("standard") for t in tiers if t.get("standard")), "")
    items = HeatEntry.objects.filter(heat__event=event, heat__round=round_no, entry_row_id__in=dest_of)
    out = {}
    for item in items:
        if field_event:
            met = False
            if standard and item.result_value is not None:
                try:
                    met = item.result_value >= Decimal(standard.replace(",", "."))
                except ArithmeticError:
                    met = False
            out[item.entry_row_id] = "Q" if met else "q"
        elif by_place and item.place is not None and item.place <= by_place:
            out[item.entry_row_id] = "Q"
        else:
            name = dest_of[item.entry_row_id] or ""
            out[item.entry_row_id] = {"Финал А": "qА", "Финал Б": "qБ"}.get(name, "q")
    return out


def projected_qualifiers(event, round_no: int, heats) -> dict[int, str]:
    """Бег: кто по правилу вида выходит в следующий круг, пока он не сформирован (результаты ещё идут или
    не утверждены). Q — по месту в законченном забеге, q — по времени после всех забегов (qА, qБ). При равенстве
    на последнем проходном месте равным q не ставится: его ставит состав следующего круга, когда его опубликуют."""
    if event.discipline.group in TECH:
        return {}
    tiers = [t for t in advance.rules(event) if advance.DEST_ROUND.get(t["dest"], 0) > round_no]
    if not tiers:
        return {}
    items = [i for h in heats for i in h.entries.all() if i.result_value is not None and not i.status]
    # Q — когда в забеге у всех есть результат или статус; q по времени — только когда пробежали все забеги круга
    done = {h.pk for h in heats if all(i.result_value is not None or i.status for i in h.entries.all())}
    out: dict[int, str] = {}
    for tier in tiers:
        time_label = {"finalA": "qА", "finalB": "qБ"}.get(tier["dest"], "q")
        if tier["place"]:
            for heat in heats:
                if heat.pk not in done:
                    continue
                ranked = sorted((i for i in heat.entries.all() if i in items and i.entry_row_id not in out
                                 and i.place is not None), key=lambda i: i.place)
                for item in ranked[:tier["place"]]:
                    out[item.entry_row_id] = "Q"
        if tier["time"] and len(done) == len(heats):
            rest = sorted((i for i in items if i.entry_row_id not in out), key=lambda i: i.result_value)
            chosen = rest[:tier["time"]]
            if chosen and len(rest) > len(chosen) and rest[len(chosen)].result_value == chosen[-1].result_value:
                # равенство на последнем проходном месте (TR 21.3): кто пройдёт, решит жребий секретаря,
                # отметку никому из равных не ставим, пока не сформирован следующий круг
                chosen = [i for i in chosen if i.result_value != chosen[-1].result_value]
            for item in chosen:
                out[item.entry_row_id] = time_label
    return out


def _official_flags(bench, item: HeatEntry) -> list[str]:
    flags = []
    if item.record:
        flags.append("NR")
    if item.meet_record:
        flags.append("MR")
    if item.result_value is not None and not item.status:
        more = bench.flags(item.athlete_id, item.result_value, item.wind)
        flags += [f for f in more if f not in ("NR", "MR")]
    return flags


def _masters_info(item: HeatEntry, competition) -> tuple[str, str]:
    """Чемпионат ветеранов: группа участника («М60-64», вне конкурса «М30-34 в/к») и абсолютный результат."""
    from apps.scoring.services import masters as M

    event = item.heat.event
    day = item.heat.start_at.date() if item.heat.start_at else competition.start_date
    age = M.age_on(item.athlete.birth_date, day)
    group = M.age_group(item.athlete.sex, age, competition.masters_min_age)
    if group is None:
        return "", ""
    label = group.label + (" в/к" if group.out_of_competition else "")
    graded = ""
    if item.result_value is not None and not item.status:
        from apps.protocols.services.masters_doc import STEP, graded_text

        value = M.age_graded(item.result_value, M.factor(item.athlete.sex, event.discipline.code, age),
                             event.discipline.lower_is_better, STEP)
        graded = f"абс. {graded_text(value, event.discipline.lower_is_better)}" if value is not None else ""
    return label, graded


def _base_row(item: HeatEntry, competition, pbs, sbs) -> dict:
    if competition.masters:
        label, graded = _masters_info(item, competition)
        row = _plain_row(item, competition, pbs, sbs)
        row["team"] = " · ".join(p for p in (row["team"], label) if p)
        row["abs"] = graded
        return row
    return _plain_row(item, competition, pbs, sbs)


def _plain_row(item: HeatEntry, competition, pbs, sbs) -> dict:
    return {
        "position": item.position, "bib": item.entry_row.bib, "name": item.display_name, "item_id": item.pk,
        # участник без карточки: без ссылки на карточку и без звёздочки «Мои»
        "athlete_id": None if item.athlete.is_guest else item.athlete_id, "team": _affiliation(item, competition),
        "pb": pbs.get(item.athlete_id, ""), "sb": sbs.get(item.athlete_id, ""),
        "place": None, "result": "", "reaction": "", "false_start": False, "flags": [], "qual": "",
        "attempts": [], "cells": {}, "state": "", "rank": "",
    }


def _attempt_cells(item: HeatEntry) -> list[dict]:
    out = []
    for a in item.attempts or []:
        if isinstance(a, dict):
            out.append({"m": a.get("m") or "", "w": a.get("w") or ""})
    while out and not out[-1]["m"]:
        out.pop()
    return out


def _heat_photo(run, heat) -> str:
    """Снимок забега: от Lynx/Сборщика, а если его нет — загруженный секретарём вручную."""
    if run is not None and run.photo:
        return run.photo.url
    return heat.photo.url if heat is not None and heat.photo else ""


def _attach_fouls(rows: list[dict], index, event, round_no: int) -> None:
    """Официальные попытки берутся из протокола, а кадры заступов лежат у онлайн-попыток Lynx: подставляем по номеру."""
    if not index.fouls or not event.lynx_number:
        return
    for r in rows:
        for n, a in enumerate(r.get("attempts") or [], start=1):
            url = index.fouls.get((event.lynx_number, round_no, r.get("bib"), n))
            if url:
                a["photo"] = url


def _official_rows(event, heat, competition, pbs, sbs, bench, quals) -> list[dict]:
    from apps.protocols.services.results_apply import is_out_of_competition

    rows = []
    finished = competition.status() == "finished"
    vertical = event.discipline.group == "jump_v"
    for item in heat.entries.all():
        row = _base_row(item, competition, pbs, sbs)
        row.update({
            "place": item.place, "result": item.status or item.result,
            "reaction": f"{item.reaction:.3f}" if item.reaction is not None else "",
            "false_start": item.reaction is not None and item.reaction < Decimal("0.100"),
            "flags": _official_flags(bench, item), "qual": quals.get(item.entry_row_id, ""), "rank": item.rank,
            "vk": is_out_of_competition(item),
        })
        if not row["result"] and finished:
            row["result"] = "DNS"        # соревнование закончилось, а отметок нет: не стартовал
        if vertical:
            row["cells"] = dict(item.attempts or {}) if isinstance(item.attempts, dict) else {}
            row["jump_off"] = item.jump_off_text
        elif event.discipline.group in TECH:
            row["attempts"] = _attempt_cells(item)
        rows.append(row)
    rows.sort(key=row_order)
    return rows


# без места: сначала кто выступал (NM — были попытки, но все неудачные), потом DNF, DQ, в самом конце DNS
TAIL = {"": 0, "NM": 1, "DNF": 2, "DQ": 3, "DNS": 4}


def row_order(r: dict) -> tuple:
    """Порядок строк вида: места по порядку, ниже без места — ещё выступающие, NM, DNF, DQ, DNS."""
    return (r["place"] is None, r["place"] or 0, TAIL.get(r["result"] if r["place"] is None else "", 0),
            r["position"] or 0)


def _mark_on_sector(event, rows: list[dict], heats) -> None:
    """Ручной ввод техники: кто выполняет попытку сейчас («в секторе») и кто следом.

    Длина, тройной, метания: круг попыток по порядку выступления — следующим идёт тот, у кого меньше попыток,
    при равенстве раньше по порядку; попытки 4-6 только у финалистов и в порядке финала (с 8-го места к 1-му).
    Высота и шест: на текущей высоте первым идёт тот, у кого меньше попыток на ней, при равенстве по порядку."""
    from apps.protocols.services.results_apply import top_eight
    from apps.live.services.operator_input import cell_finished, out_of_competition

    active = [r for r in rows if r["result"] not in ("DNS", "DNF", "DQ", "NM") and not r.get("status")]
    queue: list[tuple] = []
    if event.discipline.group == "jump_v":
        heights = _heights(rows, event)
        bar = _bar_now(rows, heights)
        for r in active:
            before = {k: v for k, v in r["cells"].items() if Decimal(k) < Decimal(bar)} if bar else {}
            cell = r["cells"].get(bar, "") if bar else ""
            if bar and not out_of_competition(before) and not cell_finished(cell):
                queue.append((len(cell), r["position"] or 0, r))
    else:
        top = top_eight(event, heats)
        final = [i.pk for i in top["order"]] if top and top.get("ready") else None
        for r in active:
            made = sum(1 for a in r["attempts"] if (a.get("m") or "").strip())
            if made < 3:
                queue.append((made, r["position"] or 0, r))
            elif final is not None and r["item_id"] in final and made < 6:
                queue.append((made, final.index(r["item_id"]), r))
    queue.sort(key=lambda q: (q[0], q[1]))
    for (_, _, r), state in zip(queue, ("now", "next")):
        r["state"] = state


def _has_input(heat) -> bool:
    return any(i.result_value is not None or i.status or i.attempts for i in heat.entries.all())


def _start_rows(heat, competition, pbs, sbs) -> list[dict]:
    rows = [_base_row(i, competition, pbs, sbs) for i in heat.entries.all()]
    rows.sort(key=lambda r: r["position"])
    return rows


def _live_run_rows(run: LiveRun, base: list[dict], bibs: dict) -> list[dict]:
    """Забег из FinishLynx поверх стартового списка: места, время, реакция; кто не пришёл, остаётся внизу."""
    shown = ingest.run_display(run, bibs)
    by_bib = {r["bib"]: r for r in base}
    rows = []
    split = _thousandths_needed(shown["rows"], run.event)
    for r in shown["rows"]:
        row = dict(by_bib.pop(r["bib"], None) or {
            "position": r.get("lane"), "bib": r["bib"], "name": r["name"], "athlete_id": bibs.get(r["bib"]),
            "team": r["team"], "pb": "", "sb": "", "qual": "", "attempts": [], "cells": {}, "state": "", "rank": ""})
        row.update({"place": r["place"],
                    "result": r["status"] or _time_text(r["time"], run.event, thousandths=r["bib"] in split),
                    "reaction": r.get("reaction") or "", "false_start": r["false_start"], "flags": r["flags"]})
        rows.append(row)
    rows += list(by_bib.values())
    if run.finished:
        rows.sort(key=row_order)
    else:
        rows.sort(key=lambda r: r["position"] or 0)
    return rows


def _lynx_seconds(raw: str):
    from apps.lynx.services.finish_stream import FinishRow

    return FinishRow(None, "", None, None, "", "", raw, "").seconds if raw else None


def _thousandths_needed(rows: list[dict], event) -> set:
    """Номера, у кого время равно в сотых, но разное в тысячных: им показываем тысячные."""
    from apps.protocols.services.results import HUNDREDTH, split_by_thousandths, time_step

    if event is not None and time_step(event.discipline.group, event.discipline.distance_m) != HUNDREDTH:
        return set()
    return split_by_thousandths({r["bib"]: _lynx_seconds(r["time"]) for r in rows if not r["status"]})


def _time_text(raw: str, event=None, thousandths: bool = False) -> str:
    """Время из FinishLynx как в протоколе: вверх до 0,01 (7.231 → 7.24); при равенстве в сотых — тысячные (8.123)."""
    if not raw:
        return ""
    from apps.protocols.services.results import format_time, time_step

    seconds = _lynx_seconds(raw)
    if seconds is None:
        return raw
    if thousandths:
        return format_time(seconds, Decimal("0.001"))
    step = time_step(event.discipline.group, event.discipline.distance_m) if event is not None else None
    return format_time(seconds, step) if step else format_time(seconds)


def _live_field_rows(event, base: list[dict], current_bib) -> list[dict]:
    """Попытки FieldLynx поверх стартового списка: место по лучшей попытке, кто сейчас на секторе и кто следом."""
    live = ingest.event_live_rows(event.competition, event.lynx_number, current_bib)
    by_bib = {r["bib"]: r for r in base}
    heights = {h for r in live for h in r["cells"]}
    rows = []
    for r in live:
        if r["cells"]:      # FieldLynx не шлёт пропуск высот до первой: дорисовываем прочерк
            first = min(r["cells"])
            r = {**r, "cells": {**{h: "-" for h in heights if h < first}, **r["cells"]}}
        row = dict(by_bib.get(r["bib"]) or {
            "position": None, "bib": r["bib"], "name": r["name"], "athlete_id": None, "team": r["team"],
            "pb": "", "sb": "", "qual": "", "reaction": "", "false_start": False, "rank": ""})
        attempts = []
        for a in r["attempt_list"]:
            if a is None:
                attempts.append({"m": "", "w": "", "missing": True})
            elif a.mark is not None:
                attempts.append({"m": f"{a.mark:.2f}", "w": "" if a.wind is None else f"{a.wind:+.1f}",
                                 "photo": a.photo.url if a.photo else ""})
            else:
                attempts.append({"m": a.kind, "w": "", "photo": a.photo.url if a.photo else ""})
        best = r["best_height"] if r["best_height"] is not None else r["best"]
        row.update({"place": r["place"], "vk": r["vk"], "result": f"{best:.2f}" if best is not None else "", "flags": r["flags"],
                    "attempts": attempts, "cells": {f"{h:.2f}": c for h, c in r["cells"].items()},
                    "state": r["state"]})
        rows.append(row)
    return rows


def _heights(rows: list[dict], event=None) -> list[str]:
    """Высоты для колонок: где уже прыгали и весь подъём планки вида, чтобы зрители видели и следующие высоты."""
    from apps.protocols.services.results_apply import clean_heights

    planned = set(clean_heights(event.bar_heights)) if event is not None else set()
    jumped = {h for r in rows for h in r["cells"]}
    if jumped:      # лишние высоты не показываем: только где прыгали и одна следующая (Дима, 21.12.2026)
        top = max(Decimal(h) for h in jumped)
        later = [h for h in planned if Decimal(h) > top]
        planned = {min(later, key=Decimal)} if later else set()
    return sorted({h for r in rows for h in r["cells"]} | planned, key=Decimal)


def _bar_now(rows: list[dict], heights: list[str]) -> str:
    """Высота, на которой сейчас прыгают (правило в operator_input.bar_height)."""
    from apps.live.services.operator_input import bar_height

    gone = ("DNS", "DNF", "DQ", "NM")
    return bar_height(heights, [(r["cells"], r.get("result") in gone or bool(r.get("status"))) for r in rows]) or ""


def _seconds(text: str) -> Decimal | None:
    """«8.10», «1:02.33», «1:02:03.4» → секунды; DNS, DQ и пустое → None."""
    try:
        total = Decimal(0)
        for part in text.split(":"):
            total = total * 60 + Decimal(part)
        return total
    except (ArithmeticError, ValueError):
        return None


def summary_rows(blocks: list[dict]) -> list[dict]:
    """Сводная по всем забегам круга: все участники, сначала с временем (места сводной по времени, как Summary у
    OpenTrack и Omega, они не заменяют места в протоколе), ниже DNS, DNF, DQ и те, у кого времени ещё нет."""
    rows, rest = [], []
    for b in blocks:
        for r in b["rows"]:
            value = _seconds(r["result"]) if r["result"] else None
            (rows if value is not None else rest).append({**r, "heat_label": b["label"], "value": value})
    if not rows:
        return []                    # результатов ещё нет: сводная не нужна, есть стартовые списки забегов
    rows.sort(key=lambda r: r["value"])
    last, rank = None, 0
    for n, r in enumerate(rows, 1):
        if r["value"] != last:
            rank, last = n, r["value"]
        r["overall"] = rank
    order = {"DQ": 0, "DNF": 1, "DNS": 2}
    rest.sort(key=lambda r: (order.get(r["result"], 3), r.get("name", "")))
    for r in rest:
        r["overall"] = None
    return rows + rest


def _heat_places(rows: list[dict]) -> None:
    """Места внутри забега по порядку общих мест круга (финал по времени хранит места по всем забегам):
    2, 3, 4, 6 → 1, 2, 3, 4; равные остаются равными."""
    old = [r.get("place") for r in rows]
    for r, place in zip(rows, old):
        if place:
            r["place"] = 1 + sum(1 for x in old if x and x < place)


def named_finals(blocks: list[dict]) -> bool:
    """Забеги с названием («Финал А», «Финал Б»): места между ними по положению, а не по времени."""
    return any(getattr(b.get("heat"), "name", "") for b in blocks)


def event_view(event, now: datetime | None = None, brief: bool = False) -> dict:
    """Всё для страницы вида: круги, забеги и строки в одном виде для бега и техники.
    brief: только круги и строки (для ленты «Последние результаты»), без рекордов и правил выхода в шапке."""
    now = now or timezone.now()
    competition = event.competition
    group = event.discipline.group
    heats = list(event.heats.prefetch_related("entries__athlete__region", "entries__athlete__region2",
                                              "entries__athlete__school", "entries__entry_row"))
    ids = {i.athlete_id for h in heats for i in h.entries.all()}
    pbs, sbs = ({}, {}) if brief else records.athlete_bests(event, ids)     # в ленте ЛР и СБ не показываются
    bench = mark_flags.Benchmarks(event, ids)
    bibs = mark_flags.bib_athletes(competition)
    index = LiveIndex.load(competition, now)
    published = bool(competition.start_published_at)
    current = {s.event_no: s.bib for s in LiveState.objects.filter(competition=competition) if s.bib}
    is_field = group in TECH
    rounds = {h.round for h in heats}
    if event.lynx_number is not None:      # данные Lynx есть, а старт ещё не сформирован: показываем как пришло
        rounds |= {rd for (no, rd) in list(index.runs) + list(index.attempts) if no == event.lynx_number}
    rounds = sorted(rounds)
    live_field_round = ingest.live_round(event) or (rounds[-1] if rounds else None)
    out_rounds = []
    manual_heats: set[int] = set()
    for round_no in rounds:
        in_round = [h for h in heats if h.round == round_no]
        status = round_status(event, round_no, bool(in_round), index, published, now)
        official = status == "official"
        # следующий круг уже сформирован (секретарь или по протоколу): отметки по его составу, даже если неофициально
        quals = qualifiers(event, round_no)
        if not quals and not is_field:
            # следующий круг ещё не сформирован: кто проходит по правилу вида, видно сразу (q по времени)
            quals = projected_qualifiers(event, round_no, in_round)
        blocks = []
        if is_field:
            # техника: один список на круг, потоки вместе (места общие по кругу)
            if official:
                rows = [r for h in in_round for r in _official_rows(event, h, competition, pbs, sbs, bench, quals)]
                rows.sort(key=row_order)
                _attach_fouls(rows, index, event, round_no)
            else:
                rows = [r for h in in_round for r in _start_rows(h, competition, pbs, sbs)]
                has_live = event.lynx_number is not None and (event.lynx_number, round_no) in index.attempts
                if manual_leads(event, round_no, index):
                    # без заявок: ручной ввод виден сразу, места посчитаны, но не утверждены; если по виду идёт и
                    # FieldLynx, онлайн по тому, что новее: ввод результатов или FieldLynx
                    rows = [r for h in in_round for r in _official_rows(event, h, competition, pbs, sbs, bench, {})]
                    rows.sort(key=row_order)
                    if status == "live":
                        _mark_on_sector(event, rows, in_round)     # кто сейчас в секторе и кто следом
                        if not any(r.get("state") == "now" for r in rows):
                            status = "unofficial"     # попыток больше ни у кого нет: вид закончился, не ждём 2 минуты
                elif has_live and round_no == live_field_round:
                    done = field_complete(group, index.field_rows.get((event.lynx_number, round_no), []))
                    # все попытки сделаны: никого «в секторе» и «следом» уже нет
                    rows = _live_field_rows(event, rows, None if done else current.get(event.lynx_number))
            blocks.append({"heat": in_round[0] if in_round else None, "label": "", "rows": rows, "live": not official and status != "start",
                           "run": None, "wind": "", "heights": _heights(rows, event) if group == "jump_v" else [],
                           "cols": range(1, 7)})
            if group == "jump_v" and not official:
                blocks[-1]["bar_now"] = _bar_now(rows, blocks[-1]["heights"])       # в технике всегда 6 попыток
        else:
            runs = {r.heat: r for r in index.runs.get((event.lynx_number, round_no), [])} if event.lynx_number else {}
            for number in sorted(runs.keys() - {h.number for h in in_round}):   # забег Lynx без забега в старте
                run = runs[number]
                blocks.append({"heat": None, "label": f"Забег {number}", "rows": _live_run_rows(run, [], bibs),
                               "run": run, "wind": run.wind, "live": True, "start": None,
                               "photo": run.photo.url if run.photo else ""})
            for heat in in_round:
                run = runs.get(heat.number)
                if official:
                    rows = _official_rows(event, heat, competition, pbs, sbs, bench, quals)
                    wind = next((i.wind for i in heat.entries.all() if i.wind is not None), None)
                    wind_text = "" if wind is None else f"Ветер {wind:+.1f}"
                elif run is not None:
                    rows = _live_run_rows(run, _start_rows(heat, competition, pbs, sbs), bibs)
                    wind_text = run.wind
                elif (event.pk, round_no) in index.manual and _has_input(heat):
                    # без заявок: введённое операторами видно сразу, как неофициальное
                    rows = _official_rows(event, heat, competition, pbs, sbs, bench, quals)
                    wind = next((i.wind for i in heat.entries.all() if i.wind is not None), None)
                    wind_text = "" if wind is None else f"Ветер {wind:+.1f}"
                    manual_heats.add(heat.pk)
                else:
                    rows = _start_rows(heat, competition, pbs, sbs)
                    wind_text = ""
                blocks.append({"heat": heat, "label": heat.label, "rows": rows, "run": run, "wind": wind_text,
                               "live": (run is not None or heat.pk in manual_heats) and not official,
                               "start": heat.start_at,
                               "photo": _heat_photo(run, heat)})
        for b in blocks:
            b["has_results"] = any(r["result"] or r["reaction"] for r in b["rows"])
            # ветер только числом: «ВЕТЕР НЕ ИЗМЕРЯЛСЯ» и пустое не показываем
            b["wind"] = b["wind"] if re.search(r"\d", b["wind"] or "") else ""
            # у забега свой статус: «Идёт» только у открытого без результатов, остальные с результатами неофициальные
            run = b["run"]
            if official:
                b["state"] = "official"
            elif run is not None and not run.finished:
                b["state"] = "live"
            elif b["heat"] is not None and b["heat"].pk in manual_heats:
                b["state"] = "live" if status == "live" else "unofficial"
            elif run is not None or (is_field and b["live"]):
                b["state"] = "live" if is_field and status == "live" else "unofficial"
            else:
                b["state"] = "start"
        now_text = ""
        if not official:
            if is_field:
                now_text = field_now(group, blocks[0]) if blocks and status == "live" else ""
            else:
                current = current_heat(blocks, status, index.active_run_id)
                for b in blocks:
                    if b is current:
                        b["state"] = "live"
                    elif b["state"] == "live":
                        # «Идёт» только у одного забега: прошедшие с результатами неофициальные, остальные ждут старта
                        b["state"] = "unofficial" if b["has_results"] else "start"
                if current is not None:
                    now_text = current["label"] or "Забег"
        if not is_field and len(blocks) > 1 and not named_finals(blocks):
            for b in blocks:
                _heat_places(b["rows"])      # в забеге свои места 1, 2, 3…; общие места только в сводной
        # Финал А и Финал Б по времени не сводятся: Финал Б занимает места после Финала А
        summary = summary_rows(blocks) if not is_field and len(blocks) > 1 and not named_finals(blocks) else []
        label = advance.round_name(event, round_no) if event.multi_round else ""
        out_rounds.append({"round": round_no, "label": label, "status": status,
                           "status_label": status_label(event, status), "review": _review(event, status),
                           "blocks": blocks, "official": official, "summary": summary,
                           "summary_n": sum(1 for r in summary if r["overall"]), "now": now_text,
                           "has_results": any(r["result"] for b in blocks for r in b["rows"])})
    if brief:
        return {"event": event, "rounds": out_rounds, "is_field": is_field}
    record = records.record_for_event(event)
    live_now = next((r for r in out_rounds if r["status"] == "live" and r["now"]), None)
    return {
        "event": event, "rounds": out_rounds,
        # строка «Сейчас» в шапке вида: какой забег, какая высота или попытка
        "now": {"text": live_now["now"], "round": live_now["label"]} if live_now else None, "is_field": is_field, "vertical": group == "jump_v",
        "record": records.shown_record_text(event), "season_best": records.season_best_text(event),
        "record_label": records.record_label(record), "season_label": records.season_label(event),
        "show_reaction": bool(group in ("run", "hurdles") and event.discipline.distance_m
                              and event.discipline.distance_m <= 400),
        "advance_lines": advance.advance_lines(event),
    }


def current_heat(blocks: list[dict], status: str, active_run_id) -> dict | None:
    """Забег, который идёт сейчас, один на круг.

    Открытый в FinishLynx забег без результатов (последний открытый) — он на дорожке.
    Иначе, пока круг идёт: первый забег без результатов после последнего забега с результатами
    (забег с введёнными результатами закончился, на дорожке следующий)."""
    for b in blocks:
        run = b["run"]
        if run is not None and not run.finished and run.pk == active_run_id:
            return b
    if status != "live":
        return None
    last = max((n for n, b in enumerate(blocks) if b["has_results"]), default=-1)
    return next((b for b in blocks[last + 1:] if not b["has_results"]), None)


def field_now(group: str, block: dict) -> str:
    """Что идёт в секторе: высота планки в высоте и шесте, номер попытки в остальной технике."""
    if group == "jump_v":
        bar = block.get("bar_now") or ""
        return f"Высота {bar}" if bar else ""
    for r in block["rows"]:
        if r.get("state") == "now":
            made = sum(1 for a in r.get("attempts") or [] if a.get("missing") or (a.get("m") or "").strip())
            return f"Попытка {made + 1}" if made < 6 else ""
    return ""


def round_leaders(event, round_no, limit: int = 3) -> list[dict]:
    """Тройка лучших круга для ленты «Последние результаты». Пока данные соревнования не менялись (версия push),
    берётся из кеша: лента есть на каждой странице онлайна, а круг для неё считается целиком."""
    from django.conf import settings
    from django.core.cache import cache

    from apps.lynx.services import push

    if not getattr(settings, "GUEST_PAGE_CACHE", True):
        return _round_leaders(event, round_no, limit)
    now = timezone.now()
    key = f"leaders:{event.pk}:{round_no}:{limit}:{push.version(event.competition_id)}:{int(now.timestamp() // 30)}"
    try:
        hit = cache.get(key)
    except Exception:  # noqa: BLE001
        hit = None
    if hit is not None:
        return hit
    leaders = _round_leaders(event, round_no, limit)
    try:
        cache.set(key, leaders, 60)
    except Exception:  # noqa: BLE001
        pass
    return leaders


def _round_leaders(event, round_no, limit: int = 3) -> list[dict]:
    view = event_view(event, brief=True)
    block_rows = [r for rd in view["rounds"] if rd["round"] == round_no for b in rd["blocks"] for r in b["rows"]]
    blocks = [b for rd in view["rounds"] if rd["round"] == round_no for b in rd["blocks"]]
    if not view["is_field"] and len(blocks) > 1 and named_finals(blocks):
        # Финал А, затем Финал Б: тройка из Финала А, даже если в Финале Б время лучше
        ranked = [(n, r) for n, b in enumerate(blocks) for r in b["rows"]
                  if r["place"] and r["result"] and r["result"] not in ("DNS", "DNF", "DQ", "NM")]
        ranked.sort(key=lambda item: (item[0], item[1]["place"]))
        return [r for _, r in ranked][:limit]
    if not view["is_field"] and len(blocks) > 1:
        # несколько забегов: три лучших времени по всем забегам, место общее
        return [{**r, "place": r["overall"]} for r in summary_rows(blocks) if r["overall"]][:limit]
    ranked = [r for r in block_rows if r["place"] and r["result"] and r["result"] not in ("DNS", "DNF", "DQ", "NM")]
    ranked.sort(key=lambda r: r["place"])
    if not ranked and not view["is_field"]:
        # время есть, а мест ещё нет (ручной ввод до расстановки мест): тройка по времени, а не пустая карточка
        return [{**r, "place": r["overall"]} for r in summary_rows(blocks) if r["overall"]][:limit]
    return ranked[:limit]
