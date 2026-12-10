from datetime import date

from django.conf import settings
from django.db import models

from apps.accounts.models import Organization, Region
from apps.competitions.models import Discipline

from .services.documents import document_valid_on


class Sex(models.TextChoices):
    MALE = "M", "М"
    FEMALE = "F", "Ж"


class SportsRank(models.TextChoices):
    MSMK = "МСМК", "МСМК"
    MS = "МС", "МС"
    KMS = "КМС", "КМС"
    R1 = "1", "I разряд"
    R2 = "2", "II разряд"
    R3 = "3", "III разряд"
    J1 = "1юн", "I юношеский"
    J2 = "2юн", "II юношеский"
    J3 = "3юн", "III юношеский"


class SportsSchool(models.Model):
    """Спортивное учреждение: ДЮСШ, СДЮШОР, ЦОР, клуб."""

    name = models.CharField("название", max_length=200)
    full_name = models.CharField("полное название", max_length=255, blank=True,
                                 help_text="Как в уставе: У «Брестская ОЦСДЮШОР профсоюзов по лёгкой атлетике»")
    kind = models.CharField("тип", max_length=30, blank=True, help_text="ДЮСШ, СДЮШОР, ЦОР, УОР, клуб")
    region = models.ForeignKey(Region, verbose_name="регион", on_delete=models.PROTECT)
    # Организация, которая подаёт заявки за это учреждение (клуб, школа)
    organization = models.ForeignKey(
        Organization, verbose_name="заявляющая организация", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="schools",
    )
    address = models.CharField("адрес", max_length=255, blank=True)
    description = models.TextField("о школе", blank=True)

    class Meta:
        ordering = ["region", "name"]
        unique_together = [("name", "region")]
        verbose_name = "спортивное учреждение"
        verbose_name_plural = "спортивные учреждения"

    def __str__(self):
        return self.name


class Coach(models.Model):
    last_name = models.CharField("фамилия", max_length=100)
    first_name = models.CharField("имя", max_length=100, blank=True)
    middle_name = models.CharField("отчество", max_length=100, blank=True)
    category = models.CharField("категория", max_length=50, blank=True)
    school = models.ForeignKey(
        SportsSchool, verbose_name="место работы", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="coaches",
    )
    region = models.ForeignKey(Region, verbose_name="регион", on_delete=models.SET_NULL, null=True, blank=True)
    birth_date = models.DateField("дата рождения", null=True, blank=True,
                                  help_text="Только для федерации: на сайте не показывается")
    person = models.ForeignKey("people.Person", verbose_name="человек", on_delete=models.SET_NULL, null=True,
                               blank=True, related_name="coaches")

    class Meta:
        ordering = ["last_name", "first_name"]
        verbose_name = "тренер"
        verbose_name_plural = "тренеры"

    def __str__(self):
        """Полное ФИО там, где оно известно; инициал только у той части, где есть лишь он."""
        names = [p for p in (self.first_name, self.middle_name) if p]
        if all(len(p) == 1 for p in names):
            return f"{self.last_name} {''.join(f'{p}.' for p in names)}".strip()
        return " ".join([self.last_name, *[p if len(p) > 1 else f"{p}." for p in names]])


