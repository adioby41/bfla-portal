# Обращение №12, продолжение (04.12.2026, ответ Димы): ошибочные записи тренеров объединить с правильными.
# «Сафронниковой Н.В.» (Coach 5086, Мальцев Дмитрий) -> Сафронникова Н.В. (31).
# «Сафронниковы» (Coach 257, Лебеденко Денис) -> это оба: Сафронников Л.И. (111) и Сафронникова Н.В. (31).
from django.db import transaction

from apps.athletes.models import Athlete, Coach
from apps.athletes.services.coach_tools import merge_coaches

DRY = True

TEXTS = {
    35481: ("Сафронниковой Н.В.", "Сафронникова Н.В."),
    20: ("Калинина И.М.Сафронниковы", "Калинина И.М., Сафронников Л.И., Сафронникова Н.В."),
}


def show(a):
    a.refresh_from_db()
    print(f"  {a.pk} {a.last_name} {a.first_name}: text={a.coaches_text!r}\n"
          f"    все={[str(c) for c in a.coaches.all()]}\n    текущие={[str(c) for c in a.current_coaches.all()]}")


with transaction.atomic():
    leonid = Coach.objects.get(pk=111, last_name="Сафронников")
    natalia = Coach.objects.get(pk=31, last_name="Сафронникова")
    wrong_case = Coach.objects.get(pk=5086, last_name="Сафронниковой")
    plural = Coach.objects.get(pk=257, last_name="Сафронниковы")
    assert set(wrong_case.athletes.values_list("pk", flat=True)) == {35481}
    assert set(plural.athletes.values_list("pk", flat=True)) == {20}
    athletes = list(Athlete.objects.filter(pk__in=TEXTS))

    print("БЫЛО")
    for a in athletes:
        show(a)

    # «текущих» связей у ошибочных записей может не быть, но если есть — переносим
    for bad, goods in ((wrong_case, [natalia]), (plural, [leonid, natalia])):
        for a in bad.athletes.all():
            a.coaches.add(*goods)
        for a in bad.current_athletes.all():
            a.current_coaches.add(*goods)
    merge_coaches(natalia, [wrong_case, plural])

    for a in athletes:
        old, new = TEXTS[a.pk]
        assert a.coaches_text == old, (a.pk, a.coaches_text)
        a.coaches_text = new
        a.save(update_fields=["coaches_text"])

    print("СТАЛО", str(Coach.objects.get(pk=111)), "|", str(Coach.objects.get(pk=31)),
          "| остались 5086/257:", list(Coach.objects.filter(pk__in=[5086, 257]).values_list("pk", flat=True)))
    for a in athletes:
        show(a)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
