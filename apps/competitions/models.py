from django.db import models


class Discipline(models.Model):
    """Справочник дисциплин. Пол пустой: дисциплина общая для мужчин и женщин."""

    class Group(models.TextChoices):
        RUN = "run", "Бег"
        HURDLES = "hurdles", "Барьерный бег"
        STEEPLE = "steeple", "Стипль-чез"
        WALK = "walk", "Спортивная ходьба"
        JUMP_HORIZONTAL = "jump_h", "Прыжки в длину и тройной"
        JUMP_VERTICAL = "jump_v", "Прыжки в высоту и с шестом"
        THROW = "throw", "Метания"
        COMBINED = "combined", "Многоборье"
        RELAY = "relay", "Эстафета"

    class Unit(models.TextChoices):
        TIME = "time", "Время"
        DISTANCE = "distance", "Метры"
        POINTS = "points", "Очки"

    class Sex(models.TextChoices):
        MALE = "M", "Мужчины"
        FEMALE = "F", "Женщины"

    code = models.SlugField("код", max_length=30, unique=True)
    name = models.CharField("название", max_length=100)
    short_name = models.CharField("короткое название (как в судейском Excel)", max_length=30, blank=True)
    group = models.CharField("группа", max_length=10, choices=Group.choices)
    unit = models.CharField("единица результата", max_length=10, choices=Unit.choices)
    sex = models.CharField("пол", max_length=1, choices=Sex.choices, blank=True)
    distance_m = models.PositiveIntegerField("дистанция, м", null=True, blank=True)
    indoor = models.BooleanField("проводится в манеже", default=True)
    outdoor = models.BooleanField("проводится на стадионе", default=True)
    # Вес снаряда или высота барьера по группам, свободным текстом: «М: 7,26 кг; U18: 5 кг»
    implement = models.CharField("снаряд / барьеры", max_length=200, blank=True)
    lynx_code = models.CharField("код Lynx", max_length=10, blank=True)
    sort_order = models.PositiveSmallIntegerField("порядок", default=100)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name = "дисциплина"
        verbose_name_plural = "дисциплины"

    def __str__(self):
        return self.name

    @property
    def lower_is_better(self) -> bool:
        return self.unit == self.Unit.TIME
