from django.conf import settings
from django.db import models

from apps.athletes.models import Athlete
from apps.competitions.models import CompetitionEvent
from apps.entries.models import EntryRow


class Heat(models.Model):
    """Забег (бег) или поток (технические виды) одного круга."""

    class Round(models.IntegerChoices):
        HEATS = 1, "Забеги"
        FINAL = 3, "Финал"

    event = models.ForeignKey(CompetitionEvent, verbose_name="вид", on_delete=models.CASCADE, related_name="heats")
    round = models.PositiveSmallIntegerField("круг", choices=Round.choices, default=Round.FINAL)
    number = models.PositiveSmallIntegerField("номер забега / потока", default=1)
    start_at = models.DateTimeField("начало", null=True, blank=True)

    class Meta:
        ordering = ["event", "round", "number"]
        unique_together = [("event", "round", "number")]
        verbose_name = "забег"
        verbose_name_plural = "забеги"

    def __str__(self):
        return f"{self.event} · {self.get_round_display()} {self.number}"


class HeatEntry(models.Model):
    heat = models.ForeignKey(Heat, on_delete=models.CASCADE, related_name="entries")
    entry_row = models.ForeignKey(EntryRow, on_delete=models.CASCADE, related_name="heat_entries")
    athlete = models.ForeignKey(Athlete, on_delete=models.PROTECT, related_name="heat_entries")
    # Дорожка (бег с дорожками) или порядковый номер (без дорожек, технические виды)
    position = models.PositiveSmallIntegerField("дорожка / порядок")

    class Meta:
        ordering = ["heat", "position"]
        verbose_name = "участник забега"
        verbose_name_plural = "участники забега"

    def __str__(self):
        return f"{self.position}: {self.athlete}"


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
