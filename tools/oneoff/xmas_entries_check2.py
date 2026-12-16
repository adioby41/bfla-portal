# Рождественские старты: доп. поиск спорных людей из заявки (только чтение).
from django.db.models import Q

from apps.athletes.models import Athlete

DRY = True
Q_ = [("Крупская", "F", "2009-12-18"), ("Гайдель", "M", "2010-10-23"), ("Захарова", "F", "2008-06-09"),
      ("Буцкий", "M", "2009-05-21"), ("Крапивницкий", "M", "2010-01-29"), ("Гавриченко", "M", "2009-08-11"),
      ("Захаров", "M", "2007-08-31"), ("Смаглий", "F", "2004-02-24"), ("Денисевич", "M", "2007-04-15"),
      ("Перов", "M", "2009-12-18"), ("Кучук", "M", "2010-06-13")]
for last, sex, bd in Q_:
    print("==", last, sex, bd)
    for a in Athlete.objects.filter(Q(last_name__icontains=last[:-2]) | Q(birth_date=bd, sex=sex) |
                                    Q(former_names__icontains=last[:-2])).select_related("region", "school")[:40]:
        print("  ", a.pk, a.status, a.last_name, a.first_name, a.sex, a.birth_date, a.last_name_lat, a.first_name_lat,
              a.region.name, a.school.name if a.school_id else "", a.coaches_text, a.protocol_results.count())