class Athlete(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Активен"
        DISQUALIFIED = "disqualified", "Дисквалифицирован"
        ARCHIVED = "archived", "Архив"
        # Участник соревнования без заявок, которого нет в базе федерации: в реестр и карточки не попадает
        GUEST = "guest", "Участник без карточки"

    last_name = models.CharField("фамилия", max_length=100)
    first_name = models.CharField("имя", max_length=100)
    middle_name = models.CharField("отчество", max_length=100, blank=True)
    last_name_lat = models.CharField("фамилия латиницей", max_length=100, blank=True)
    first_name_lat = models.CharField("имя латиницей", max_length=100, blank=True)
    sex = models.CharField("пол", max_length=1, choices=Sex.choices)
    birth_date = models.DateField("дата рождения")
    person = models.ForeignKey("people.Person", verbose_name="человек", on_delete=models.SET_NULL, null=True,
                               blank=True, related_name="athletes")
    citizenship = models.ForeignKey(
        Region,
        verbose_name="гражданство",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        limit_choices_to={"kind": Region.Kind.COUNTRY},
        related_name="citizens",
    )

    # Принадлежность: область или г.Минск, у иностранцев страна.
    region = models.ForeignKey(Region, verbose_name="принадлежность", on_delete=models.PROTECT, related_name="athletes")
    # Вторая область только по договору о сотрудничестве, очки x0.5.
    region2 = models.ForeignKey(
        Region,
        verbose_name="вторая принадлежность",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="athletes_second",
    )
    region2_contract = models.FileField("договор о сотрудничестве", upload_to="contracts/", blank=True)
    # Договор действует до этой даты. После неё спортсмен выступает только за первую область.
    # Пусто: срок не ограничен (например, перенесено из старого Excel).
    region2_until = models.DateField("договор о второй области действует до", null=True, blank=True)
    school = models.ForeignKey(
        SportsSchool, verbose_name="учреждение", on_delete=models.SET_NULL, null=True, blank=True, related_name="athletes"
    )
    school2 = models.ForeignKey(
        SportsSchool,
        verbose_name="доп. учреждение",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="athletes_second",
    )
    coaches = models.ManyToManyField(Coach, verbose_name="тренеры", blank=True, related_name="athletes")
    # С кем спортсмен тренируется сейчас (подмножество «тренеров»; остальные — тренеры в прошлом)
    current_coaches = models.ManyToManyField(Coach, verbose_name="действующие тренеры", blank=True,
                                             related_name="current_athletes")
    # Тренеры строкой, как в заявке. Из неё заполняется справочник тренеров.
    coaches_text = models.CharField("тренеры (как в заявке)", max_length=255, blank=True)
    # Прежние фамилии (брак, развод, опечатки в протоколах): по ним тоже находится спортсмен. Через запятую
    wa_url = models.URLField("профиль World Athletics", max_length=300, blank=True)
    # Закончил(а) выступать за Беларусь: завершил карьеру или перешёл в другую страну (тогда — в пометке)
    left_on = models.DateField("закончил(а) выступать за Беларусь", null=True, blank=True)
    left_note = models.CharField("пометка", max_length=100, blank=True, help_text="например: выступает за Польшу")
    former_names = models.CharField("прежние фамилии", max_length=255, blank=True)

    rank = models.CharField("разряд / звание", max_length=5, choices=SportsRank.choices, blank=True)
    rank_date = models.DateField("дата присвоения", null=True, blank=True)
    main_disciplines = models.ManyToManyField(Discipline, verbose_name="основные дисциплины", blank=True)
    photo = models.ImageField("фото", upload_to="athletes/", blank=True)
    id_document = models.CharField("паспорт / свидетельство", max_length=50, blank=True)
    status = models.CharField("статус", max_length=15, choices=Status.choices, default=Status.ACTIVE)
    # Участник без карточки, которого администратор решил не переносить в базу: из очереди «Из онлайна» убирается
    guest_skipped_at = models.DateTimeField("не переносить в базу", null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["last_name", "first_name"]
        indexes = [models.Index(fields=["last_name", "first_name", "birth_date"])]
        verbose_name = "спортсмен"
        verbose_name_plural = "спортсмены"

    def __str__(self):
        return self.full_name

    @property
    def full_name(self) -> str:
        return f"{self.last_name} {self.first_name}".strip()

    @property
    def is_current(self) -> bool:
        """Действующий спортсмен: есть результат за последние 2 года (протоколы, WA/EA)."""
        from datetime import timedelta

        from django.utils import timezone

        if self.left_on:
            return False
        return self.protocol_results.filter(date__gte=timezone.localdate() - timedelta(days=730)).exists()

    @property
    def is_guest(self) -> bool:
        return self.status == self.Status.GUEST

    @property
    def birth_year(self) -> int | None:
        """Год рождения; у участника без карточки, чей год не известен, пусто (в базе стоит 1900)."""
        if self.is_guest and self.birth_date.year <= 1900:
            return None
        return self.birth_date.year

    @property
    def age_category(self) -> str:
        """Возрастная группа сейчас: U14, U16, U18, U20, U23 по году рождения и текущему году (меняется 1 января).
        Взрослым и участникам без известного года — пусто."""
        from django.utils import timezone

        from apps.entries.services.validation import natural_category

        if self.birth_year is None:
            return ""
        category = natural_category(self.birth_date, timezone.localdate().year)
        return "" if category == "SEN" else category

    def second_region_active(self, on: date | None = None) -> bool:
        """Вторая область действует, пока не истёк договор. Потом только первая (очки x1 за неё одну)."""
        if not self.region2_id:
            return False
        return self.region2_until is None or (on or date.today()) <= self.region2_until

    def affiliation_on(self, on: date | None = None) -> str:
        """Строка принадлежности на дату: «Гродненская-г.Минск», а после окончания договора «Гродненская»."""
        if self.second_region_active(on):
            return f"{self.region.name}-{self.region2.name}"
        return self.region.name

    @property
    def affiliation(self) -> str:
        """Принадлежность на сегодня для протоколов, Lynx и списков."""
        return self.affiliation_on()

    def affiliation_for(self, mode: str = "region", on: date | None = None) -> str:
        """Одна графа «Принадлежность»: область или страна, на соревнованиях школ спортивная школа."""
        if mode == "school" and self.school_id:
            return self.school.name
        return self.affiliation_on(on)

    def valid_document(self, kind: str, on_date: date) -> "AthleteDocument | None":
        for doc in self.documents.filter(kind=kind):
            if doc.valid_on(on_date):
                return doc
        return None


class AthleteDocument(models.Model):
    class Kind(models.TextChoices):
        LICENSE = "license", "Лицензия БФЛА (членство)"
        NADA = "nada", "Антидопинг NADA"
        ADEL = "adel", "Антидопинг ADeL"
        IRUNCLEAN = "irunclean", "Антидопинг I Run Clean"
        RUSADA = "rusada", "Антидопинг RUSADA"
        INSURANCE = "insurance", "Страховка"
        CONTRACT = "contract", "Договор о сотрудничестве (вторая область)"

    ANTIDOPING = (Kind.NADA, Kind.ADEL, Kind.IRUNCLEAN, Kind.RUSADA)

    athlete = models.ForeignKey(Athlete, verbose_name="спортсмен", on_delete=models.CASCADE, related_name="documents")
    kind = models.CharField("вид", max_length=10, choices=Kind.choices)
    number = models.CharField("номер", max_length=50, blank=True)
    issued_on = models.DateField("выдан / пройден", null=True, blank=True)
    valid_until = models.DateField("действует до")
    file = models.FileField("файл", upload_to="documents/", blank=True)

    class Meta:
        ordering = ["athlete", "kind", "-valid_until"]
        verbose_name = "документ спортсмена"
        verbose_name_plural = "документы спортсменов"

    def __str__(self):
        return f"{self.get_kind_display()} до {self.valid_until:%d.%m.%Y}"

    def valid_on(self, on_date: date) -> bool:
        return document_valid_on(self.issued_on, self.valid_until, on_date)


def is_hand_timed(discipline, result: str) -> bool:
    """Ручной хронометраж: десятые доли (9.4, 36.3, 1:25.4) в беге и барьерах до 600 м включительно."""
    import re

    return (discipline.group in ("run", "hurdles") and bool(discipline.distance_m) and discipline.distance_m <= 600
            and bool(re.fullmatch(r"(?:\d+:)?\d{1,2}[.,]\d", (result or "").strip())))


class BestResult(models.Model):
    """Общие поля ЛР и СБ. Результат хранится строкой как в протоколе и числом для сравнения."""

    athlete = models.ForeignKey(
        Athlete, verbose_name="спортсмен", on_delete=models.CASCADE, related_name="%(class)ss"
    )
    discipline = models.ForeignKey(
        Discipline, verbose_name="дисциплина", on_delete=models.PROTECT, related_name="%(class)ss"
    )
    result = models.CharField("результат", max_length=20, help_text="Как в протоколе: 7.25, 1:58.40, 7.45")
    # Секунды для бега, метры для прыжков и метаний, очки для многоборий. Считается из результата.
    value = models.DecimalField("значение", max_digits=10, decimal_places=3, null=True, blank=True, editable=False)
    wind = models.DecimalField("ветер, м/с", max_digits=3, decimal_places=1, null=True, blank=True)
    date = models.DateField("дата")
    competition = models.CharField("соревнование", max_length=200, blank=True)
    source = models.URLField("источник", blank=True)
    # Невзрослый снаряд в метаниях: «ядро 3 кг», «ядро 5 кг», «барьеры U16»; пусто — взрослый
    implement = models.CharField("снаряд", max_length=60, blank=True)

    class Meta:
        abstract = True

    def __str__(self):
        return f"{self.discipline}: {self.result}"

    def clean(self):
        from django.core.exceptions import ValidationError

        from apps.entries.services.validation import parse_result

        if self.discipline_id and self.result:
            try:
                self.value = parse_result(self.result, self.discipline.unit)
            except ValueError:
                raise ValidationError({"result": "Неверный формат: 7.25, 1:58.40 или 7.45"})

    def save(self, *args, **kwargs):
        if self.value is None and self.result and self.discipline_id:
            from apps.entries.services.validation import parse_result

            try:
                self.value = parse_result(self.result, self.discipline.unit)
            except ValueError:
                pass
        super().save(*args, **kwargs)

    @property
    def wind_assisted(self) -> bool:
        """Попутный ветер больше +2,0: в рекорды не идёт, помечается «*»."""
        return self.wind is not None and self.wind > 2

    @property
    def hand_timed(self) -> bool:
        return is_hand_timed(self.discipline, self.result)


class PersonalBest(BestResult):
    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["athlete", "discipline"], name="unique_personal_best_v2")
        ]
        verbose_name = "личный рекорд"
        verbose_name_plural = "личные рекорды"


