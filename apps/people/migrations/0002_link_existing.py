"""Каждый спортсмен и тренер получает карточку человека. Точное совпадение ФИО и даты рождения связывается в одну.
Похожие пары не связываются: их собирает команда people_queue в очередь «Правки»."""

from django.db import migrations

from apps.people.services.matching import Who, key, norm


def link(apps, schema_editor):
    Person = apps.get_model("people", "Person")
    PersonLog = apps.get_model("people", "PersonLog")
    Athlete = apps.get_model("athletes", "Athlete")
    Coach = apps.get_model("athletes", "Coach")

    rows = [("athlete", a) for a in Athlete.objects.filter(person__isnull=True).order_by("pk")]
    rows += [("coach", c) for c in Coach.objects.filter(person__isnull=True).order_by("pk")]
    by_key, slot_of, people = {}, [], []
    for role, obj in rows:
        k = key(Who(obj.last_name, obj.first_name, obj.middle_name, obj.birth_date))
        if k and k in by_key:
            slot_of.append(by_key[k])
            continue
        people.append(Person(last_name=obj.last_name, first_name=obj.first_name, middle_name=obj.middle_name,
                             birth_date=obj.birth_date, sex=getattr(obj, "sex", "") or "",
                             last_norm=norm(obj.last_name)))
        slot_of.append(len(people) - 1)
        if k:
            by_key[k] = len(people) - 1
    Person.objects.bulk_create(people, batch_size=1000)

    athletes, coaches, logs = [], [], []
    for (role, obj), slot in zip(rows, slot_of):
        obj.person_id = people[slot].pk
        (athletes if role == "athlete" else coaches).append(obj)
        logs.append(PersonLog(person_id=obj.person_id, action="linked", role=role, object_id=obj.pk, auto=True,
                              note="перенос при запуске карточек людей"))
    Athlete.objects.bulk_update(athletes, ["person"], batch_size=1000)
    Coach.objects.bulk_update(coaches, ["person"], batch_size=1000)
    PersonLog.objects.bulk_create(logs, batch_size=1000)


def unlink(apps, schema_editor):
    apps.get_model("athletes", "Athlete").objects.update(person=None)
    apps.get_model("athletes", "Coach").objects.update(person=None)
    apps.get_model("people", "PersonLog").objects.all().delete()
    apps.get_model("people", "PersonMatch").objects.all().delete()
    apps.get_model("people", "Person").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [
        ("people", "0001_initial"),
        ("athletes", "0024_athlete_person_coach_person"),
    ]

    operations = [migrations.RunPython(link, unlink)]
