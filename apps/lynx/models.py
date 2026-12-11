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


class IngestCursor(models.Model):
    """Приём от Сборщика LIMIT: последний принятый кусок по «соревнование + session + канал + сектор».

    session — свой у каждого ноутбука, seq в нём растёт с 1. Канал (ch + nb) занят тем session, который был на связи
    меньше минуты назад. refused_by — кому отказали из-за занятого канала (для монитора)."""

    competition = models.ForeignKey("competitions.Competition", on_delete=models.CASCADE, related_name="ingest_cursors")
    session = models.CharField(max_length=64)
    ch = models.CharField("канал", max_length=16)
    nb = models.PositiveSmallIntegerField("сектор", default=0)
    last_seq = models.BigIntegerField(default=0)
    node = models.CharField("ноутбук", max_length=100, blank=True)
    app = models.CharField("программа", max_length=60, blank=True)
    last_seen = models.DateTimeField("на связи", null=True, blank=True)
    acked_at = models.DateTimeField("последнее подтверждение", null=True, blank=True)
    refused_by = models.CharField("отказано: канал занят", max_length=100, blank=True)
    refused_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "приём от Сборщика"
        verbose_name_plural = "приём от Сборщиков"
        constraints = [models.UniqueConstraint(fields=["competition", "session", "ch", "nb"],
                                               name="unique_ingest_cursor")]
        indexes = [models.Index(fields=["competition", "ch", "nb"])]

    def __str__(self):
        return f"{self.node or self.session[:8]}: {self.ch}{':' + str(self.nb) if self.nb else ''} #{self.last_seq}"


class IngestTestKey(models.Model):
    """Тестовый ключ Сборщика LIMIT (одна запись): проверить связь, данные никуда не пишутся, только видны на
    странице «Приёмник Lynx». Хранится открыто: организатор видит его на странице всегда."""

    key = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "тестовый ключ Сборщика"
        verbose_name_plural = "тестовый ключ Сборщика"


class IngestTestFeed(models.Model):
    """Что пришло по тестовому ключу: ноутбук + канал, счётчики и хвост текста."""

    session = models.CharField(max_length=64)
    ch = models.CharField("канал", max_length=16)
    nb = models.PositiveSmallIntegerField("сектор", default=0)
    node = models.CharField("ноутбук", max_length=100, blank=True)
    app = models.CharField("программа", max_length=60, blank=True)
    last_seq = models.BigIntegerField(default=0)
    packets = models.PositiveIntegerField(default=0)
    bytes = models.PositiveBigIntegerField(default=0)
    tail = models.TextField("последние данные", blank=True)
    last_seen = models.DateTimeField(null=True, blank=True)
    timer = models.CharField("таймер попытки", max_length=16, blank=True)
    timer_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "тест связи Сборщика"
        verbose_name_plural = "тест связи Сборщиков"
        constraints = [models.UniqueConstraint(fields=["session", "ch", "nb"], name="unique_ingest_test_feed")]