class SeasonBest(BestResult):
    # Сезон берётся из даты результата
    season = models.PositiveSmallIntegerField("сезон (год)", editable=False)

    def save(self, *args, **kwargs):
        if self.date:
            self.season = self.date.year
        super().save(*args, **kwargs)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["athlete", "discipline", "season"], name="unique_season_best_v2")
        ]
        verbose_name = "лучший в сезоне"
        verbose_name_plural = "лучшие в сезоне"


class ArchiveCompetition(models.Model):
    """Соревнование из архива протоколов: один или несколько файлов (PDF и Excel одного старта) с общим названием и датами.
    Уровень, город и «зал/стадион» размечаются автоматически командой build_archive_competitions и правятся в админке."""

    class Level(models.TextChoices):
        INTERNATIONAL = "intl", "Международный"
        NATIONAL = "national", "Республиканский"
        REGIONAL = "regional", "Областной"
        CITY = "city", "Городской"
        OTHER = "other", "Прочий"

    name = models.CharField("название", max_length=250)
    start_date = models.DateField("начало")
    end_date = models.DateField("окончание")
    level = models.CharField("уровень", max_length=10, choices=Level.choices, default=Level.OTHER)
    indoor = models.BooleanField("в помещении", default=False)
    city = models.CharField("город", max_length=80, blank=True)
    sources = models.TextField("файлы протоколов", blank=True)
    results = models.PositiveIntegerField("результатов", default=0)
    athletes = models.PositiveIntegerField("спортсменов", default=0)
    strength = models.PositiveSmallIntegerField("сила старта", null=True, blank=True,
                                                help_text="Средние очки WA 10 лучших результатов")
    edited = models.BooleanField("исправлено вручную", default=False,
                                 help_text="Автоматическая разметка не меняет уровень, город и зал/стадион")

    class Meta:
        ordering = ["-start_date", "name"]
        verbose_name = "соревнование из архива"
        verbose_name_plural = "соревнования из архива"

    def __str__(self):
        return f"{self.name} ({self.start_date:%d.%m.%Y})"


