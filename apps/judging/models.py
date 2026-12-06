"""Справочники раздела «Судейство»: категории, должности, населённые пункты. Уровни и типы соревнований."""

from django.db import models

from apps.accounts.models import Region


class Level(models.TextChoices):
    """Уровень соревнования по календарному плану (ТЗ 5.1)."""
    INTERNATIONAL = "international", "Международное"
    REPUBLIC = "republic", "Республиканское"
    REGION = "region", "Областное"
    MINSK = "minsk", "г. Минск"


# Уровни по решению Димы 06.12.2026: международное, республиканское, областное, г. Минск
REPUBLIC_LEVELS = (Level.INTERNATIONAL, Level.REPUBLIC)
# Состав областных и минских утверждает регКС, остальных председатель РКС (ТЗ 5.2)
REGIONAL_LEVELS = (Level.REGION, Level.MINSK)


class Kind(models.TextChoices):
    CHAMPIONSHIP = "championship", "Чемпионат"
    YOUTH_CHAMPIONSHIP = "youth", "Первенство"
    CUP = "cup", "Кубок"
    UNIVERSIADE = "universiade", "Универсиада"
    TOURNAMENT = "tournament", "Турнир"
    SPARTAKIAD = "spartakiad", "Спартакиада"
    ODM = "odm", "ОДМ"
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
    warecs_at = models.DateField("курс WARECS пройден", null=True, blank=True,
                                 help_text="Обучение для судей на elearning.worldathletics.org обязательно всем судьям")
    warecs_file = models.FileField("сертификат WARECS", upload_to="judging/warecs/", blank=True)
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
    file = models.FileField("подтверждение (документ или фото)", upload_to="judging/awards/", blank=True)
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
    assignment = models.OneToOneField("Assignment", on_delete=models.SET_NULL, null=True, blank=True,
                                      related_name="book_entry", help_text="Запись из назначения портала")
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


# ───────────── Этап 2: соревнования и назначения (ТЗ 5) ─────────────

class CompetitionJudging(models.Model):
    """Судейские поля соревнования портала (ТЗ 5.1)."""

    competition = models.OneToOneField("competitions.Competition", verbose_name="соревнование",
                                       on_delete=models.CASCADE, related_name="judging")
    region = models.ForeignKey(Region, verbose_name="регион", on_delete=models.PROTECT, related_name="+")
    settlement = models.ForeignKey(Settlement, verbose_name="населённый пункт", on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="+")
    level = models.CharField("уровень по календарному плану", max_length=15, choices=Level.choices)
    kind = models.CharField("тип", max_length=15, choices=Kind.choices, default=Kind.OTHER)
    official = models.BooleanField("официальное (в календарном плане)", default=True)
    reply_by = models.DateField("ответить на назначение до", null=True, blank=True,
                                help_text="Не позже чем за 5 суток до начала")
    board_open = models.BooleanField("набор открыт", default=False)
    staffed = models.BooleanField("судьи набраны", default=False)
    show_college = models.BooleanField("показывать судейскую коллегию на странице соревнования", default=False)
    cancelled = models.BooleanField("соревнование отменено", default=False)
    dates = models.CharField("даты, на которые утверждён состав", max_length=25, blank=True,
                             help_text="Для переноса: если даты соревнования поменялись, подтверждения сбрасываются")
    created_by = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "судейство соревнования"
        verbose_name_plural = "судейство соревнований"

    def __str__(self):
        return str(self.competition)

    @property
    def regional(self) -> bool:
        return self.level in REGIONAL_LEVELS

    @property
    def on_board(self) -> bool:
        return self.board_open and not self.staffed


class JudgeNeed(models.Model):
    """Потребность в судьях: должность, сколько, минимальная категория."""

    cj = models.ForeignKey(CompetitionJudging, on_delete=models.CASCADE, related_name="needs")
    position = models.ForeignKey(Position, verbose_name="должность", on_delete=models.PROTECT)
    count = models.PositiveSmallIntegerField("сколько", default=1)
    min_category = models.ForeignKey(JudgeCategory, verbose_name="мин. категория", on_delete=models.PROTECT,
                                     null=True, blank=True)

    class Meta:
        ordering = ["position__order", "pk"]
        constraints = [models.UniqueConstraint(fields=["cj", "position"], name="unique_need")]
        verbose_name = "потребность в судьях"
        verbose_name_plural = "потребность в судьях"

    def __str__(self):
        return f"{self.position} × {self.count}"


