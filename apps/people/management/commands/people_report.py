"""Сводка по карточкам людей: сколько связано само, сколько пар в «Правках». Без персональных данных."""

from collections import Counter

from django.core.management.base import BaseCommand
from django.db.models import Count

from apps.athletes.models import Athlete, Coach
from apps.people.models import Person, PersonMatch


class Command(BaseCommand):
    help = "Цифры по карточкам людей"

    def handle(self, *args, **opts):
        people = Person.objects.filter(merged_into__isnull=True).annotate(
            a=Count("athletes", distinct=True), c=Count("coaches", distinct=True))
        w = self.stdout.write
        w(f"Спортсменов: {Athlete.objects.count()}, без карточки: {Athlete.objects.filter(person__isnull=True).count()}")
        w(f"Тренеров: {Coach.objects.count()}, без карточки: {Coach.objects.filter(person__isnull=True).count()}")
        w(f"Карточек людей: {people.count()}")
        w(f"  спортсмен и тренер в одной карточке: {people.filter(a__gt=0, c__gt=0).count()}")
        w(f"  несколько записей тренера в одной: {people.filter(c__gt=1).count()}")
        w(f"  несколько записей спортсмена в одной: {people.filter(a__gt=1).count()}")
        reasons = Counter(PersonMatch.objects.filter(status="open").values_list("reason", flat=True))
        w(f"Пар в «Правках»: {sum(reasons.values())}")
        for reason, n in reasons.most_common():
            w(f"  {reason}: {n}")
