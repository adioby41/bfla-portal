# Пары «Дубли» с результатами обоих профилей в JSON для разбора. Только чтение.
DRY = True

import json
from apps.athletes.services import merge as ms
from apps.athletes.models import ProtocolResult


def card(a):
    pr = ProtocolResult.objects.filter(athlete=a).order_by("date")
    return {
        "id": a.pk, "last": a.last_name, "first": a.first_name, "middle": a.middle_name, "sex": a.sex,
        "bd": str(a.birth_date), "region": str(a.region), "region2": str(a.region2 or ""), "school": str(a.school or ""),
        "coaches": a.coaches_text, "former": a.former_names, "status": a.status, "created": str(a.created_at.date()),
        "entries": a.entry_rows.count(), "heats": a.heat_entries.count(), "pb": a.personalbests.count(),
        "docs": sum(getattr(a, r).count() for r in ("documents",) if hasattr(a, r)),
        "res": [[str(d), disc, res, comp[:70]] for d, disc, res, comp in
                pr.values_list("date", "discipline__name", "result", "competition")],
    }


for p in ms.candidate_pairs(None, limit=1000):
    print("J " + json.dumps({"kind": p.kind, "a": card(p.first), "b": card(p.second)}, ensure_ascii=False))
print("DRY", DRY)