class ProtocolResult(models.Model):
    """Результат спортсмена из протокола соревнования, которое проводилось не на портале (архив PDF-протоколов).
    Для статистики и карточки; ЛР и СБ из них сами не пересчитываются."""

    athlete = models.ForeignKey(Athlete, verbose_name="спортсмен", on_delete=models.CASCADE,
                                related_name="protocol_results")
    discipline = models.ForeignKey(Discipline, verbose_name="дисциплина", on_delete=models.PROTECT, related_name="+")
    # Результат как в протоколе; без результата — NM, DNS, DNF, DQ (значения тогда нет)
    result = models.CharField("результат", max_length=20)
    value = models.DecimalField("значение", max_digits=10, decimal_places=3, null=True, blank=True)
    wind = models.DecimalField("ветер, м/с", max_digits=3, decimal_places=1, null=True, blank=True)
    date = models.DateField("дата")
    competition = models.CharField("соревнование", max_length=250)
    event_label = models.CharField("вид в протоколе", max_length=150, blank=True)
    round = models.CharField("раунд", max_length=20, blank=True)
    place = models.PositiveSmallIntegerField("место", null=True, blank=True)
    implement = models.CharField("снаряд", max_length=60, blank=True)
    source = models.CharField("файл протокола", max_length=200, blank=True)
    archive_competition = models.ForeignKey(ArchiveCompetition, verbose_name="соревнование из архива", null=True,
                                            blank=True, on_delete=models.SET_NULL, related_name="protocol_results")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "discipline__sort_order"]
        verbose_name = "результат из протокола"
        verbose_name_plural = "результаты из протоколов"
        constraints = [models.UniqueConstraint(fields=["athlete", "discipline", "date", "result", "round"],
                                               name="unique_protocol_result_v2")]
        # «действующий» (результат за 2 года) в реестре, у тренера и СУСУ; результаты сезона в аналитике
        indexes = [models.Index(fields=["athlete", "date"], name="protres_athlete_date"),
                   models.Index(fields=["date"], name="protres_date")]

    def __str__(self):
        return f"{self.athlete} {self.discipline}: {self.result} ({self.date:%d.%m.%Y})"

    @property
    def wind_assisted(self) -> bool:
        return self.wind is not None and self.wind > 2

    @property
    def hand_timed(self) -> bool:
        return is_hand_timed(self.discipline, self.result)


