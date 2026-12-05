"""Справочники раздела «Судейство»: категории, должности, населённые пункты. Уровни и типы соревнований."""

from django.db import models

from apps.accounts.models import Region


class Level(models.TextChoices):
    """Уровень соревнования по календарному плану (ТЗ 5.1)."""
    INTERNATIONAL = "international", "Международное в РБ"
    REPUBLIC = "republic", "Республиканское"
    REPUBLIC_YOUTH = "republic_youth", "Республиканское юношеское"
    REGION = "region", "Областное или г. Минска"
    DISTRICT = "district", "Районное или городское"


# Республиканские юношеские засчитываются как республиканский уровень (ТЗ 4.2)
REPUBLIC_LEVELS = (Level.INTERNATIONAL, Level.REPUBLIC, Level.REPUBLIC_YOUTH)
# Состав областных и районных утверждает регКС, остальных председатель РКС (ТЗ 5.2)
REGIONAL_LEVELS = (Level.REGION, Level.DISTRICT)


class Kind(models.TextChoices):
    CHAMPIONSHIP = "championship", "Чемпионат"
    YOUTH_CHAMPIONSHIP = "youth", "Первенство"
    CUP = "cup", "Кубок"
    OTHER = "other", "Другое"


class JudgeCategory(models.Model):
    """Судейская категория и требования к ней (п. 4, 6 Положения № 14). Пороги правит администратор."""

    class Attester(models.TextChoices):
        REG_CHAIR = "reg_chair", "Председатель регКС"
        RKS_CHAIR = "rks_chair", "Председатель РКС"

    class Awarder(models.TextChoices):
        REGION = "region", "Управление спорта облисполкома (Мингорисполкома)"
        MINISTRY = "ministry", "Министерство спорта и туризма"

    code = models.SlugField("код", unique=True)
    name = models.CharField("название", max_length=100)
    short = models.CharField("коротко", max_length=20)
    order = models.PositiveSmallIntegerField("порядок")
    window_years = models.PositiveSmallIntegerField("окно, лет")
    min_competitions = models.PositiveSmallIntegerField("соревнований не менее")
    republic_only = models.BooleanField("только республиканского уровня", default=False)
    official_only = models.BooleanField("только официальные", default=True)
    every_12_months = models.BooleanField("порог в каждые 12 месяцев окна", default=False)
    min_gsk = models.PositiveSmallIntegerField("из них в ГСК не менее", default=0)
    gsk_kinds = models.JSONField("ГСК засчитывается на типах", default=list, blank=True,
                                 help_text="Пусто — на любых; иначе список: championship, youth, cup")
    seminar_required = models.BooleanField("нужен семинар", default=True)
    seminar_yearly = models.BooleanField("семинар ежегодно", default=False)
    reattest_months = models.PositiveSmallIntegerField("переаттестация раз в, месяцев", null=True, blank=True)
    attested_by = models.CharField("аттестует", max_length=10, choices=Attester.choices)
    awarded_by = models.CharField("присваивает", max_length=10, choices=Awarder.choices)

    class Meta:
        ordering = ["order"]
        verbose_name = "судейская категория"
        verbose_name_plural = "судейские категории"

    def __str__(self):
        return self.name


class Position(models.Model):
    """Судейская должность (ТЗ, приложение А). Добавляется администратором без доработки кода."""

    group = models.CharField("группа", max_length=100)
    name = models.CharField("должность", max_length=100)
    gsk = models.BooleanField("засчитывается как ГСК", default=False)
    order = models.PositiveSmallIntegerField("порядок", default=100)
    active = models.BooleanField("используется", default=True)

    class Meta:
        ordering = ["order", "pk"]
        constraints = [models.UniqueConstraint(fields=["group", "name"], name="unique_position")]
        verbose_name = "судейская должность"
        verbose_name_plural = "судейские должности"

    def __str__(self):
        return self.name if self.group == "Руководство соревнованиями" else f"{self.group}: {self.name}"


class Settlement(models.Model):
    """Населённый пункт: по нему определяется регион соревнования. Загружается из СОАТО, дополняется вручную."""

    name = models.CharField("название", max_length=150)
    kind = models.CharField("вид", max_length=20, blank=True, help_text="г., гп, аг., д., п. …")
    district = models.CharField("район", max_length=150, blank=True)
    region = models.ForeignKey(Region, verbose_name="область", on_delete=models.PROTECT, related_name="settlements")
    soato = models.CharField("код СОАТО", max_length=10, unique=True, null=True, blank=True)
    manual = models.BooleanField("добавлен вручную", default=False)

    class Meta:
        ordering = ["name"]
        indexes = [models.Index(fields=["name"])]
        verbose_name = "населённый пункт"
        verbose_name_plural = "населённые пункты"

    def __str__(self):
        label = f"{self.kind} {self.name}".strip()
        return f"{label}, {self.district}" if self.district else label
