# Турнир Карбышева (№6): стартовые эстафет 4×200 м 04.12.2026 по фото протоколов.
# Соревнование без заявок: участник эстафеты это команда (open_start.relay_team), состав пишем в поле «команда».
from django.db import transaction

from apps.competitions.models import CompetitionEvent
from apps.entries.services import open_start

DRY = True
RELAYS = {
    "M": [
        (1, 2, "Слоним ДЮСШ 1", "Соколовский, Турлай, Конон, Ефимов"),
        (1, 3, "Могилев", "Чиканов, Андреянов, Никитин, Дроздов"),
        (1, 4, "Выборг СШОР Фаворит", "Исломов, Красильников, Гарабажий, Пшеничнов"),
        (2, 2, "Брест БОЦСДЮШОР проф.", "Шостачук, Бакун, Пашкевич, Кравчук"),
        (2, 3, "Брест", "Юрченко, Федорако, Домбровский, Кобринец"),
        (2, 4, "Минск РГУОР", "Утовка, Кучук, Желток, Бондарь"),
        (3, 2, "Минская обл.", "Рогач, Деруго, Хацкевич, Гурук"),
        (3, 3, "Могилев МогОЦОР", "Белоусов, Заулицкий, Воложанин, Сидорович, Булавко"),
    ],
    "F": [
        (1, 2, "Плещеницы", "Бруй, Крупская, Сущик, Кушнер"),
        (1, 3, "Могилев Динамо", "Подрябинкина, Шутова, Бубелёва, Самышева"),
        (1, 4, "Гродно СДЮШОР 2", "Шапурко, Ващило, Радюк, Рязанова"),
        (2, 2, "Выборг СШОР Фаворит", "Нестерова, Шевчук, Богомазова, Воробьёва, Малижонок"),
        (2, 3, "Брест БОЦСДЮШОР проф.", "Гутик, Карчевская, Наумчик, Ломоносова"),
        (2, 4, "Минск РГУОР", "Кнотько, Юхновец, Бабич, Козел"),
        (3, 2, "Тула", "Воронкевич, Макарова, Анищенко, Костина"),
        (3, 3, "Брест ЦОР", "Ребковец, Чеботкова, Мороз, Тыминская"),
        (3, 4, "Гродно УОР", "Романова, Семчишина, Ланцевич, Ерёмина"),
        (4, 2, "Могилев", "Гриневич, Азарко, Мачекина, Радачинская"),
        (4, 3, "Гомельская область", "Ермоленко А., Ермоленко К., Балащенко, Папинова"),
    ],
}

with transaction.atomic():
    for sex, teams in RELAYS.items():
        event = CompetitionEvent.objects.get(competition_id=6, discipline__code="relay-4x200-sh", sex=sex)
        print("\n==", event.pk, event.age_group.category, sex, event.start_at, "забегов было", event.heats.count())
        assert not any(i for h in event.heats.all() for i in h.entries.all()), "в эстафете уже есть участники"
        for heat, lane, name, members in teams:
            open_start.add_participant(event, open_start.relay_team(name, event), team=members, heat=heat, lane=lane)
        open_start.normalize_rounds(event)
        for h in event.heats.all():
            print(f"  {h.label} {h.start_at}: " + "; ".join(
                f"{i.position} {i.athlete.last_name} ({i.entry_row.team})" for i in h.entries.order_by("position")))
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН")
