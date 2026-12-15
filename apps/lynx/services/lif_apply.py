"""Результаты из файла .lif (резервный канал FinishLynx) в результаты забегов.

Файл привязывается к забегу по номеру вида Lynx, кругу и номеру забега (ev, rd, ht из шапки),
спортсмены находятся по нагрудному номеру. Места и разряды считаются теми же правилами, что при ручном вводе."""

from dataclasses import dataclass, field

from apps.competitions.models import Competition
from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import results_apply
from apps.protocols.services.results import split_by_thousandths

from .lif import parse_lif


@dataclass
class LifReport:
    name: str
    applied: int = 0
    errors: list[str] = field(default_factory=list)
    skipped: bool = False


# NH (no height) в FinishLynx — то же, что NM (нет результата), а не дисквалификация
STATUS_MAP = {"NH": "NM"}


def apply_lif(competition: Competition, name: str, content: bytes) -> LifReport:
    report = LifReport(name)
    lif = parse_lif(content)
    if lif is None:
        report.skipped = True  # нулевая проверка или пустой файл
        return report
    heat = (Heat.objects.filter(event__competition=competition, event__lynx_number=lif.event, round=lif.round,
                                number=lif.heat).select_related("event__discipline", "event__age_group").first())
    if heat is None:
        from apps.protocols.services import combined_parts

        found = combined_parts.locate(competition, lif.event)
        if found is not None:                               # вид многоборья (9401, 9402, …)
            event, index = found
            rows = [{"bib": r.bib, "status": STATUS_MAP.get(r.status, r.status), "time": r.time,
                     "reaction": r.reaction if r.reaction and r.reaction > 0 else None} for r in lif.rows]
            res = combined_parts.apply_track_rows(event, index, rows, lif.wind, "lif", heat=lif.heat)
            report.applied = res["applied"]
            report.errors += [f"№ {b}: нет в многоборье" for b in res["unmatched"]]
            return report
        report.errors.append(f"нет забега: вид {lif.event}, круг {lif.round}, забег {lif.heat}")
        return report
    from apps.protocols.services import approval
    from apps.protocols.services.start_lists import joint_heats

    if approval.locked(heat.event, heat.round):
        report.errors.append(f"вид {lif.event} утверждён: файл не применён (для правки — «Пересмотр»)")
        return report
    together = joint_heats(heat)                # общий старт нескольких видов: один забег в Lynx
    entries = {e.entry_row.bib: e for e in HeatEntry.objects.filter(heat__in=together)
               .select_related("entry_row", "athlete") if e.entry_row.bib}
    changed = []
    split = split_by_thousandths({row.bib: row.time for row in lif.rows if not row.status and row.time is not None})
    for row in lif.rows:
        entry = entries.get(row.bib)
        if entry is None:
            report.errors.append(f"№ {row.bib} {row.last_name}: нет в забеге")
            continue
        if row.status:
            known = {c for c, _ in HeatEntry.Status.choices}
            entry.status = STATUS_MAP.get(row.status, row.status if row.status in known else "DQ")
            entry.result_value = None
        elif row.time is not None:
            entry.status = ""
            entry.result_value = row.time
            entry.thousandths = row.bib in split      # равны в сотых: печатаются тысячные
        else:
            report.errors.append(f"№ {row.bib} {row.last_name}: нет времени")
            continue
        entry.reaction = row.reaction if row.reaction and row.reaction > 0 else None
        entry.wind = lif.wind
        entry.save(update_fields=["status", "result_value", "reaction", "wind", "thousandths"])
        changed.append(entry)
        report.applied += 1
    if changed:
        for event in {e.heat.event_id: e.heat.event for e in changed}.values():
            results_apply.recompute_event(event)
    return report