class Achievement(models.Model):
    """Достижение на крупном старте (из профиля World Athletics): Олимпиада, ЧМ, ЧЕ, первенства U20/U23 и т. п."""

    athlete = models.ForeignKey(Athlete, verbose_name="спортсмен", on_delete=models.CASCADE, related_name="achievements")
    category = models.CharField("старт", max_length=100)
    competition = models.CharField("соревнование", max_length=200)
    venue = models.CharField("место проведения", max_length=200, blank=True)
    date = models.DateField("дата", null=True, blank=True, help_text="Пусто — известно только звание, без года")
    discipline = models.ForeignKey(Discipline, verbose_name="дисциплина", on_delete=models.SET_NULL, null=True,
                                   blank=True, related_name="+")
    discipline_name = models.CharField("вид", max_length=100)
    place = models.CharField("место", max_length=10, blank=True)
    mark = models.CharField("результат", max_length=20, blank=True)
    wind = models.CharField("ветер", max_length=10, blank=True)
    source = models.CharField("источник", max_length=20, default="WA")

    class Meta:
        ordering = ["-date"]
        verbose_name = "достижение"
        verbose_name_plural = "достижения"

    def __str__(self):
        return f"{self.athlete}: {self.category} {self.date.year if self.date else ''} — {self.place}"


class NotSameAthlete(models.Model):
    """Администратор решил, что два похожих спортсмена — разные люди: пара больше не предлагается к объединению."""

    first = models.ForeignKey(Athlete, on_delete=models.CASCADE, related_name="+")
    second = models.ForeignKey(Athlete, on_delete=models.CASCADE, related_name="+")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    decided_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["first", "second"], name="unique_not_same_athlete")]
        verbose_name = "разные люди"
        verbose_name_plural = "разные люди"

    @classmethod
    def pair(cls, a_id: int, b_id: int) -> tuple[int, int]:
        return (a_id, b_id) if a_id < b_id else (b_id, a_id)


