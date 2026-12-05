# Карбышев 05.12: Кукса Ярослав №619 ошибочно в «Метание молота · Девушки U16».
# Перенести в метание молота юноши U16 (последний поток, в конец), убрать у девушек, пол в карточке → M.
from django.db import transaction

from apps.competitions.models import CompetitionEvent
from apps.protocols.models import Heat, HeatEntry

DRY = True

with transaction.atomic():
    items = list(HeatEntry.objects.select_related("heat__event__discipline", "heat__event__age_group", "entry_row", "athlete")
                 .filter(heat__event__competition_id=6, entry_row__bib=619))
    for i in items:
        e = i.heat.event
        print("ДО", i.pk, i.athlete.full_name, i.athlete.sex, e.pk, e.discipline.name, e.discipline.code, e.sex,
              e.age_group.category, "поток", i.heat.round, i.heat.number, "поз", i.position,
              "рез", i.result or i.status or "-", i.attempts)
    src = [i for i in items if "молот" in i.heat.event.discipline.name.lower() and i.heat.event.sex == "F"]
    assert len(src) == 1, src
    src = src[0]
    a = src.athlete
    assert a.last_name.startswith("Кукса"), a.last_name
    print("result=", repr(src.result), "status=", repr(src.status), "value=", src.result_value)
    assert src.result in ("", "DNS") and src.result_value is None and not any(x.get("m") for x in src.attempts), "уже есть попытки"
    cands = list(CompetitionEvent.objects.select_related("discipline", "age_group")
                 .filter(competition_id=6, sex="M", age_group__category="U16", discipline__name__icontains="молот"))
    for c in cands:
        print("КАНДИДАТ", c.pk, c.discipline.name, c.discipline.code, c.age_group, [(h.round, h.number, h.entries.count()) for h in c.heats.all()])
    assert len(cands) == 1, cands
    dst = cands[0]
    assert not HeatEntry.objects.filter(heat__event=dst, athlete=a).exists(), "уже есть у юношей"
    heats = list(dst.heats.all())
    main_round = max(h.round for h in heats)
    heat = max((h for h in heats if h.round == main_round), key=lambda h: h.number)
    pos = max(heat.entries.values_list("position", flat=True), default=0) + 1
    row = src.entry_row
    old_event = row.event_id
    if HeatEntry.objects.filter(entry_row=row).exclude(pk=src.pk).exists():
        print("ВНИМАНИЕ: строка заявки используется ещё где-то")
    row.event = dst
    row.save(update_fields=["event"])
    src.heat = heat
    src.position = pos
    src.status = ""
    src.result = ""
    src.status_note = ""
    src.save(update_fields=["heat", "position", "status", "status_note", "result"])
    if a.sex != "M":
        print("пол в карточке", a.sex, "→ M")
        a.sex = "M"
        a.save(update_fields=["sex"])
    for h in Heat.objects.filter(event_id__in=[old_event, dst.pk]):
        print("ПОСЛЕ", h.event.discipline.name, h.event.sex, h.round, h.number,
              [(i.position, i.entry_row.bib, i.athlete.last_name, i.status) for i in h.entries.order_by("position")])
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН")
