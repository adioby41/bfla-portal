# Справочник дисциплин и образец загруженного протокола для разборщика (только чтение)
from apps.athletes.models import ProtocolResult
from apps.competitions.models import Discipline

DRY = True
print("DISC_BEGIN")
for d in Discipline.objects.order_by("code"):
    print(f"D\t{d.code}\t{d.name}\t{d.group}\t{d.unit}\t{d.sex}\t{d.distance_m}\t{d.short_track}")
for src in ("2025__май__Минск 08-09.pdf", "2025__декабрь__Гродненская 09-10.pdf"):
    for r in ProtocolResult.objects.filter(source=src).select_related("athlete", "discipline").order_by("discipline__code", "round", "place"):
        print(f"R\t{src}\t{r.athlete.last_name}\t{r.athlete.first_name}\t{r.athlete.birth_date}\t{r.discipline.code}\t{r.result}\t{r.value}\t{r.wind}\t{r.date}\t{r.round}\t{r.place}\t{r.implement}\t{r.event_label}\t{r.competition}")
print("DISC_END")