class AthleteChangeRequest(models.Model):
    """Предложение правки карточки от представителя команды. Применяется после решения администратора федерации."""

    class Status(models.TextChoices):
        PENDING = "pending", "Ждёт решения"
        ACCEPTED = "accepted", "Принята"
        REJECTED = "rejected", "Отклонена"

    # Поля, которые представитель может предложить изменить
    # Вторая область сюда не входит: она появляется только по договору через DocumentSubmission
    FIELDS = ["last_name", "first_name", "middle_name", "last_name_lat", "first_name_lat", "sex", "birth_date",
              "region", "school", "school2", "coaches_text", "rank"]

    athlete = models.ForeignKey(Athlete, verbose_name="спортсмен", on_delete=models.CASCADE,
                                related_name="change_requests")
    organization = models.ForeignKey(Organization, verbose_name="от организации", on_delete=models.SET_NULL,
                                     null=True, blank=True)
    proposed_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="предложил", on_delete=models.SET_NULL,
                                    null=True, related_name="+")
    # {поле: {"old": подпись, "new": подпись, "value": значение для записи}}
    changes = models.JSONField("изменения")
    comment = models.TextField("комментарий представителя", blank=True)
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.PENDING)
    review_comment = models.CharField("ответ администратора", max_length=255, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="решение принял", on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="+")
    reviewed_at = models.DateTimeField("решение", null=True, blank=True)
    created_at = models.DateTimeField("создана", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "правка спортсмена"
        verbose_name_plural = "правки спортсменов"

    def __str__(self):
        return f"{self.athlete}: {', '.join(self.field_labels())}"

    def field_labels(self) -> list[str]:
        return [str(Athlete._meta.get_field(name).verbose_name) for name in self.changes]


def submission_path(instance, filename: str) -> str:
    # Закрытая папка: Caddy её не отдаёт, файлы открываются только через проверку прав
    return f"private/submissions/{date.today():%Y/%m}/{filename}"


class DocumentSubmission(models.Model):
    """Документ, который представитель команды прислал на одобрение федерации."""

    class Kind(models.TextChoices):
        LICENSE = "license", "Оплата членского взноса (лицензия БФЛА)"
        NADA = "nada", "Сертификат антидопингового обучения НАДА"
        CONTRACT = "contract", "Договор о сотрудничестве (вторая область)"

    class Status(models.TextChoices):
        PENDING = "pending", "На проверке"
        ACCEPTED = "accepted", "Принят"
        REJECTED = "rejected", "Отклонён"

    athlete = models.ForeignKey(Athlete, verbose_name="спортсмен", on_delete=models.CASCADE,
                                related_name="submissions")
    organization = models.ForeignKey(Organization, verbose_name="от организации", on_delete=models.SET_NULL,
                                     null=True, blank=True)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="прислал", on_delete=models.SET_NULL,
                                     null=True, related_name="+")
    kind = models.CharField("вид документа", max_length=10, choices=Kind.choices)
    file = models.FileField("файл", upload_to=submission_path)
    number = models.CharField("номер", max_length=50, blank=True)
    issued_on = models.DateField("дата выдачи", null=True, blank=True)
    valid_until = models.DateField("действует до", null=True, blank=True)
    region2 = models.ForeignKey(Region, verbose_name="вторая область по договору", on_delete=models.PROTECT,
                                null=True, blank=True, related_name="+")
    comment = models.TextField("комментарий", blank=True)
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.PENDING)
    review_comment = models.CharField("ответ федерации", max_length=255, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="решение принял",
                                    on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reviewed_at = models.DateTimeField("решение", null=True, blank=True)
    created_at = models.DateTimeField("прислан", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "документ на проверку"
        verbose_name_plural = "документы на проверку"

    def __str__(self):
        return f"{self.athlete}: {self.get_kind_display()}"


class NationalRecord(models.Model):
    """Рекорд Республики Беларусь или высшее национальное достижение по возрасту (bfla.eu/record)."""

    class Category(models.TextChoices):
        RB = "RB", "Рекорд РБ"
        VND = "VND", "Высшее национальное достижение"
        U23 = "U23", "U23"
        U20 = "U20", "U20"
        U18 = "U18", "U18"

    category = models.CharField("список", max_length=4, choices=Category.choices)
    sex = models.CharField("пол", max_length=1, choices=[("M", "Мужчины"), ("F", "Женщины"), ("X", "Микс")])
    source_name = models.CharField("вид как на сайте", max_length=80)
    discipline = models.ForeignKey(Discipline, verbose_name="вид", null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="national_records")
    variant = models.CharField("вариант", max_length=60, blank=True,
                               help_text="Высота барьеров, вес снаряда: 0.91, 5кг")
    short_track = models.BooleanField("шорт-трек", default=False)
    result = models.CharField("результат", max_length=30)
    value = models.DecimalField("значение", max_digits=10, decimal_places=3, null=True, blank=True, editable=False)
    athletes = models.CharField("спортсмен(ы)", max_length=300, blank=True)
    date = models.DateField("дата", null=True, blank=True)
    place = models.CharField("место", max_length=120, blank=True)

    class Meta:
        ordering = ["category", "sex", "source_name"]
        constraints = [models.UniqueConstraint(fields=["category", "sex", "source_name"], name="unique_national_record")]
        verbose_name = "рекорд РБ"
        verbose_name_plural = "рекорды РБ"

    @property
    def title(self) -> str:
        return self.source_name.replace(" (ш/т)", " шорт-трек").replace("(ш/т)", "шорт-трек")

    def __str__(self):
        return f"{self.get_category_display()} {self.source_name}: {self.result}"


class NewAthleteRequest(models.Model):
    """Заявка представителя команды на нового спортсмена. В базе спортсмен появляется после решения администратора."""

    class Status(models.TextChoices):
        PENDING = "pending", "Ждёт решения"
        ACCEPTED = "accepted", "Принята"
        REJECTED = "rejected", "Отклонена"

    organization = models.ForeignKey(Organization, verbose_name="от организации", on_delete=models.SET_NULL,
                                     null=True, blank=True)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="добавил", on_delete=models.SET_NULL,
                                     null=True, related_name="+")
    source = models.CharField("откуда", max_length=10, default="site")        # site или file
    last_name = models.CharField("фамилия", max_length=100)
    first_name = models.CharField("имя", max_length=100)
    middle_name = models.CharField("отчество", max_length=100, blank=True)
    last_name_lat = models.CharField("фамилия латиницей", max_length=100, blank=True)
    first_name_lat = models.CharField("имя латиницей", max_length=100, blank=True)
    sex = models.CharField("пол", max_length=1, choices=Sex.choices)
    birth_date = models.DateField("дата рождения")
    region = models.ForeignKey(Region, verbose_name="принадлежность", on_delete=models.PROTECT, related_name="+")
    school = models.ForeignKey(SportsSchool, verbose_name="учреждение", on_delete=models.SET_NULL, null=True,
                               blank=True, related_name="+")
    coaches_text = models.CharField("тренеры", max_length=255, blank=True)
    comment = models.CharField("комментарий представителя", max_length=500, blank=True)
    # Найденное в базе похожее: администратор решает, это он же или новый спортсмен
    possible_duplicate = models.ForeignKey(Athlete, verbose_name="возможный дубль", on_delete=models.SET_NULL,
                                           null=True, blank=True, related_name="+")
    duplicate_note = models.CharField("чем похож", max_length=200, blank=True)
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.PENDING)
    created_athlete = models.ForeignKey(Athlete, verbose_name="спортсмен в базе", on_delete=models.SET_NULL,
                                        null=True, blank=True, related_name="+")
    review_comment = models.CharField("ответ администратора", max_length=255, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="решение принял", on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="+")
    reviewed_at = models.DateTimeField("решение", null=True, blank=True)
    created_at = models.DateTimeField("создана", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "заявка на нового спортсмена"
        verbose_name_plural = "заявки на новых спортсменов"

    def __str__(self):
        return f"{self.last_name} {self.first_name} ({self.birth_date:%d.%m.%Y})"


class AthleteSchool(models.Model):
    """Учреждение в биографии спортсмена: где зачислен (по годам) и где начинал. Источник — составы НК."""

    class Kind(models.TextChoices):
        CURRENT = "current", "зачислен"
        EARLY = "early", "начальная подготовка"

    athlete = models.ForeignKey(Athlete, on_delete=models.CASCADE, related_name="school_history")
    school = models.ForeignKey(SportsSchool, on_delete=models.CASCADE, related_name="history")
    kind = models.CharField("роль", max_length=10, choices=Kind.choices)
    first_year = models.PositiveSmallIntegerField("с года", null=True, blank=True)
    last_year = models.PositiveSmallIntegerField("по год", null=True, blank=True)
    source = models.CharField("источник", max_length=100, blank=True)

    class Meta:
        unique_together = [("athlete", "school", "kind")]
        verbose_name = "учреждение в биографии"
        verbose_name_plural = "учреждения в биографии"


class NationalTeamEntry(models.Model):
    """Включение в состав национальной или сборной команды на год (приказ Минспорта)."""

    athlete = models.ForeignKey(Athlete, on_delete=models.CASCADE, related_name="national_team")
    year = models.PositiveSmallIntegerField("год")
    section = models.CharField("состав", max_length=100)

    class Meta:
        ordering = ["-year"]
        unique_together = [("athlete", "year")]
        verbose_name = "состав национальной команды"
        verbose_name_plural = "составы национальной команды"
