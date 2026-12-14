from django.conf import settings
from django.db import models

from apps.accounts.models import Organization
from apps.athletes.models import Athlete
from apps.competitions.models import Competition, CompetitionEvent


class Entry(models.Model):
    """Заявка организации на соревнование. Одна заявка от команды."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        SUBMITTED = "submitted", "Отправлена"
        REVIEW = "review", "На проверке"
        ACCEPTED = "accepted", "Принята"
        RETURNED = "returned", "Возвращена на доработку"
        REJECTED = "rejected", "Отклонена"
        WITHDRAWN = "withdrawn", "Отозвана"

    EDITABLE = (Status.DRAFT, Status.RETURNED)

    competition = models.ForeignKey(Competition, verbose_name="соревнование", on_delete=models.CASCADE,
                                    related_name="entries")
    organization = models.ForeignKey(Organization, verbose_name="организация", on_delete=models.PROTECT,
                                     related_name="entries")
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.DRAFT)
    comment = models.TextField("комментарий организатора", blank=True)
    submitted_at = models.DateTimeField("отправлена", null=True, blank=True)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="отправил", on_delete=models.SET_NULL,
                                     null=True, blank=True, related_name="+")
    # Окончательная заявка: её формирует секретарь со слов представителя за день до старта.
    # Менять можно только спортсменов предварительной заявки (final_pool), их участие и вид.
    final_pool = models.JSONField("спортсмены предварительной заявки", default=list, blank=True)
    final_log = models.JSONField("действия секретаря в окончательной заявке", default=list, blank=True)
    final_opened_at = models.DateTimeField("окончательная заявка открыта", null=True, blank=True)
    final_at = models.DateTimeField("окончательная заявка сформирована", null=True, blank=True)
    final_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="сформировал окончательную",
                                 on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["competition", "organization__name"]
        constraints = [
            models.UniqueConstraint(fields=["competition", "organization"], name="one_entry_per_team")
        ]
        verbose_name = "заявка"
        verbose_name_plural = "заявки"

    def __str__(self):
        return f"{self.organization} → {self.competition}"

    @property
    def was_submitted(self) -> bool:
        return self.submitted_at is not None

    def active_rows(self):
        return self.rows.exclude(status__in=[EntryRow.Status.REPLACED, EntryRow.Status.REMOVED])


class EntryRow(models.Model):
    """Строка заявки: спортсмен + вид + заявочный результат. Три вида дают три строки."""

    class Participation(models.TextChoices):
        TEAM = "k", "командный зачёт"
        PERSONAL = "l", "лично"
        OUT_OF_COMPETITION = "vk", "вне конкурса"

    class Status(models.TextChoices):
        DRAFT = "draft", "Не отправлена"
        PENDING = "pending", "Ожидает"
        ACCEPTED = "accepted", "Принята"
        REJECTED = "rejected", "Отклонена"
        REPLACED = "replaced", "Заменена"
        REMOVED = "removed", "Снята"

    entry = models.ForeignKey(Entry, on_delete=models.CASCADE, related_name="rows")
    athlete = models.ForeignKey(Athlete, verbose_name="спортсмен", on_delete=models.PROTECT, related_name="entry_rows")
    event = models.ForeignKey(CompetitionEvent, verbose_name="вид", on_delete=models.RESTRICT,
                              related_name="entry_rows")
    participation = models.CharField("участие", max_length=2, choices=Participation.choices,
                                     default=Participation.TEAM)
    seed_result = models.CharField("заявочный результат", max_length=20, blank=True)
    seed_value = models.DecimalField("заявочный результат, число", max_digits=10, decimal_places=3, null=True,
                                     blank=True)
    # Заявочный взят из SB спортсмена: команда его не правит
    seed_from_sb = models.BooleanField("заявочный из SB", default=False)
    relay_team = models.PositiveSmallIntegerField("номер команды в эстафете", null=True, blank=True)
    relay_leg = models.PositiveSmallIntegerField("этап эстафеты", null=True, blank=True)
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.DRAFT)
    reject_reason = models.CharField("причина отклонения", max_length=255, blank=True)
    # Добавлена после отправки заявки: после дедлайна это допустимо только как замена
    added_after_submit = models.BooleanField(default=False)
    replaces = models.OneToOneField("self", verbose_name="замена для", on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name="replaced_by")
    bib = models.PositiveIntegerField("нагрудный номер", null=True, blank=True)
    # Соревнование без заявок: команда, клуб или город как в стартовом списке; пусто — принадлежность спортсмена
    team = models.CharField("команда (без заявок)", max_length=120, blank=True)
    # Принадлежность в этом виде (пусто — как у спортсмена). Спортсмена с двумя областями в виде могут заявить обе
    # области или одна; одна может заявить лично, другая в команду. Ставится при формировании старта по заявкам
    # обеих областей или секретарём вручную (region_manual).
    region = models.ForeignKey("accounts.Region", verbose_name="область в виде", on_delete=models.PROTECT,
                               null=True, blank=True, related_name="+")
    region2 = models.ForeignKey("accounts.Region", verbose_name="вторая область в виде", on_delete=models.PROTECT,
                                null=True, blank=True, related_name="+")
    region_part = models.CharField("участие за первую область", max_length=2, choices=Participation.choices,
                                   blank=True)
    region2_part = models.CharField("участие за вторую область", max_length=2, choices=Participation.choices,
                                    blank=True)
    # Спортивная школа, за которую спортсмен выступает в этом виде (спартакиада ДЮСШ). Ставится по школе,
    # подавшей заявку; пусто — школа из карточки спортсмена. От старта к старту школа может меняться
    school = models.ForeignKey("athletes.SportsSchool", verbose_name="школа в виде", on_delete=models.PROTECT,
                               null=True, blank=True, related_name="+")
    region_manual = models.BooleanField("принадлежность в виде задана вручную", default=False)
    # Что поменял секретарь в окончательной заявке: «Было: …»
    final_note = models.CharField("правка в окончательной заявке", max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["entry", "id"]
        verbose_name = "строка заявки"
        verbose_name_plural = "строки заявки"

    def __str__(self):
        return f"{self.athlete} — {self.event}"

    def save(self, *args, **kwargs):
        # Строка заявки спортивной школы: спортсмен выступает за эту школу, а не за школу из своей карточки
        if self.pk is None and self.school_id is None and self.entry_id:
            org = self.entry.organization
            if org.kind == Organization.Kind.SCHOOL:
                self.school = org.schools.order_by("pk").first()
        super().save(*args, **kwargs)

    def school_for(self, competition):
        """Школа старта: из заявки школы, иначе из карточки спортсмена."""
        if self.school_id:
            return self.school
        return self.athlete.school if self.athlete.school_id else None

    def region_text(self, competition) -> str:
        """Графа «Область» спартакиады: область школы старта, иначе область спортсмена."""
        school = self.school_for(competition)
        if school is not None:
            return school.region.name
        return self.athlete.region.name if self.athlete.region_id else ""

    def affiliation(self, competition) -> str:
        """Графа «Принадлежность»: команда из стартового списка соревнования без заявок, иначе как у спортсмена."""
        if self.team:
            return self.team
        if competition.school_teams:
            school = self.school_for(competition)
            if school:
                return competition.team_label(school)
        if self.region_id and competition.affiliation_mode != "school":
            return self.region.name + (f"-{self.region2.name}" if self.region2_id else "")
        if self.athlete.is_guest:
            return ""
        return self.athlete.affiliation_for(competition.affiliation_mode, competition.start_date)

    @property
    def first_part(self) -> str:
        """Участие за первую область вида (строка заявки могла прийти от второй области)."""
        return (self.region_part or self.participation) if self.region_id else self.participation

    @property
    def second_part(self) -> str:
        return (self.region2_part or self.participation) if self.region2_id else ""

    def scoring_part(self) -> str:
        """Участие для командного зачёта: «к», если в команду его заявила хотя бы одна из областей вида."""
        if self.Participation.TEAM in (self.first_part, self.second_part):
            return self.Participation.TEAM
        return self.first_part

    @property
    def part_label(self) -> str:
        """«к», «л», «в/к»; если области заявили по-разному — через косую черту, как «л/к»."""
        short = {"k": "к", "l": "л", "vk": "в/к"}
        first, second = self.first_part, self.second_part
        if second and second != first:
            return f"{short.get(first, '')}/{short.get(second, '')}"
        return short.get(first, "")

    # Не идут в заявленные, выгрузку и старт: не отправлены, сняты, заменены, отклонены
    NOT_ENTERED = (Status.DRAFT, Status.REPLACED, Status.REMOVED, Status.REJECTED)

    @classmethod
    def entered(cls, competition):
        """Строки, которые видны как заявленные: только отправленные."""
        return (
            cls.objects.filter(entry__competition=competition)
            .exclude(entry__status__in=[Entry.Status.DRAFT, Entry.Status.WITHDRAWN, Entry.Status.REJECTED])
            .exclude(status__in=cls.NOT_ENTERED)
        )


def _foreign_token() -> str:
    import secrets

    return secrets.token_urlsafe(24)


def _foreign_upload(instance, filename: str) -> str:
    # Папка со случайным именем: адрес файла не угадать
    import secrets

    return f"foreign/{secrets.token_urlsafe(16)}/{filename[-80:]}"


class ForeignApplication(models.Model):
    """Заявка иностранного спортсмена: он сам заполняет форму на сайте, в базе федерации его нет.

    Лицензия БФЛА не нужна, нужен антидопинговый сертификат (ADeL, I Run Clean, РУСАДА или национального агентства).
    Секретарь принимает заявку, тогда спортсмен заводится участником без карточки в служебной заявке
    «Иностранные участники», и дальше старт, протоколы, Lynx и онлайн работают как с обычной заявкой."""

    class Status(models.TextChoices):
        PENDING = "pending", "На проверке"
        ACCEPTED = "accepted", "Принята"
        REJECTED = "rejected", "Отклонена"
        WITHDRAWN = "withdrawn", "Отозвана"

    class Antidoping(models.TextChoices):
        ADEL = "adel", "ADeL (WADA)"
        IRUNCLEAN = "irunclean", "I Run Clean (European Athletics)"
        RUSADA = "rusada", "РУСАДА / RUSADA"
        NADA = "nada", "Национальное агентство страны / National anti-doping agency"

    competition = models.ForeignKey(Competition, verbose_name="соревнование", on_delete=models.CASCADE,
                                    related_name="foreign_applications")
    token = models.CharField(max_length=40, unique=True, default=_foreign_token, editable=False)
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.PENDING)
    last_name = models.CharField("фамилия", max_length=100)
    first_name = models.CharField("имя", max_length=100)
    last_name_lat = models.CharField("фамилия латиницей", max_length=100, blank=True)
    first_name_lat = models.CharField("имя латиницей", max_length=100, blank=True)
    sex = models.CharField("пол", max_length=1, choices=[("M", "Мужчины / Men"), ("F", "Женщины / Women")])
    birth_date = models.DateField("дата рождения")
    country = models.CharField("страна", max_length=100)
    club = models.CharField("клуб", max_length=200, blank=True)
    coach = models.CharField("тренер", max_length=200, blank=True)
    email = models.EmailField("e-mail")
    phone = models.CharField("телефон", max_length=40, blank=True)
    wa_url = models.URLField("профиль World Athletics", max_length=300)
    antidoping_kind = models.CharField("антидопинговый сертификат", max_length=10, choices=Antidoping.choices)
    antidoping_agency = models.CharField("агентство", max_length=100, blank=True)
    antidoping_until = models.DateField("сертификат действует до")
    antidoping_file = models.FileField("файл сертификата", upload_to=_foreign_upload)
    insurance_file = models.FileField("страховка", upload_to=_foreign_upload, blank=True)
    note = models.TextField("комментарий спортсмена", blank=True)
    reject_reason = models.CharField("причина отклонения", max_length=255, blank=True)
    athlete = models.ForeignKey(Athlete, verbose_name="участник", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="+")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="решение принял", on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="+")
    decided_at = models.DateTimeField("решение", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["competition", "-created_at"]
        verbose_name = "заявка иностранного спортсмена"
        verbose_name_plural = "заявки иностранных спортсменов"

    def __str__(self):
        return f"{self.last_name} {self.first_name} ({self.country}) → {self.competition}"

    @property
    def full_name(self) -> str:
        return f"{self.last_name} {self.first_name}"

    @property
    def antidoping_label(self) -> str:
        if self.antidoping_kind == self.Antidoping.NADA and self.antidoping_agency:
            return self.antidoping_agency
        return self.get_antidoping_kind_display()


class ForeignApplicationEvent(models.Model):
    """Вид в заявке иностранца с его личным рекордом и лучшим результатом сезона (вписывает сам)."""

    application = models.ForeignKey(ForeignApplication, on_delete=models.CASCADE, related_name="events")
    event = models.ForeignKey(CompetitionEvent, verbose_name="вид", on_delete=models.CASCADE, related_name="+")
    pb = models.CharField("PB", max_length=20, blank=True)
    sb = models.CharField("SB", max_length=20, blank=True)
    entry_row = models.ForeignKey(EntryRow, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["application", "event__discipline__sort_order"]
        constraints = [models.UniqueConstraint(fields=["application", "event"], name="one_foreign_event")]

    def __str__(self):
        return f"{self.application} — {self.event}"
