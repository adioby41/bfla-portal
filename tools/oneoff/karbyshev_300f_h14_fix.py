# Карбышев 05.12, 300 м девушки U16, забег 14 — по бумажному протоколу (фото Димы):
# дор.1 Тищенко Алеся №32, дор.2 Облаушко Дарья №274, дор.3 Коноволюк Ксения №31, дор.4 Скарубо Ксения №502.
# Плечко №109 в этом забеге на бумаге нет — убираем её из 300 м.
# Результаты на бумаге: 48.22 (4 м.), 47.03 (1), 47.19 (2), 47.26 (3) по дорожкам 1-4.
# Оператор ввёл 48.22 Облаушко, 47.03 Плечко, 47.26 Скарубо. FIX_RESULTS=True — расставить как на бумаге.
from django.db import transaction

from apps.athletes.models import Athlete
from apps.competitions.models import CompetitionEvent
from apps.entries.models import EntryRow
from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import results_apply
from apps.protocols.services.results_apply import parse_time

DRY = True
FIX_RESULTS = True
PAPER = {1: (32, 18533, "48.22"), 2: (274, None, "47.03"), 3: (31, 55224, "47.19"), 4: (502, None, "47.26")}


def show(tag, heat):
    for i in heat.entries.select_related("athlete", "entry_row").order_by("position"):
        print(tag, "дор", i.position, "№", i.entry_row.bib, i.athlete.full_name, "рез", repr(i.result), i.result_value, i.status, "место", i.place)


with transaction.atomic():
    e = CompetitionEvent.objects.get(competition_id=6, discipline__code="run-300-sh", sex="F", age_group__category="U16")
    heat = Heat.objects.get(event=e, round=1, number=14)
    show("ДО", heat)
    plechko = HeatEntry.objects.get(heat=heat, entry_row__bib=109)
    tmpl = plechko.entry_row
    assert tmpl.athlete.last_name == "Плечко"
    # убрать Плечко из 300 м (строка 60 м у неё отдельная)
    print("удаляю Плечко", plechko.pk, plechko.result, "строка", tmpl.pk)
    plechko.delete()
    tmpl.delete()
    for lane, (bib, ath_id, _res) in PAPER.items():
        if ath_id is None:
            continue
        a = Athlete.objects.get(pk=ath_id)
        assert not HeatEntry.objects.filter(heat__event=e, athlete=a).exists(), a
        row = EntryRow.objects.create(entry=tmpl.entry, athlete=a, event=e, participation=tmpl.participation,
                                      status=tmpl.status, bib=bib, team="Брест, ЦОР")
        HeatEntry.objects.create(heat=heat, entry_row=row, athlete=a, position=lane)
        print("добавлена", a.full_name, "№", bib, "дор", lane)
    if FIX_RESULTS:
        for lane, (bib, _a, res) in PAPER.items():
            i = HeatEntry.objects.get(heat=heat, position=lane)
            assert i.entry_row.bib == bib, (lane, i.entry_row.bib)
            i.result_value = parse_time(res)
            i.status = ""
            i.save(update_fields=["result_value", "status"])
    results_apply.recompute_event(e)
    show("ПОСЛЕ", heat)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН")
