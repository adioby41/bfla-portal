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


SPECIALIZATIONS = [
    ("run", "Бег"), ("jumps", "Прыжки"), ("throws", "Метания"), ("walk", "Ходьба"), ("starter", "Стартёр"),
    ("photofinish", "Фотофиниш"), ("secretariat", "Секретариат"),
]


class Judge(models.Model):
    """Судья (ТЗ 7.1). Человек и учётная запись берутся из карточки человека."""

    class Status(models.TextChoices):
        CANDIDATE = "candidate", "Кандидат"
        ACTIVE = "active", "Действующий"
        SUSPENDED = "suspended", "Приостановлен до аттестации"
        INACTIVE = "inactive", "Неактивный"
        REJECTED = "rejected", "Отклонён"

    person = models.OneToOneField("people.Person", verbose_name="человек", on_delete=models.PROTECT,
                                  related_name="judge")
    region = models.ForeignKey(Region, verbose_name="регион", on_delete=models.PROTECT, related_name="judges")
    workplace = models.CharField("место работы", max_length=200, blank=True)
    email = models.EmailField("email", blank=True)
    phone = models.CharField("телефон", max_length=30, blank=True)
    telegram = models.CharField("Telegram", max_length=50, blank=True)
    specializations = models.JSONField("специализация", default=list, blank=True)
    consent_at = models.DateTimeField("согласие на обработку ПДн", null=True, blank=True)
    public = models.BooleanField("показывать в публичном реестре", default=True)
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.CANDIDATE)
    reject_reason = models.CharField("причина отклонения", max_length=255, blank=True)
    decided_by = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["person__last_name", "person__first_name"]
        verbose_name = "судья"
        verbose_name_plural = "судьи"

    def __str__(self):
        return self.person.full_name

    @property
    def user(self):
        return self.person.user

    def current_award(self):
        """Высшая подтверждённая категория (по порядку в справочнике)."""
        return (self.awards.filter(verified=True).select_related("category")
                .order_by("-category__order", "-date").first())

    def specialization_labels(self) -> list[str]:
        names = dict(SPECIALIZATIONS)
        return [names[s] for s in self.specializations if s in names]


class CategoryAward(models.Model):
    """Присвоение категории. С регистрации приходит заявленная категория, её подтверждает регКС."""

    class Source(models.TextChoices):
        REGISTRATION = "registration", "Указана при регистрации"
        PORTAL = "portal", "Присвоена через портал"

    judge = models.ForeignKey(Judge, on_delete=models.CASCADE, related_name="awards")
    category = models.ForeignKey(JudgeCategory, verbose_name="категория", on_delete=models.PROTECT)
    date = models.DateField("дата присвоения")
    document = models.CharField("номер билета или удостоверения", max_length=50, blank=True)
    order = models.CharField("приказ", max_length=100, blank=True)
    source = models.CharField("источник", max_length=15, choices=Source.choices, default=Source.REGISTRATION)
    verified = models.BooleanField("сверено", default=False)
    verified_by = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date"]
        verbose_name = "присвоение категории"
        verbose_name_plural = "присвоения категорий"

    def __str__(self):
        return f"{self.category.short} с {self.date:%d.%m.%Y}"


class JudgeNote(models.Model):
    """Личное дело (ТЗ 7.1): видят сам судья, его регКС и РКС."""

    class Kind(models.TextChoices):
        NO_REPLY = "no_reply", "Не ответил в срок"
        REFUSED = "refused", "Отказ после подтверждения"
        NO_SHOW = "no_show", "Не явился"
        FAILED_ATTESTATION = "failed_att", "Не прошёл аттестацию"
        REVIEW = "review", "Отзыв главного судьи"
        NOTE = "note", "Пометка"

    judge = models.ForeignKey(Judge, on_delete=models.CASCADE, related_name="notes")
    kind = models.CharField("тип", max_length=12, choices=Kind.choices)
    text = models.TextField("причина или текст", blank=True)
    competition = models.ForeignKey("competitions.Competition", on_delete=models.SET_NULL, null=True, blank=True)
    author = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    removed_at = models.DateTimeField("снята", null=True, blank=True)
    removed_by = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    removed_reason = models.CharField("почему снята", max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "пометка в личном деле"
        verbose_name_plural = "личное дело"


class PastCompetition(models.Model):
    """Прошлый старт, который судья внёс сам (ТЗ 7.3). В прогресс идёт после подтверждения регКС."""

    class Status(models.TextChoices):
        PENDING = "pending", "На проверке"
        CONFIRMED = "confirmed", "Подтверждено"
        RETURNED = "returned", "Возвращено"

    judge = models.ForeignKey(Judge, on_delete=models.CASCADE, related_name="history")
    competition = models.ForeignKey("competitions.Competition", verbose_name="соревнование портала",
                                    on_delete=models.SET_NULL, null=True, blank=True)
    name = models.CharField("название", max_length=250)
    date_from = models.DateField("с")
    date_to = models.DateField("по")
    place = models.CharField("населённый пункт", max_length=150)
    level = models.CharField("уровень", max_length=15, choices=Level.choices)
    kind = models.CharField("тип", max_length=15, choices=Kind.choices)
    official = models.BooleanField("официальное (в календарном плане)", default=True)
    position = models.ForeignKey(Position, verbose_name="должность", on_delete=models.PROTECT)
    proof = models.FileField("подтверждение", upload_to="judging/proof/", blank=True)
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.PENDING)
    comment = models.CharField("комментарий проверяющего", max_length=255, blank=True)
    checked_by = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    checked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date_from"]
        verbose_name = "прошлый старт"
        verbose_name_plural = "история стартов"

    def __str__(self):
        return f"{self.name} ({self.date_from:%d.%m.%Y})"


class Unavailability(models.Model):
    judge = models.ForeignKey(Judge, on_delete=models.CASCADE, related_name="busy")
    date_from = models.DateField("с")
    date_to = models.DateField("по")
    reason = models.CharField("причина", max_length=150, blank=True)

    class Meta:
        ordering = ["date_from"]
        verbose_name = "занятость"
        verbose_name_plural = "занятость"
