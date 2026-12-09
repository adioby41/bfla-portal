# Турнир Карбышева (№6), решение Димы 09.12.2026 «исправить оба пункта»:
# 1) 60 м с/б юноши 2 гр. (вид 179) бежали 91,4 см → implement «91,4 см», разряд по нормам «юн. 18 лет»;
# 2) карточкам «Без принадлежности» из загрузки стартовых: белорусам область, россиянам «Россия»;
# затем пересчёт разрядов всех видов турнира (только поле rank, места и результаты не трогаются).
from django.db import transaction

from apps.accounts.models import Region
from apps.athletes.models import Athlete
from apps.competitions.models import CompetitionEvent
from apps.protocols.models import HeatEntry
from apps.protocols.services import results_apply
from apps.scoring.services import ranks

DRY = True

BY = {  # pk: (область по протоколу, город в протоколе)
    55217: "Брест", 55224: "Брест", 55221: "Брест", 55216: "Брест", 55228: "Брест", 55225: "Брест", 55319: "Брест",
    55214: "Брест", 55239: "Брест", 55322: "Брест", 55320: "Брест", 55270: "Брест", 55303: "Брест", 55307: "Брест",
    55255: "Брест", 55244: "Брест", 55246: "Брест", 55272: "Брест", 55243: "Брест",
    55219: "Минская", 55223: "Минская",
    55218: "г.Минск", 55323: "г.Минск", 54630: "г.Минск", 55308: "г.Минск",
    54652: "Могил", 55241: "Могил", 55275: "Могил",
    54670: "Гродн", 54592: "Гродн",
    55261: "Гомел",
}
RU = [54664, 55060, 55079, 55082, 55099, 55212, 55215, 55222, 55226, 55227, 55229, 55230, 55231, 55232, 55233, 55234,
      55235, 55236, 55237, 55238, 55240, 55242, 55245, 55247, 55248, 55249, 55250, 55251, 55252, 55253, 55254, 55256,
      55257, 55258, 55259, 55260, 55262, 55263, 55264, 55265, 55266, 55267, 55268, 55269, 55271, 55273, 55274, 55276,
      55277, 55304, 55305, 55306, 55321]


def region(prefix):
    if prefix == "г.Минск":
        return Region.objects.get(kind="city")
    return Region.objects.get(kind="oblast", name__istartswith=prefix)


with transaction.atomic():
    print("Регионы:", [(r.name, r.kind) for r in Region.objects.exclude(kind="country")])
    russia = Region.objects.get(kind="country", name="Россия")
    for pk, pref in BY.items():
        a = Athlete.objects.select_related("region").get(pk=pk)
        assert a.region is None or a.region.name in ("Без принадлежности",), (pk, a.region)
        a.region = region(pref)
        a.save(update_fields=["region"])
        print("BY", pk, a.last_name, a.first_name, "→", a.region.name)
    for pk in RU:
        a = Athlete.objects.select_related("region").get(pk=pk)
        if a.region_id != russia.pk:
            assert a.region.name == "Без принадлежности", (pk, a.region)
            a.region = russia
            a.save(update_fields=["region"])
            print("RU", pk, a.last_name, a.first_name, "→ Россия")

    ev = CompetitionEvent.objects.get(pk=179)
    assert ev.competition_id == 6 and ev.discipline.code == "hurdles-60" and ev.sex == "M", ev
    ev.implement = "91,4 см"
    ev.save(update_fields=["implement"])
    has_code = hasattr(ranks, "implement_category")
    print("код implement_category на сервере:", has_code)

    changed = 0
    for e in CompetitionEvent.objects.filter(competition_id=6).select_related("discipline", "age_group", "competition"):
        items = list(HeatEntry.objects.filter(heat__event=e).select_related("athlete__region", "athlete__citizenship"))
        before = {i.pk: i.rank for i in items}
        results_apply._assign_ranks(e, items)
        if e.pk == 179 and not has_code:  # до выкладки PR — нормы 91,4 см вручную
            key = ranks.event_key(e.discipline.code, e.discipline.group, e.discipline.distance_m)
            for i in items:
                if i.rank or (not i.status and results_apply.is_belarusian(i.athlete) and i.result_value):
                    i.rank = ranks.rank_for(key, "M", "U18", i.result_value, e.competition.start_date)
        for i in items:
            if i.rank != before[i.pk]:
                changed += 1
                print("RANK", e.pk, e.discipline.code, e.sex, e.age_group.category, i.heat.round, i.athlete.last_name,
                      i.athlete.first_name, i.result, repr(before[i.pk]), "→", repr(i.rank))
                i.save(update_fields=["rank"])
    print("Изменено разрядов:", changed)
    if DRY:
        transaction.set_rollback(True)
        print("DRY: откат")
