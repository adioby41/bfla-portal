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
        SCHOOL = "school", "Спортивная школа (СУСУ)"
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


class Profile(models.Model):
    """Роль пользователя. Администратор федерации на старте он же организатор."""

    class Role(models.TextChoices):
        REPRESENTATIVE = "representative", "Представитель организации"
        ORGANIZER = "organizer", "Организатор / секретарь"
        ADMIN = "admin", "Администратор федерации"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField("роль", max_length=20, choices=Role.choices, default=Role.REPRESENTATIVE)
    organization = models.ForeignKey(
        Organization, verbose_name="организация", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="members",
    )
    phone = models.CharField("телефон", max_length=30, blank=True)

    class Meta:
        verbose_name = "профиль"
        verbose_name_plural = "профили"

    def __str__(self):
        return f"{self.user} ({self.get_role_display()})"


class RoleGrant(models.Model):
    """Общая таблица ролей портала. Роль выдаётся с охватом: республика, регион, организация или соревнование.
    У одного человека может быть несколько ролей. Снятая роль не удаляется: остаётся с датой снятия."""

    class Role(models.TextChoices):
        REPRESENTATIVE = "representative", "Представитель организации"
        ORGANIZER = "organizer", "Организатор / секретарь"
        ADMIN = "admin", "Администратор федерации"
        CANDIDATE = "candidate", "Кандидат в судьи"
        JUDGE = "judge", "Судья"
        CHIEF_JUDGE = "chief_judge", "Главный судья"
        CHIEF_SECRETARY = "chief_secretary", "Главный секретарь"
        REG_CHAIR = "reg_chair", "Председатель регКС"
        RKS_MEMBER = "rks_member", "Член РКС"
        RKS_CHAIR = "rks_chair", "Председатель РКС"
        METHODIST = "methodist", "Методист"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="role_grants")
    role = models.CharField("роль", max_length=20, choices=Role.choices)
    region = models.ForeignKey(Region, verbose_name="регион", on_delete=models.PROTECT, null=True, blank=True)
    organization = models.ForeignKey("accounts.Organization", verbose_name="организация", on_delete=models.CASCADE,
                                     null=True, blank=True)
    competition = models.ForeignKey("competitions.Competition", verbose_name="соревнование",
                                    on_delete=models.CASCADE, null=True, blank=True)
    valid_from = models.DateField("с", null=True, blank=True)
    valid_to = models.DateField("по", null=True, blank=True)
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    note = models.CharField("примечание", max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField("снята", null=True, blank=True)
    revoked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")

    class Meta:
        ordering = ["user__last_name", "role"]
        indexes = [models.Index(fields=["user", "role"])]
        verbose_name = "роль"
        verbose_name_plural = "роли и доступ"

    def __str__(self):
        return f"{self.user} · {self.get_role_display()} · {self.scope_label}"

    @property
    def scope_label(self) -> str:
        if self.competition_id:
            return str(self.competition)
        if self.organization_id:
            return str(self.organization)
        if self.region_id:
            return str(self.region)
        return "вся республика"


class TwoFactor(models.Model):
    """Второй фактор входа: код из приложения и запасные коды (хранятся только хеши)."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="two_factor")
    secret = models.CharField(max_length=64)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    last_counter = models.BigIntegerField(default=-1)
    backup_hashes = models.JSONField(default=list, blank=True)

    class Meta:
        verbose_name = "второй фактор"
        verbose_name_plural = "второй фактор"

    @property
    def active(self) -> bool:
        return self.confirmed_at is not None


class TrustedDevice(models.Model):
    """«Запомнить устройство на 30 дней»: в cookie лежит токен, в базе его хеш."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="trusted_devices")
    token_hash = models.CharField(max_length=64, unique=True)
    user_agent = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    class Meta:
        verbose_name = "доверенное устройство"
        verbose_name_plural = "доверенные устройства"
