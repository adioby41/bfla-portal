from django.conf import settings
from django.db import models


class Region(models.Model):
    """Область, г.Минск или страна (для иностранцев)."""

    class Kind(models.TextChoices):
        OBLAST = "oblast", "Область"
        CITY = "city", "Город республиканского подчинения"
        COUNTRY = "country", "Страна"

    name = models.CharField("название", max_length=100, unique=True)
    kind = models.CharField("тип", max_length=10, choices=Kind.choices, default=Kind.OBLAST)
    # Короткий код принадлежности в файлах Lynx (.lif): Br Vt Gm Gr Mn Mg Mi
    lynx_code = models.CharField("код Lynx", max_length=4, blank=True)
    sort_order = models.PositiveSmallIntegerField("порядок", default=100)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name = "регион"
        verbose_name_plural = "регионы"

    def __str__(self):
        return self.name


class Organization(models.Model):
    """Кто подаёт заявку (сборная области, клуб) или ведомство (МС, СК ФПБ)."""

    class Kind(models.TextChoices):
        REGION_TEAM = "region_team", "Сборная области / г.Минска"
        CLUB = "club", "Клуб"
        DEPARTMENT = "department", "Ведомство"
        NATIONAL = "national", "Национальная сборная"
        FOREIGN = "foreign", "Иностранная организация"

    name = models.CharField("название", max_length=200, unique=True)
    kind = models.CharField("тип", max_length=20, choices=Kind.choices)
    region = models.ForeignKey(Region, verbose_name="регион", on_delete=models.PROTECT, null=True, blank=True)
    responsible = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ответственный",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="responsible_for",
    )

    class Meta:
        ordering = ["kind", "name"]
        verbose_name = "организация"
        verbose_name_plural = "организации"

    def __str__(self):
        return self.name
