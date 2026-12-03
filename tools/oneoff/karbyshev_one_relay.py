# Турнир Карбышева (№6): одна эстафета 4×200 м на пол, как в расписании. Удаляет эстафеты 2 группы (U16),
# если в них нет участников и забегов; эстафеты 1 группы (U18) остаются.
from django.db import transaction

from apps.competitions.models import CompetitionEvent
from apps.entries.models import EntryRow

DRY = True

with transaction.atomic():
    for e in CompetitionEvent.objects.filter(competition_id=6, discipline__code="relay-4x200-sh").select_related("age_group"):
        rows = EntryRow.objects.filter(event=e).count()
        heats = e.heats.count()
        print("RELAY", e.pk, e.age_group.category, e.sex, e.start_at, "строк заявок:", rows, "забегов:", heats)
        if e.age_group.category == "U16":
            if rows or heats:
                print("  НЕ УДАЛЯЮ: есть участники или забеги")
            else:
                e.delete()
                print("  удалена")
    left = list(CompetitionEvent.objects.filter(competition_id=6, discipline__code="relay-4x200-sh")
                .values_list("pk", "age_group__category", "sex"))
    print("ОСТАЛИСЬ", left)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
