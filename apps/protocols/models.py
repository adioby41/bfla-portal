from django.conf import settings
from django.db import models

from apps.athletes.models import Athlete
from apps.competitions.models import CompetitionEvent
from apps.entries.models import EntryRow


class Heat(models.Model):
    """Забег (бег) или поток (технические виды) одного круга."""

    class Round(models.IntegerChoices):
        HEATS = 1, "Забеги"
        SEMI = 2, "Полуфинал"
        FINAL = 3, "Финал"

    event = models.ForeignKey(CompetitionEvent, verbose_name="вид", on_delete=models.CASCADE, related_name="heats")
    round = models.PositiveSmallIntegerField("круг", choices=Round.choices, default=Round.FINAL)
    number = models.PositiveSmallIntegerField("номер забега / потока", default=1)
    start_at = models.DateTimeField("начало", null=True, blank=True)
    name = models.CharField("название забега (Финал А, Финал Б)", max_length=30, blank=True)
    # Снимок фотофиниша, загруженный секретарём вручную, когда из Lynx/Сборщика снимка нет
    photo = models.ImageField("фотофиниш (вручную)", upload_to="photofinish/", blank=True)

    class Meta:
        ordering = ["event", "round", "number"]
        unique_together = [("event", "round", "number")]
        verbose_name = "забег"
        verbose_name_plural = "забеги"

    def __str__(self):
        return f"{self.event} · {self.get_round_display()} {self.number}"

    @property
    def is_field(self) -> bool:
        return self.event.discipline.group in ("jump_h", "jump_v", "throw")

    @property
    def label(self) -> str:
        """Заголовок забега: «Забег 2», «Поток 1»; в видах с несколькими кругами ещё и круг: «Полуфинал, забег 1»,
        «Квалификация, группа 2», «Финал»."""
        event = self.event
        if self.name:
            return self.name
        if not event.multi_round:
            if self.is_field:
                n = getattr(self, "event_heats", None)
                return f"Поток {self.number}" if (event.heats.count() if n is None else n) > 1 else ""
            return f"Забег {self.number}"
        n = getattr(self, "round_heats", None)
        many = (event.heats.filter(round=self.round).count() if n is None else n) > 1
        if self.is_field:
            name = "Квалификация" if self.round != self.Round.FINAL else "Финал"
            return f"{name}, группа {self.number}" if many else name
        name = {self.Round.HEATS: "Забег", self.Round.SEMI: "Полуфинал", self.Round.FINAL: "Финал"}[self.round]
        if self.round == self.Round.HEATS:
            return f"Забег {self.number}"
        return f"{name}, забег {self.number}" if many else name


class HeatEntry(models.Model):
    heat = models.ForeignKey(Heat, on_delete=models.CASCADE, related_name="entries")
    entry_row = models.ForeignKey(EntryRow, on_delete=models.CASCADE, related_name="heat_entries")
    athlete = models.ForeignKey(Athlete, on_delete=models.PROTECT, related_name="heat_entries")
    # Дорожка (бег с дорожками) или порядковый номер (без дорожек, технические виды)
    position = models.PositiveSmallIntegerField("дорожка / порядок")

    # Результат. Время в секундах, прыжки и метания в метрах, высота в метрах
    class Status(models.TextChoices):
        OK = "", "результат"
        DNS = "DNS", "не стартовал"
        DNF = "DNF", "не финишировал"
        DQ = "DQ", "дисквалифицирован"
        NM = "NM", "без результата"

    status = models.CharField("статус", max_length=3, choices=Status.choices, blank=True, default="")
    status_note = models.CharField("пункт правил", max_length=60, blank=True)

    # Карточки (TR7.1, Дима 11.12.2026): жёлтая, вторая жёлтая с красной, красная. Пишутся в итоговом протоколе;
    # жёлтая показывается в стартовых следующих видов соревнования
    class Card(models.TextChoices):
        NONE = "", "—"
        YC = "YC", "жёлтая"
        YRC = "YRC", "вторая жёлтая и красная"
        RC = "RC", "красная"

    card = models.CharField("карточка", max_length=3, choices=Card.choices, blank=True, default="")
    card_rule = models.CharField("карточка: пункт правил", max_length=20, blank=True)
    result_value = models.DecimalField("результат", max_digits=10, decimal_places=3, null=True, blank=True)
    result = models.CharField("результат (как в протоколе)", max_length=16, blank=True)
    wind = models.DecimalField("ветер", max_digits=3, decimal_places=1, null=True, blank=True)
    manual = models.BooleanField("ручной хронометраж", default=False)
    # Время введено вручную с тысячными (7.231): так и показываем. Из Lynx тысячные хранятся, но по правилам
    # в протоколе время округляется вверх до сотых
    thousandths = models.BooleanField("показывать тысячные", default=False)
    reaction = models.DecimalField("реакция", max_digits=4, decimal_places=3, null=True, blank=True)
    attempts = models.JSONField("попытки", default=list, blank=True)
    # Перепрыжка за первое место в высоте и шесте: «2.10X 2.08O», по одной попытке на высоте
    jump_off = models.CharField("перепрыжка", max_length=120, blank=True, default="")
    place = models.PositiveSmallIntegerField("место", null=True, blank=True)
    rank = models.CharField("разряд", max_length=5, blank=True)
    note = models.CharField("примечание", max_length=120, blank=True)
    record = models.BooleanField("рекорд РБ (+12 очков)", default=False)
    # рекорд отмечен секретарём вручную; остальные отметки пересчитываются по результату и снимаются при исправлении
    record_manual = models.BooleanField("рекорд отмечен вручную", default=False)
    meet_record = models.BooleanField("рекорд турнира", default=False)
    void_reason = models.CharField("очки сняты, причина", max_length=120, blank=True)
    # Когда запись меняли последний раз: по нему онлайн показывает вид без заявок «Идёт», пока операторы вводят
    updated_at = models.DateTimeField("изменено", auto_now=True, null=True)

    @property
    def jump_off_text(self) -> str:
        """«2.10 X, 2.08 O» для протокола."""
        return ", ".join(f"{part[:-1]} {part[-1]}" for part in self.jump_off.split())

    @property
    def is_relay(self) -> bool:
        return self.entry_row.relay_leg is not None

    @property
    def relay_members(self) -> list:
        """Состав эстафетной команды по этапам. Одна запись забега на команду, она привязана к строке первого этапа."""
        if not self.is_relay:
            return []
        rows = EntryRow.objects.filter(entry_id=self.entry_row.entry_id, event_id=self.entry_row.event_id,
                                       relay_team=self.entry_row.relay_team, relay_leg__isnull=False).select_related("athlete").order_by("relay_leg")
        return [r.athlete for r in rows]

    @property
    def display_name(self) -> str:
        """Спортсмен; у эстафеты команда и состав: «Брестская (Иванов, Петров, Сидоров, Козлов)»."""
        if not self.is_relay:
            return self.athlete.full_name
        members = ", ".join(a.last_name for a in self.relay_members)
        return f"{self.athlete.region.name} ({members})"

    class Meta:
        ordering = ["heat", "position", "pk"]
        verbose_name = "участник забега"
        verbose_name_plural = "участники забега"

    def __str__(self):
        return f"{self.position}: {self.athlete}"


