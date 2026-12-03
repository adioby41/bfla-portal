# Обращение №12 (03.12.2026): Луценко Янина, лишний тренер «Сафронникова Л.И.». Только чтение.
from django.db.models import Q

from apps.athletes.models import Athlete, Coach

DRY = True


def show_coach(c):
    print(f"  Coach {c.pk}: {str(c)!r} | {c.last_name!r} {c.first_name!r} {c.middle_name!r} | "
          f"school={c.school_id} region={c.region_id} | athletes={c.athletes.count()} "
          f"current={c.current_athletes.count() if hasattr(c, 'current_athletes') else '?'}")


for a in Athlete.objects.filter(last_name="Луценко", first_name="Янина"):
    print("ATHLETE", a.pk, a.birth_date, repr(a.coaches_text))
    print(" coaches:", [(c.pk, str(c)) for c in a.coaches.all()])
    print(" current:", [(c.pk, str(c)) for c in a.current_coaches.all()])

print("COACHES")
for c in Coach.objects.filter(Q(last_name__istartswith="Сафронник") | Q(last_name__istartswith="Сапежко")
                               | Q(last_name__istartswith="Сайронник")):
    show_coach(c)
    for a in c.athletes.all()[:60]:
        print(f"    - {a.pk} {a.last_name} {a.first_name} {a.birth_date} cur={a.current_coaches.filter(pk=c.pk).exists()} "
              f"text={a.coaches_text!r}")
