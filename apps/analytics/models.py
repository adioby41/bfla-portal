from django.conf import settings
from django.db import models

from apps.competitions.models import Discipline


class QualifyingStandard(models.Model):
    """Норматив отбора (на ЧЕ, ЧМ, в сборную): вид, пол, возрастная группа и результат, который надо выполнить."""

    class Group(models.TextChoices):
        U16 = "U16", "U16"
        U18 = "U18", "U18"
        U20 = "U20", "U20"
        U23 = "U23", "U23"
        SEN = "SEN", "Взрослые"

    name = models.CharField("отбор", max_length=120, help_text="Например: ЧЕ U18 2027")
    discipline = models.ForeignKey(Discipline, verbose_name="вид", on_delete=models.CASCADE, related_name="+")
    sex = models.CharField("пол", max_length=1, choices=[("M", "Мужчины"), ("F", "Женщины")])
    group = models.CharField("группа", max_length=3, choices=Group.choices, default=Group.SEN)
    result = models.CharField("норматив", max_length=20, help_text="Как в протоколе: 10.45, 1:52.30, 7.45")
    value = models.DecimalField("значение", max_digits=10, decimal_places=3, editable=False, null=True)
    season = models.PositiveSmallIntegerField("сезон отбора", help_text="Результаты какого года засчитываются")
    starts = models.DateField("даты старта: с", null=True, blank=True)
    ends = models.DateField("по", null=True, blank=True)
    window_from = models.DateField("окно норматива: с", null=True, blank=True)
    window_to = models.DateField("по", null=True, blank=True, help_text="Пусто — весь сезон")
    final_result = models.CharField("результат 8-го места", max_length=20, blank=True,
                                    help_text="Чтобы считать вероятность попасть в финал: 8-е место этого старта "
                                              "в прошлый раз, как в протоколе")
    final_value = models.DecimalField(max_digits=10, decimal_places=3, editable=False, null=True)

    class Meta:
        ordering = ["name", "sex", "discipline__sort_order"]
        verbose_name = "норматив отбора"
        verbose_name_plural = "нормативы отбора"

    def __str__(self):
        return f"{self.name}: {self.discipline} {self.get_sex_display().lower()} {self.result}"

    def save(self, *args, **kwargs):
        from apps.entries.services.validation import parse_result

        try:
            self.value = parse_result(self.result, self.discipline.unit)
        except ValueError:
            self.value = None
        try:
            self.final_value = parse_result(self.final_result, self.discipline.unit) if self.final_result else None
        except ValueError:
            self.final_value = None
        super().save(*args, **kwargs)


class AthleteSeason(models.Model):
    """Витрина: спортсмен × сезон. Пересчитывается командой build_athlete_seasons после загрузки протоколов."""

    athlete = models.ForeignKey("athletes.Athlete", on_delete=models.CASCADE, related_name="+")
    season = models.PositiveSmallIntegerField("сезон")
    age = models.PositiveSmallIntegerField("возраст в сезоне")
    sex = models.CharField("пол", max_length=1)
    region_id = models.IntegerField("регион", null=True)
    starts = models.PositiveIntegerField("результатов", default=0)
    best_wa = models.PositiveSmallIntegerField("лучшие очки WA", null=True)
    best_discipline = models.ForeignKey(Discipline, null=True, on_delete=models.SET_NULL, related_name="+")
    wa_change = models.SmallIntegerField("прирост очков WA к прошлому сезону", null=True)
    pb_improved = models.BooleanField("улучшил личный рекорд", default=False)
    first = models.BooleanField("первый сезон в базе", default=False)
    last = models.BooleanField("последний сезон в базе", default=False)

    class Meta:
        unique_together = [("athlete", "season")]
        indexes = [models.Index(fields=["season", "sex"])]
        verbose_name = "спортсмен в сезоне"
        verbose_name_plural = "спортсмены по сезонам"


class DisciplineSeason(models.Model):
    """Витрина: уровень вида в сезоне (по полу): сколько спортсменов и средние очки WA топ-10 и топ-50."""

    discipline = models.ForeignKey(Discipline, on_delete=models.CASCADE, related_name="+")
    season = models.PositiveSmallIntegerField("сезон")
    sex = models.CharField("пол", max_length=1)
    athletes = models.PositiveIntegerField("спортсменов", default=0)
    top10 = models.PositiveSmallIntegerField("средние очки WA топ-10", null=True)
    top50 = models.PositiveSmallIntegerField("средние очки WA топ-50", null=True)

    class Meta:
        unique_together = [("discipline", "season", "sex")]
        verbose_name = "вид в сезоне"
        verbose_name_plural = "виды по сезонам"


class AnomalyOk(models.Model):
    """Результат из «Аномалий» проверен по протоколу: всё верно, на вкладке больше не показывается."""

    result = models.OneToOneField("athletes.ProtocolResult", verbose_name="результат", on_delete=models.CASCADE,
                                  related_name="anomaly_ok")
    checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="проверил", null=True, blank=True, on_delete=models.SET_NULL)
    checked_at = models.DateTimeField("когда", auto_now_add=True)

    class Meta:
        verbose_name = "проверенная аномалия"
        verbose_name_plural = "проверенные аномалии"


class ChampionshipGuest(models.Model):
    """Иностранец (или спортсмен не из базы) на месте 1–8 финала чемпионата Беларуси — из PDF протокола.
    В карточки спортсменов такие результаты не идут, только во вкладку «Чемпионаты РБ», чтобы там не было пустых мест."""

    year = models.PositiveSmallIntegerField("год")
    indoor = models.BooleanField("в помещении", default=False)
    date = models.DateField("дата", null=True, blank=True)
    discipline = models.ForeignKey(Discipline, verbose_name="вид", on_delete=models.CASCADE, related_name="+")
    sex = models.CharField("пол", max_length=1, choices=[("M", "Мужчины"), ("F", "Женщины")])
    place = models.PositiveSmallIntegerField("место")
    result = models.CharField("результат", max_length=20)
    value = models.DecimalField("значение", max_digits=10, decimal_places=3, null=True, blank=True)
    last_name = models.CharField("фамилия", max_length=80)
    first_name = models.CharField("имя", max_length=80, blank=True)
    affiliation = models.CharField("страна / принадлежность", max_length=80, blank=True)
    source = models.CharField("файл протокола", max_length=200, blank=True)

    class Meta:
        ordering = ["-year", "discipline__sort_order", "sex", "place"]
        verbose_name = "иностранец в финале чемпионата"
        verbose_name_plural = "иностранцы в финалах чемпионатов"

    def __str__(self):
        return f"{self.year} {self.discipline} {self.place}: {self.last_name} {self.first_name} ({self.affiliation})"

    @property
    def full_name(self):
        return f"{self.last_name} {self.first_name}".strip()
