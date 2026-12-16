# Исправления по сверке результатов 09.12.2026 (только явные случаи). DRY = True — пробный прогон с откатом.
# 1) Карбышев: 15 участников технических видов с тремя/всеми заступами без статуса -> NM, перенос вида в карточки заново.
# 2) ЧРБ 2024 (стадион, 29.06.2024): 200 м записаны как «200 м манеж» (18 строк) -> 200 м.
# 3) Дубль архива ОДМ Могилёвской области 2018: #1135 (протокол многоборья) присоединить к #1364.
from django.db import transaction

from apps.athletes.models import ArchiveCompetition, ProtocolResult
from apps.athletes.services.portal_results import sync_event
from apps.athletes.services.protocol_results import rebuild_bests
from apps.competitions.models import CompetitionEvent, Discipline
from apps.protocols.models import HeatEntry

DRY = True

with transaction.atomic():
    # 1
    he = list(HeatEntry.objects.filter(heat__event__competition_id=6, result_value=None, status="")
              .select_related("athlete", "heat__event__discipline"))
    events = set()
    for h in he:
        marks = h.attempts.values() if isinstance(h.attempts, dict) else [a.get("m", "") for a in h.attempts]
        tried = [m for m in marks if m]
        ok = tried and all(set(m) <= set("X-r") for m in tried)
        print(f"1. {'NM' if ok else 'ПРОПУСК'} {h.athlete} {h.heat.event.discipline.name} попытки={list(marks)}")
        if ok:
            h.status = "NM"
            h.save(update_fields=["status"])
            events.add(h.heat.event_id)
    for e in CompetitionEvent.objects.filter(pk__in=events):
        print("   перенос в карточки:", e.pk, dict(sync_event(e)))

    # 2
    d200 = Discipline.objects.get(code="run-200")
    qs = ProtocolResult.objects.filter(source="2024__июнь__BLR_Championships_Outdoor_2024.pdf", discipline__code="run-200-sh")
    ids = list(qs.values_list("athlete_id", flat=True))
    moved = dup = 0
    for r in qs:
        if ProtocolResult.objects.filter(athlete_id=r.athlete_id, discipline=d200, date=r.date, result=r.result,
                                         round=r.round).exists():
            r.delete()  # такой же результат на 200 м уже есть (например, из WA)
            dup += 1
        else:
            r.discipline = d200
            r.save(update_fields=["discipline"])
            moved += 1
    print(f"2. 200 м манеж -> 200 м: перенесено {moved}, уже было на 200 м (дубль убран) {dup}")

    # 3
    a, b = ArchiveCompetition.objects.filter(pk=1135).first(), ArchiveCompetition.objects.filter(pk=1364).first()
    if a and b:
        n = ProtocolResult.objects.filter(archive_competition=a).update(archive_competition=b,
                                                                         competition=b.name)
        b.sources = "\n".join(sorted(set(b.sources.split("\n")) | set(a.sources.split("\n"))))
        b.results = ProtocolResult.objects.filter(archive_competition=b).count()
        b.athletes = ProtocolResult.objects.filter(archive_competition=b).values("athlete").distinct().count()
        b.edited = True
        b.save()
        a.delete()
        print(f"3. #1135 -> #1364: строк {n}, теперь {b.results}")

    print("ЛР/СБ:", dict(rebuild_bests(ids)))
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: откат")
    else:
        print("ЗАПИСАНО")
