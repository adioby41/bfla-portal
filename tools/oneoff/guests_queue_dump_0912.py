# Выгрузка очереди «Правки → Из онлайна» (участники без карточки) для разбора. Только чтение.
DRY = True

from apps.athletes.services import guests as gs
from apps.athletes.models import Athlete
from apps.protocols.models import HeatEntry

q = list(gs.queue())
print("В ОЧЕРЕДИ:", len(q))
for comp in gs.competitions_in_queue():
    print("СОРЕВНОВАНИЕ", comp.pk, comp, comp.start_date, "test" if comp.is_test else "")
for g in q:
    ex = gs.exact_match(g)
    print("=" * 60)
    print(f"G {g.pk} | {g.last_name} {g.first_name} {g.middle_name} | {g.sex} | год {g.birth_year} | bd {g.birth_date} "
          f"| регион {g.region} | создан {g.created_at:%d.%m %H:%M} | точное={ex.pk if ex else '-'}")
    print("  команды:", gs.teams(g))
    for r in gs.starts(g):
        hs = list(HeatEntry.objects.filter(entry_row=r).select_related("heat"))
        res = "; ".join(f"{h.place or ''} {h.result or h.status} {h.note}".strip() for h in hs)
        print(f"  старт: [{r.entry.competition_id}] {r.entry.competition} {r.entry.competition.start_date} | "
              f"{r.event.short_label} | {r.team} | {r.participation} | {res}")
    for c in gs.candidates(g):
        a = c.athlete
        print(f"  кандидат {a.pk}: {a.last_name} {a.first_name} {a.middle_name} {a.birth_date} | {a.region} "
              f"| {a.school or ''} | {a.coaches_text} | {a.status} | {c.note} | strong={c.strong}")
    # шире: та же фамилия без учёта пола/года, имя целиком (е/ё), или имя-фамилия наоборот
    extra = (Athlete.objects.exclude(status=Athlete.Status.GUEST).exclude(pk__in=[c.athlete.pk for c in gs.candidates(g)])
             .filter(last_name__iexact=g.first_name, first_name__iexact=g.last_name)[:3])
    for a in extra:
        print(f"  НАОБОРОТ {a.pk}: {a.last_name} {a.first_name} {a.birth_date} {a.region} {a.sex}")
print("DRY", DRY)
