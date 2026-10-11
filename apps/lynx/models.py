from django.db import models


class LiveAttempt(models.Model):
    """Попытка, пришедшая из FieldLynx. Неофициальная, пока секретарь не принял её в протокол вида.

    Горизонтальные прыжки и метания: ключ (вид, номер, попытка). Вертикальные: ключ (вид, номер, высота),
    в cell лежит запись попыток на высоте (XO, XXO, ---)."""

    competition = models.ForeignKey("competitions.Competition", on_delete=models.CASCADE, related_name="live_attempts")
    event = models.ForeignKey("competitions.CompetitionEvent", on_delete=models.CASCADE, null=True, blank=True,
                              related_name="live_attempts")
    event_no = models.PositiveIntegerField("номер вида в Lynx")
    round = models.PositiveSmallIntegerField("круг", default=1)
    bib = models.PositiveIntegerField("нагрудный номер")
    name = models.CharField("имя как пришло", max_length=120, blank=True)
    team = models.CharField("команда как пришла", max_length=120, blank=True)
    attempt = models.PositiveSmallIntegerField("попытка", default=0)
    height = models.DecimalField("высота", max_digits=5, decimal_places=2, default=0)
    mark = models.DecimalField("результат", max_digits=7, decimal_places=2, null=True, blank=True)
    kind = models.CharField("X, прочерк или пусто", max_length=4, blank=True)
    cell = models.CharField("попытки на высоте", max_length=8, blank=True)
    wind = models.DecimalField("ветер", max_digits=4, decimal_places=1, null=True, blank=True)
    place = models.PositiveSmallIntegerField("место по Lynx", null=True, blank=True)
    received_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    approved_at = models.DateTimeField("принято секретарём", null=True, blank=True)
    photo = models.ImageField("фото заступа", upload_to="fouls/", blank=True)

    class Meta:
        verbose_name = "онлайн-попытка"
        verbose_name_plural = "онлайн-попытки"
        constraints = [models.UniqueConstraint(fields=["competition", "event_no", "round", "bib", "attempt", "height"],
                                               name="unique_live_attempt")]
        ordering = ["event_no", "bib", "height", "attempt"]

    def __str__(self):
        return f"вид {self.event_no}, №{self.bib}, попытка {self.attempt}"


class LiveState(models.Model):
    """Что сейчас на секторе ноутбука: вызванный спортсмен и таймер попытки."""

    competition = models.ForeignKey("competitions.Competition", on_delete=models.CASCADE, related_name="live_states")
    notebook = models.PositiveSmallIntegerField("ноутбук")
    event_no = models.PositiveIntegerField(null=True, blank=True)
    bib = models.PositiveIntegerField(null=True, blank=True)
    name = models.CharField(max_length=120, blank=True)
    attempt = models.PositiveSmallIntegerField(null=True, blank=True)
    called_at = models.DateTimeField(null=True, blank=True)
    timer_seconds = models.IntegerField(null=True, blank=True)
    timer_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "состояние сектора"
        verbose_name_plural = "состояние секторов"
        constraints = [models.UniqueConstraint(fields=["competition", "notebook"], name="unique_live_state")]


class LiveRun(models.Model):
    """Забег, пришедший из FinishLynx (стартовые и результаты). Всегда неофициальный, пока его не принял секретарь:
    слово «ОФИЦИАЛЬНЫЕ» в потоке Lynx значит лишь, что судья финиша закрыл забег, спортсмена ещё могут снять."""

    competition = models.ForeignKey("competitions.Competition", on_delete=models.CASCADE, related_name="live_runs")
    event = models.ForeignKey("competitions.CompetitionEvent", on_delete=models.CASCADE, null=True, blank=True,
                              related_name="live_runs")
    event_no = models.PositiveIntegerField("номер вида в Lynx")
    round = models.PositiveSmallIntegerField("круг", default=1)
    heat = models.PositiveSmallIntegerField("забег", default=1)
    event_name = models.CharField(max_length=120, blank=True)
    wind = models.CharField("ветер как пришёл", max_length=40, blank=True)
    lynx_official = models.BooleanField("в Lynx закрыт («ОФИЦИАЛЬНЫЕ»)", default=False)
    finished = models.BooleanField("есть результаты", default=False)
    rows = models.JSONField("строки забега", default=list)
    photo = models.ImageField("фотофиниш", upload_to="photofinish/", blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    approved_at = models.DateTimeField("принято секретарём", null=True, blank=True)

    class Meta:
        verbose_name = "онлайн-забег"
        verbose_name_plural = "онлайн-забеги"
        constraints = [models.UniqueConstraint(fields=["competition", "event_no", "round", "heat"],
                                               name="unique_live_run")]
        ordering = ["event_no", "round", "heat"]

    def __str__(self):
        return f"вид {self.event_no}, круг {self.round}, забег {self.heat}"
