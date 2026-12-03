# Обращение: тренер Орловской Арины (2013, г.Минск) — Курицына Ю.В., а на портале Чипизубов А.В. Только чтение.
from apps.athletes.models import Athlete, Coach

DRY = True

for a in Athlete.objects.filter(last_name__iexact="Орловская", first_name__iexact="Арина"):
    print("ATHLETE", a.pk, a.last_name, a.first_name, a.middle_name, a.birth_date, a.region, "school:", a.school)
    print("  coaches_text:", repr(a.coaches_text))
    print("  coaches:", [(c.pk, str(c), c.region_id, c.school_id) for c in a.coaches.all()])
    print("  current:", [(c.pk, str(c)) for c in a.current_coaches.all()])
    for r in a.change_requests.all():
        print("  CHANGE_REQ", r.pk, r.status, r.created_at, r.changes)
for q in ("Курицын", "Чипизуб"):
    for c in Coach.objects.filter(last_name__istartswith=q):
        print("COACH", c.pk, str(c), "region:", c.region, "school:", c.school, "athletes:", c.athletes.count(),
              "current:", c.current_athletes.count())
