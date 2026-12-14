# Выгрузка пар «Правки → Дубли» для разбора. Только чтение.
DRY = True

from collections import Counter
from apps.athletes.services import merge as ms
from apps.athletes.models import ProtocolResult

pairs = ms.candidate_pairs(None, limit=1000)
print("ПАР:", len(pairs), Counter(p.kind for p in pairs))


def info(a):
    pr = ProtocolResult.objects.filter(athlete=a)
    years = sorted({d.year for d in pr.values_list("date", flat=True)})
    discs = Counter(pr.values_list("discipline__name", flat=True)).most_common(4)
    comps = list(a.entry_rows.values_list("entry__competition__name", "event__discipline__name")[:4])
    last = list(pr.order_by("-date").values_list("date", "competition", "discipline__name", "result")[:2])
    return (f"{a.pk}: {a.last_name} {a.first_name} {a.middle_name} | {a.sex} {a.birth_date} | {a.region}"
            f"{'/' + str(a.region2) if a.region2_id else ''} | шк {a.school or ''} | тр {a.coaches_text} | {a.status}"
            f" | прежн {a.former_names} | заявок {a.entry_rows.count()} забегов {a.heat_entries.count()} "
            f"ЛР {a.personalbests.count()} архив {pr.count()} годы {years[:1]}-{years[-1:]} | виды {discs} "
            f"| портал {comps} | послед {last}")


for p in pairs:
    print("=" * 60)
    print("ПАРА", p.kind, p.first.pk, p.second.pk)
    print("  A", info(p.first))
    print("  B", info(p.second))
print("DRY", DRY)