# Группы должностей для отклика (ТЗ 5.3): судья выбирает, где может работать
RESPONSE_GROUPS = [
    ("run", "Беговая бригада"), ("jumps", "Прыжки"), ("throws", "Метания"), ("secretariat", "Секретариат"),
    ("photofinish", "Фотофиниш"), ("callroom", "Call Room"), ("lead", "Руководство (ГСК)"),
]


class Response(models.Model):
    """Отклик судьи с доски набора."""

    cj = models.ForeignKey(CompetitionJudging, on_delete=models.CASCADE, related_name="responses")
    judge = models.ForeignKey(Judge, on_delete=models.CASCADE, related_name="responses")
    groups = models.JSONField("группы должностей", default=list)
    days = models.JSONField("дни", default=list, help_text="Даты ISO, когда может работать")
    comment = models.CharField("комментарий", max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [models.UniqueConstraint(fields=["cj", "judge"], name="unique_response")]
        verbose_name = "отклик"
        verbose_name_plural = "отклики"

    def group_labels(self) -> list[str]:
        names = dict(RESPONSE_GROUPS)
        return [names[g] for g in self.groups if g in names]


class Assignment(models.Model):
    """Назначение судьи на должность (ТЗ 5.3)."""

    class Status(models.TextChoices):
        PROPOSED = "proposed", "Предложен"
        APPROVED = "approved", "Утверждён, ждёт ответа"
        CONFIRMED = "confirmed", "Подтвердил"
        NO_REPLY = "no_reply", "Не ответил в срок"
        DECLINED = "declined", "Отказ"
        REJECTED = "rejected", "Отклонён"
        CANCELLED = "cancelled", "Отменено"
        WORKED = "worked", "Отработано"
        NO_SHOW = "no_show", "Не явился"
        ONSITE = "onsite", "Замена на месте, ждёт решения"

    # Действующие назначения: занимают место
    LIVE = (Status.PROPOSED, Status.APPROVED, Status.CONFIRMED, Status.WORKED, Status.ONSITE)

    cj = models.ForeignKey(CompetitionJudging, on_delete=models.CASCADE, related_name="assignments")
    judge = models.ForeignKey(Judge, on_delete=models.PROTECT, related_name="assignments")
    position = models.ForeignKey(Position, verbose_name="должность", on_delete=models.PROTECT)
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.PROPOSED)
    reserve = models.BooleanField("резерв", default=False)
    days = models.JSONField("дни работы", default=list, blank=True)
    proposed_by = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approved_by = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    reply_by = models.DateField("ответить до", null=True, blank=True)
    reminded = models.BooleanField(default=False)
    was_confirmed = models.BooleanField(default=False)
    reason = models.CharField("причина или комментарий", max_length=255, blank=True)
    review = models.TextField("отзыв главного судьи", blank=True)
    replaces = models.ForeignKey("self", verbose_name="заменил", on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="+")
    onsite_reminded = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["position__order", "judge__person__last_name"]
        verbose_name = "назначение"
        verbose_name_plural = "назначения"

    def __str__(self):
        return f"{self.judge} · {self.position} · {self.cj}"


class AssignmentLog(models.Model):
    """История статусов назначения (журнал действий)."""

    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name="log")
    status = models.CharField(max_length=10, choices=Assignment.Status.choices)
    by = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["at", "pk"]


class ChiefReport(models.Model):
    """Отчёт главного судьи после соревнования (ТЗ 5.6). Видят председатели регКС и РКС."""

    cj = models.OneToOneField(CompetitionJudging, on_delete=models.CASCADE, related_name="report")
    staff = models.TextField("состав и работа судей", blank=True)
    organization = models.TextField("замечания к организации", blank=True)
    equipment = models.TextField("замечания к оборудованию", blank=True)
    other = models.TextField("прочее", blank=True)
    author = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "отчёт главного судьи"
        verbose_name_plural = "отчёты главных судей"