class CombinedPart(models.Model):
    """Результат одного вида многоборья. Запись многоборья (HeatEntry вида-суммы) хранит сумму и итоговое место,
    здесь — результат вида, ветер, очки по таблицам WA, сумма и место по сумме после этого вида."""

    heat_entry = models.ForeignKey(HeatEntry, on_delete=models.CASCADE, related_name="combined_parts")
    index = models.PositiveSmallIntegerField("номер вида в программе (с 1)")
    code = models.CharField("вид", max_length=5)
    status = models.CharField("статус", max_length=3, choices=HeatEntry.Status.choices, blank=True, default="")
    status_note = models.CharField("пункт правил", max_length=60, blank=True)
    result_value = models.DecimalField("результат", max_digits=10, decimal_places=3, null=True, blank=True)
    result = models.CharField("результат (как в протоколе)", max_length=16, blank=True)
    wind = models.DecimalField("ветер", max_digits=3, decimal_places=1, null=True, blank=True)
    manual = models.BooleanField("ручной хронометраж", default=False)
    reaction = models.DecimalField("реакция", max_digits=4, decimal_places=3, null=True, blank=True)
    attempts = models.JSONField("серия попыток", default=list, blank=True,
                                help_text="длина, метания: [{m, w}]; высота, шест: {высота: «XO»}")
    points = models.PositiveSmallIntegerField("очки", null=True, blank=True)
    total = models.PositiveIntegerField("сумма после вида", null=True, blank=True)
    place = models.PositiveSmallIntegerField("место по сумме после вида", null=True, blank=True)
    part_place = models.PositiveSmallIntegerField("место в виде", null=True, blank=True)
    heat = models.PositiveSmallIntegerField("забег (беговые виды)", null=True, blank=True)
    source = models.CharField("откуда", max_length=10, blank=True, help_text="lynx, lif или пусто (ввод)")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["heat_entry", "index"]
        constraints = [models.UniqueConstraint(fields=["heat_entry", "index"], name="combined_part_unique")]
        verbose_name = "вид многоборья"
        verbose_name_plural = "виды многоборья"

    def __str__(self):
        return f"{self.heat_entry} · {self.index}. {self.code} {self.result}"


class ProtocolIssue(models.Model):
    """Выпуск протокола: номер документа, версия, когда и кем сформирован.
    Номер растёт, когда меняется состав забегов, версия — когда меняется шапка (логотип, партнёры, название)."""

    class Kind(models.TextChoices):
        START = "SL", "Стартовый протокол"
        RESULTS = "RS", "Итоговый протокол"
        TECH = "TP", "Технический протокол судей"

    event = models.ForeignKey(CompetitionEvent, on_delete=models.CASCADE, related_name="protocol_issues")
    kind = models.CharField("вид документа", max_length=2, choices=Kind.choices)
    number = models.PositiveSmallIntegerField("номер", default=1)
    version = models.PositiveSmallIntegerField("версия", default=1)
    content_hash = models.CharField(max_length=40)
    layout_hash = models.CharField(max_length=40)
    issued_at = models.DateTimeField("сформирован", auto_now_add=True)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="кем", null=True, blank=True,
                                  on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-issued_at"]
        verbose_name = "выпуск протокола"
        verbose_name_plural = "выпуски протоколов"


