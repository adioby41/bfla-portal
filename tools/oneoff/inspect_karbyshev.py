# Только чтение: возрастные группы и виды соревнования №6 (турнир памяти Карбышева).
from apps.competitions.models import Competition

DRY = True

c = Competition.objects.get(pk=6)
print("COMP", c.pk, c.name, c.season, c.start_date, c.end_date, c.city, "indoor" if c.is_indoor else "outdoor")
for g in c.age_groups.all():
    print("GROUP", g.pk, g.category, g.birth_year_from, g.birth_year_to, str(g))
for e in c.events.select_related("discipline", "age_group").order_by("age_group__category", "sex", "discipline__sort_order"):
    d = e.discipline
    print("EVENT", e.pk, e.age_group.category, e.sex, d.code, "|", d.name, "|", d.unit, d.group, d.implement)
