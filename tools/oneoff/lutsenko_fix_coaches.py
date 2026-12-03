# Обращение №12 (03.12.2026): у Луценко Янины (pk 304) лишний тренер «Сафронникова Л.И.» (Coach 267),
# гибрид Сафронникова Л.И. (Coach 111) и Сафронниковой Н.В. (Coach 31).
# Coach 267 объединяем в 111 (его ученики Карпович Никита и Трубач Роман переходят к Сафронникову Л.И.),
# строку «как в заявке» у этих троих правим, чтобы link_coaches не создал гибрид снова.
# Тренерам 111 и 31 пишем полные имя и отчество. Других тренеров не убираем.
from django.db import transaction

from apps.athletes.models import Athlete, Coach
from apps.athletes.services.coach_tools import merge_coaches

DRY = True

TEXTS = {
    304: ("бр.СафронниковаЛ.И.,СапежкоА.Г.", "Сафронников Л.И., Сафронникова Н.В., Сапежко А.Г."),
    30873: ("Грицевич В.К., СафронниковаЛ.И.", "Грицевич В.К., Сафронников Л.И."),
    31287: ("СафронниковаЛ.И., Губич О.И.", "Сафронников Л.И., Губич О.И."),
}


def show(a):
    a.refresh_from_db()
    print(f"  {a.pk} {a.last_name} {a.first_name}: text={a.coaches_text!r}\n"
          f"    все={[str(c) for c in a.coaches.all()]}\n    текущие={[str(c) for c in a.current_coaches.all()]}")


with transaction.atomic():
    leonid = Coach.objects.get(pk=111, last_name="Сафронников")
    natalia = Coach.objects.get(pk=31, last_name="Сафронникова")
    hybrid = Coach.objects.get(pk=267, last_name="Сафронникова", first_name="Л", middle_name="И")
    assert not hybrid.current_athletes.exists()
    athletes = list(Athlete.objects.filter(pk__in=TEXTS))
    assert {a.pk for a in athletes} == set(TEXTS) == set(hybrid.athletes.values_list("pk", flat=True))

    print("БЫЛО")
    for a in athletes:
        show(a)

    merge_coaches(leonid, [hybrid], first="Леонид", middle="Игоревич")
    natalia.first_name, natalia.middle_name = "Наталья", "Вячеславовна"
    natalia.save(update_fields=["first_name", "middle_name"])
    for a in athletes:
        old, new = TEXTS[a.pk]
        assert a.coaches_text == old, (a.pk, a.coaches_text)
        a.coaches_text = new
        a.save(update_fields=["coaches_text"])

    print("СТАЛО", str(Coach.objects.get(pk=111)), "|", str(Coach.objects.get(pk=31)),
          "| Coach 267 есть:", Coach.objects.filter(pk=267).exists())
    for a in athletes:
        show(a)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