class MeetRecord(models.Model):
    """Рекорд турнира. Строки без соревнования внесены из таблицы рекордов; строки с соревнованием поставлены на
    портале (пересчитываются вместе с результатами вида). Действующий рекорд: лучшая строка вида."""

    record_set = models.ForeignKey("competitions.MeetRecordSet", verbose_name="турнир", on_delete=models.CASCADE,
                                   related_name="records")
    sex = models.CharField("пол", max_length=1, choices=[("M", "Юноши"), ("F", "Девушки")])
    age_category = models.CharField("группа", max_length=3, blank=True,
                                    help_text="U18 старшая, U16 младшая; пусто: для всех групп (эстафета)")
    discipline = models.ForeignKey("competitions.Discipline", verbose_name="вид", on_delete=models.PROTECT,
                                   related_name="+")
    result = models.CharField("результат", max_length=20)
    value = models.DecimalField("значение", max_digits=10, decimal_places=3, null=True, blank=True, editable=False)
    athlete_name = models.CharField("спортсмен / команда", max_length=200, blank=True)
    city = models.CharField("город", max_length=100, blank=True)
    year = models.PositiveSmallIntegerField("год")
    competition = models.ForeignKey("competitions.Competition", verbose_name="установлен на соревновании",
                                    on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    heat_entry = models.ForeignKey(HeatEntry, on_delete=models.CASCADE, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["record_set", "sex", "age_category", "discipline__sort_order", "-year"]
        verbose_name = "рекорд турнира"
        verbose_name_plural = "рекорды турнира"

    def __str__(self):
        return f"{self.discipline} {self.result} {self.athlete_name} ({self.year})"

    def save(self, *args, **kwargs):
        # значение для сравнения всегда из результата: правка результата в админке не расходится с числом
        from apps.entries.services.validation import parse_result

        try:
            self.value = parse_result(self.result, self.discipline.unit)
        except ValueError:
            self.value = None
        super().save(*args, **kwargs)


class RoundDraft(models.Model):
    """Черновик следующего круга (финала), который оператор формирует по правилам выхода, сверяет с секретарём
    и публикует. Пока не опубликован, на сайте, в протоколах и в Lynx его нет: это не забеги, а отдельная запись.
    heats: [{"round": 3, "number": 1, "name": "", "start": "2026-12-05T11:35:00+03:00",
             "lanes": [{"row": id строки заявки, "athlete": id, "pos": дорожка, "qual": "Q"/"q"/""}]}]"""

    event = models.ForeignKey(CompetitionEvent, verbose_name="вид", on_delete=models.CASCADE, related_name="round_drafts")
    round = models.PositiveSmallIntegerField("круг", choices=Heat.Round.choices)
    heats = models.JSONField("забеги", default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.CharField("кто менял", max_length=120, blank=True)
    published_at = models.DateTimeField("опубликован", null=True, blank=True)
    published_by = models.CharField("кто опубликовал", max_length=120, blank=True)

    class Meta:
        ordering = ["event", "round"]
        constraints = [models.UniqueConstraint(fields=["event", "round"], name="unique_round_draft")]
        verbose_name = "черновик круга"
        verbose_name_plural = "черновики кругов"

    def __str__(self):
        return f"{self.event} · черновик {self.get_round_display()}"


class PublishedProtocol(models.Model):
    """Готовый PDF для публики, итоговый (RS) или стартовый (SL): вид (event) или весь сборник (event пусто).
    Файл пересобирается, когда меняются результаты вида или шапка (source_hash)."""

    competition = models.ForeignKey("competitions.Competition", on_delete=models.CASCADE,
                                    related_name="published_protocols")
    event = models.ForeignKey(CompetitionEvent, on_delete=models.CASCADE, null=True, blank=True,
                              related_name="published_protocols")
    kind = models.CharField("вид документа", max_length=2, default="RS")    # RS итоговый, SL стартовый
    name = models.CharField("имя файла", max_length=120)
    file = models.FileField("PDF", upload_to="protocols/published/")
    size = models.PositiveIntegerField("размер, байт", default=0)
    source_hash = models.CharField(max_length=40)
    created_at = models.DateTimeField("сформирован", auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["competition", "event", "kind"],
                                               name="published_protocol_kind_unique"),
                       models.UniqueConstraint(fields=["competition", "kind"], condition=models.Q(event__isnull=True),
                                               name="published_collection_kind_unique")]
        verbose_name = "опубликованный протокол"
        verbose_name_plural = "опубликованные протоколы"

    def __str__(self):
        return self.name
