from datetime import datetime, timedelta

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

from apps.accounts.uploads import document_content, document_extensions


class Discipline(models.Model):
    """Справочник дисциплин. Пол пустой: дисциплина общая для мужчин и женщин."""

    class Group(models.TextChoices):
        RUN = "run", "Бег"
        HURDLES = "hurdles", "Барьерный бег"
        STEEPLE = "steeple", "Стипль-чез"
        WALK = "walk", "Спортивная ходьба"
        JUMP_HORIZONTAL = "jump_h", "Прыжки в длину и тройной"
        JUMP_VERTICAL = "jump_v", "Прыжки в высоту и с шестом"
        THROW = "throw", "Метания"
        COMBINED = "combined", "Многоборье"
        RELAY = "relay", "Эстафета"

    class Unit(models.TextChoices):
        TIME = "time", "Время"
        DISTANCE = "distance", "Метры"
        POINTS = "points", "Очки"

    class Sex(models.TextChoices):
        MALE = "M", "Мужчины"
        FEMALE = "F", "Женщины"
        MIXED = "X", "Смешанная"

    code = models.SlugField("код", max_length=30, unique=True)
    name = models.CharField("название", max_length=100)
    short_name = models.CharField("короткое название (как в судейском Excel)", max_length=30, blank=True)
    group = models.CharField("группа", max_length=10, choices=Group.choices)
    unit = models.CharField("единица результата", max_length=10, choices=Unit.choices)
    sex = models.CharField("пол", max_length=1, choices=Sex.choices, blank=True)
    distance_m = models.PositiveIntegerField("дистанция, м", null=True, blank=True)
    # Шорт-трек (круг 200 м): отдельные дисциплины 200 м, 400 м… со своими рекордами
    short_track = models.BooleanField("шорт-трек", default=False)
    # Вес снаряда или высота барьера по группам, свободным текстом: «М: 7,26 кг; U18: 5 кг»
    implement = models.CharField("снаряд / барьеры", max_length=200, blank=True)
    lynx_code = models.CharField("код Lynx", max_length=10, blank=True)
    sort_order = models.PositiveSmallIntegerField("порядок", default=100)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name = "дисциплина"
        verbose_name_plural = "дисциплины"

    def __str__(self):
        return self.name

    # Эстафеты не из четырёх этапов: шведская 600+400+200 м в манеже (спартакиада ДЮСШ) — три человека
    RELAY_LEGS = {"relay-600-400-200-sh": 3}

    @property
    def relay_size(self) -> int:
        return self.RELAY_LEGS.get(self.code, 4)

    @property
    def lower_is_better(self) -> bool:
        return self.unit == self.Unit.TIME

    @property
    def is_relay(self) -> bool:
        return self.group == self.Group.RELAY

    @property
    def is_mixed(self) -> bool:
        """Смешанная эстафета: 2 мужчины и 2 женщины."""
        return self.is_relay and "mixed" in self.code

    @property
    def result_hint(self) -> str:
        return {"time": "7.25 или 1:58.40", "distance": "6.80", "points": "5600"}[self.unit]


class MeetRecordSet(models.Model):
    """Таблица рекордов турнира, который проводится каждый год (турнир памяти Карбышева). Соревнования турнира
    ссылаются на неё: результат лучше рекорда отмечается как рекорд турнира и сам становится рекордом."""

    name = models.CharField("турнир", max_length=250)
    hand_timing_addition = models.DecimalField(
        "добавка к ручному времени, с", max_digits=4, decimal_places=2, default=0,
        help_text="По регламенту: в беге, где ручной хронометраж, рекорд фиксируется с добавлением 0,40 с")

    class Meta:
        ordering = ["name"]
        verbose_name = "рекорды турнира"
        verbose_name_plural = "рекорды турниров"

    def __str__(self):
        return self.name


DAY_OVER_QUIET = timedelta(minutes=15)   # после конца программы ещё столько без данных Lynx и ввода — день закончен


class Competition(models.Model):
    class Level(models.TextChoices):
        CHAMPIONSHIP = "championship", "Чемпионат"
        YOUTH = "youth", "Первенство"
        CUP = "cup", "Кубок"
        OPEN = "open", "Открытые старты"
        OTHER = "other", "Другое"

    class Season(models.TextChoices):
        INDOOR = "indoor", "Шорт-трек"
        OUTDOOR = "outdoor", "Стадион"
        ROAD = "road", "Шоссе"
        CROSS = "cross", "Кросс"

    class EntriesMode(models.TextChoices):
        ENTRIES = "entries", "Через систему заявок"
        OPEN = "open", "Без заявок: участников вносит секретарь, результаты сразу в онлайне"

    STATUS_LABELS = {
        "soon": "Скоро приём",
        "open": "Приём заявок",
        "closed": "Заявка закрыта",
        "running": "Идёт",
        "finished": "Завершено",
    }

    name = models.CharField("название", max_length=250)
    level = models.CharField("тип", max_length=20, choices=Level.choices, default=Level.CHAMPIONSHIP)
    season = models.CharField("формат", max_length=10, choices=Season.choices, default=Season.INDOOR)
    city = models.CharField("город", max_length=100)
    file_code = models.CharField(
        "код для файлов протоколов", max_length=12, blank=True,
        validators=[RegexValidator(r"^[A-Z0-9]{2,12}$", "Только латинские заглавные буквы и цифры, 2–12 знаков")],
        help_text="Короткий код в начале имени PDF, например KARB26 или CHRB26. Пусто: C и номер соревнования")
    venue = models.CharField("место проведения", max_length=200, blank=True)
    arena = models.ForeignKey("Venue", verbose_name="спортивный объект", on_delete=models.SET_NULL, null=True,
                              blank=True, related_name="competitions",
                              help_text="От объекта зависит число дорожек в жеребьёвке")
    start_date = models.DateField("начало")
    end_date = models.DateField("окончание")
    entries_open_at = models.DateTimeField("приём заявок с", null=True, blank=True)
    entries_deadline = models.DateTimeField("приём заявок до")
    published = models.BooleanField("опубликовано", default=True)
    is_test = models.BooleanField(
        "тестовое", default=False,
        help_text="Для проверки онлайна и Lynx: старты не попадают в карточки спортсменов, "
                  "участники без карточки не попадают в базу (очередь «Из онлайна»)")
    # Без заявок: участников вносит секретарь (Excel, вручную или из Lynx), результаты вводят операторы по PIN
    # и они сразу видны в онлайне как неофициальные
    entries_mode = models.CharField(
        "как набираются участники", max_length=10, choices=EntriesMode.choices, default=EntriesMode.ENTRIES,
        help_text="Без заявок: команды не подают заявки, секретарь загружает участников из Excel, добавляет вручную "
                  "или их приносит Lynx; ручной ввод виден в онлайне сразу как «Неофициально»")
    foreign_entries = models.BooleanField(
        "иностранцы подают заявку сами на сайте", default=False,
        help_text="Форма для спортсменов из других стран: без базы и лицензии БФЛА, с антидопинговым сертификатом, "
                  "PB и SB. Принимает секретарь в «Заявках команд».")
    entries_public = models.BooleanField("список заявленных виден до дедлайна", default=False)

    # Командное соревнование: командный зачёт, лимиты спортсменов от команды. Личное: без команд и ограничений
    team_scoring = models.BooleanField(
        "командный зачёт", default=True,
        help_text="Выключите для личных соревнований: нет командного зачёта, лимитов на число спортсменов и участия «к»")
    # Диапазон нагрудных номеров: номера выдаются по порядку при формировании окончательных заявок
    callroom_published_at = models.DateTimeField("расписание call room опубликовано", null=True, blank=True)
    start_published_at = models.DateTimeField("стартовые протоколы опубликованы", null=True, blank=True)
    secretaries = models.ManyToManyField(
        settings.AUTH_USER_MODEL, verbose_name="секретари", blank=True, related_name="secretary_of",
        help_text="Кто ведёт заявки, старт и результаты. Пусто: любой организатор.")
    bib_from = models.PositiveIntegerField("нагрудные номера с", default=1)
    bib_to = models.PositiveIntegerField("нагрудные номера по", default=999)
    # Командный зачёт по положению (только для командных соревнований)
    scoring_system = models.CharField(
        "система подсчёта очков", max_length=10, default="table1",
        choices=[("table1", "Таблица № 1: 8-7-6-5-4-3-2-1, коэффициенты МС и МСМК"),
                 ("table2", "Таблица № 2: 7-6-5-4-3-2-1"),
                 ("custom", "Своя таблица очков по местам"),
                 ("places", "По местам: 1 место = 1 очко, меньше лучше")])
    scoring_custom = models.CharField("своя таблица очков", max_length=120, blank=True,
                                      help_text="Очки за 1, 2, 3... место через запятую, например 10,8,6,5,4,3,2,1")
    scoring_best_n = models.PositiveSmallIntegerField("в зачёт идут лучших результатов", null=True, blank=True,
                                                      help_text="Пусто: идут все результаты")
    scoring_relays = models.PositiveSmallIntegerField("эстафет в зачёт сверх лучших", default=0)
    scoring_relays_in_best = models.BooleanField(
        "эстафеты входят в N лучших", default=False,
        help_text="Спартакиада ДЮСШ: 12 лучших результатов вместе с эстафетами. Выключено: эстафеты идут сверх N")
    scoring_min_rank = models.CharField("минимальный разряд для очков", max_length=4, blank=True,
                                        choices=[("", "без условия"), ("3", "не ниже 3-го"), ("2", "не ниже 2-го"),
                                                 ("1", "не ниже 1-го"), ("КМС", "не ниже КМС")])
    # Чемпионат ветеранов (WMA): группы по 5 лет по возрасту на день старта, коэффициенты WMA, абсолютный
    # результат, свой командный зачёт (очки WA за абсолютный результат, N лучших мужчин и M лучших женщин)
    masters = models.BooleanField(
        "чемпионат ветеранов (WMA)", default=False,
        help_text="Группы М35-39, Ж40-44 … по возрасту на день старта, коэффициенты WMA 2023, абсолютный результат "
                  "и место в абсолюте, снаряды по группам, командный зачёт ветеранов")
    masters_min_age = models.PositiveSmallIntegerField(
        "ветераны: с какого возраста в зачёте", default=35, help_text="Моложе — вне конкурса (группа М30-34 и младше)")
    masters_best_men = models.PositiveSmallIntegerField("ветераны: в зачёт лучших результатов мужчин", default=5)
    masters_best_women = models.PositiveSmallIntegerField("ветераны: в зачёт лучших результатов женщин", default=3)
    # Числа из положения, проверки заявки берут их отсюда
    team_limit = models.PositiveSmallIntegerField("спортсменов от команды в виде", default=3)
    max_team_disciplines = models.PositiveSmallIntegerField("видов на спортсмена", default=2)
    max_team_relays = models.PositiveSmallIntegerField("эстафет на спортсмена", default=1)
    license_blocks = models.BooleanField("лицензия БФЛА блокирует заявку", default=True)
    antidoping_blocks = models.BooleanField("антидопинг блокирует заявку", default=True)
    school_required = models.BooleanField("учреждение обязательно", default=False)
    affiliation_mode = models.CharField(
        "принадлежность в протоколах", max_length=10,
        choices=[("region", "Область или страна"), ("school", "Спортивная школа")], default="region",
        help_text="Одна графа «Принадлежность» в стартовых, Lynx и выгрузке Excel",
    )

    # Спартакиада ДЮСШ: команды — спортивные школы из списка соревнования (CompetitionTeam). Список ведут
    # представители областей, школы получают приглашение на почту и подают заявку сами. «к» только у этих школ
    school_teams = models.BooleanField(
        "команды — спортивные школы из списка (спартакиада ДЮСШ)", default=False,
        help_text="Представитель области выбирает отобравшиеся школы и приглашает их по почте; в командный зачёт "
                  "идут только эти школы, остальные заявляются лично. Принадлежность в протоколах — школа")

    image = models.ImageField("картинка", upload_to="competitions/images/", blank=True,
                              help_text="Обложка в календаре и в шапке соревнования, лучше 16:9, от 1200×675")
    protocol_logo = models.ImageField("логотип в шапке протоколов", upload_to="competitions/protocol/", blank=True,
                                      help_text="Печатается сверху стартовых и итоговых протоколов, лучше PNG с прозрачным фоном")
    partners_image = models.ImageField("партнёры внизу протоколов", upload_to="competitions/protocol/", blank=True,
                                       help_text="Одна картинка-полоса с логотипами партнёров, печатается внизу каждого протокола")
    regulations = models.FileField("положение", upload_to="competitions/", blank=True,
                                   validators=[document_extensions, document_content])
    photo_report_url = models.URLField("фотоотчёт (ссылка)", blank=True, help_text="Ссылка на альбом с фото соревнования")
    lynx_live = models.BooleanField("в эфире: принимать результаты из Lynx", default=False,
                                    help_text="Поставьте перед стартом, снимите после соревнования. Пока галочка стоит, данные с судейских ноутбуков Lynx идут в это соревнование и видны на странице «Онлайн». Без галочки данные только пишутся в журнал приёмника. В эфире одно соревнование на группу портов.")
    lynx_group = models.PositiveSmallIntegerField("группа портов Lynx", default=0, choices=[
        (0, "1: порты 2001–2031"), (1, "2: порты 2101–2131"), (2, "3: порты 2201–2231")],
        help_text="Нужна, только если одновременно идут два соревнования: ноутбуки каждого шлют на порты своей группы. Если соревнование одно, оставьте «1».")
    lynx_ports = models.BooleanField("старые порты Lynx 2001–2231", default=False,
                                     help_text="На время перехода на Сборщики LIMIT: пока галочка стоит, данные с портов "
                                               "2001–2231 тоже принимаются в это соревнование. Снимите, когда все "
                                               "ноутбуки шлют через Сборщик.")
    # Ключ для Сборщика LIMIT (приём /ws/lynx-ingest/): в базе только SHA-256, сам ключ показывается один раз
    lynx_key_hash = models.CharField("хеш ключа Сборщика", max_length=64, blank=True, editable=False)
    lynx_key_at = models.DateTimeField("ключ Сборщика выпущен", null=True, blank=True, editable=False)
    rules_file = models.FileField("регламент", upload_to="competitions/", blank=True,
                                  validators=[document_extensions, document_content])
    schedule_file = models.FileField("расписание", upload_to="competitions/", blank=True,
                                     validators=[document_extensions, document_content])
    contacts = models.TextField("описание и контакты", blank=True,
                                help_text="Показывается на вкладке «Информация». Пустая строка начинает новый абзац")
    meet_records = models.ForeignKey(MeetRecordSet, verbose_name="рекорды турнира", on_delete=models.SET_NULL,
                                     null=True, blank=True, related_name="competitions",
                                     help_text="Результат лучше рекорда турнира отмечается MR и сам становится рекордом")
    records_file = models.FileField("рекорды турнира (файл)", upload_to="competitions/", blank=True,
                                    validators=[document_extensions, document_content])

    class Meta:
        ordering = ["start_date", "name"]
        verbose_name = "соревнование"
        verbose_name_plural = "соревнования"


    @property
    def cover_url(self) -> str:
        """Обложка для календаря и шапки: WebP 640 px вместо загруженного оригинала."""
        from apps.competitions.services.images import cover_url

        return cover_url(self.image)

    def __str__(self):
        return self.name

    @property
    def is_indoor(self) -> bool:
        """Манеж: ветра нет ни в беге, ни в прыжках."""
        return self.season == self.Season.INDOOR or bool(self.arena_id and self.arena.kind == "indoor")

    def school_teams_by_school(self) -> dict:
        """Команды спартакиады по школе (один запрос на объект соревнования)."""
        cached = getattr(self, "_school_teams", None)
        if cached is None:
            cached = {t.school_id: t for t in self.school_team_list.select_related("school", "school__region")}
            self._school_teams = cached
        return cached

    def team_label(self, school) -> str:
        """Принадлежность в протоколах: «9_ГОЦОР Гомель» у команды из списка, иначе название школы."""
        team = self.school_teams_by_school().get(school.pk) if self.school_teams else None
        return team.label if team else school.name

    def status(self, now: datetime | None = None) -> str:
        now = now or timezone.now()
        today = timezone.localdate(now)
        if today > self.end_date:
            return "finished"
        if today >= self.start_date:
            if today == self.end_date and self._day_over(now):
                return "finished"              # последний день: программа закончилась, не ждём полуночи
            return "running"
        if self.entries_mode == "open":
            return "closed"                    # без заявок: до старта приёма нет, кнопки «Заявить» тоже
        if self.entries_open_at and now < self.entries_open_at:
            return "soon"
        if now <= self.entries_deadline:
            return "open"
        return "closed"

    def _day_over(self, now: datetime) -> bool:
        """Последний день закончился: прошло окно онлайна (конец последнего вида + 5 минут) и 15 минут нет ни данных
        Lynx, ни ввода результатов. Без расписания день идёт до полуночи, как раньше."""
        from apps.competitions.services import online_window

        window = online_window.window_for(self, timezone.localdate(now))
        return window is not None and now > window[1] and not online_window.data_since(self, now - DAY_OVER_QUIET, now)

    def final_ready(self) -> bool:
        """Все заявки команд окончательно сформированы: тогда доступны Excel окончательной заявки и стартовые протоколы."""
        from apps.entries.models import Entry

        entries = self.entries.exclude(status__in=[Entry.Status.DRAFT, Entry.Status.WITHDRAWN, Entry.Status.REJECTED])
        return entries.exists() and not entries.filter(final_at__isnull=True).exists()

    @property
    def online_active(self) -> bool:
        """Онлайн идёт: секретарь включил «в эфире» или соревнование сегодня и старт опубликован.
        Тогда вкладка «Онлайн» стоит первой и мигает; в остальное время её нет.
        Вкладка горит весь день соревнования; по расписанию дня меняется только кнопка в шапке сайта."""
        return bool(self.lynx_live or (self.start_published_at and self.status() == "running"))

    @property
    def is_open_mode(self) -> bool:
        """Соревнование без заявок: только старт, онлайн и протоколы."""
        return self.entries_mode == self.EntriesMode.OPEN

    def status_label(self) -> str:
        status = self.status()
        if self.is_open_mode and status in ("soon", "open", "closed"):
            return "Скоро"                     # приёма заявок нет
        return self.STATUS_LABELS[status]

    def entries_open(self, now: datetime | None = None) -> bool:
        return not self.is_open_mode and self.status(now) == "open"

    @property
    def count_fixed_on(self):
        """Количество участников фиксируется за 1 день до старта."""
        return self.start_date - timedelta(days=1)

    MONTHS_SHORT = ["янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]

    @property
    def days_label(self) -> str:
        """Числа для карточки: «9–11», «30.09–07.10» если месяцы разные, «10» если один день."""
        s, e = self.start_date, self.end_date
        if s == e:
            return str(s.day)
        if s.month == e.month:
            return f"{s.day}–{e.day}"
        return f"{s.day} {self.MONTHS_SHORT[s.month - 1]} – {e.day}"

    @property
    def month_label(self) -> str:
        return self.MONTHS_SHORT[self.end_date.month - 1]

    @property
    def duration_label(self) -> str:
        n = (self.end_date - self.start_date).days + 1
        if n % 10 == 1 and n % 100 != 11:
            word = "день"
        elif n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
            word = "дня"
        else:
            word = "дней"
        return f"{n} {word}"

    def deadline_urgent(self, now: datetime | None = None) -> bool:
        """Меньше 3 суток до конца приёма: метка красная."""
        now = now or timezone.now()
        return self.status(now) == "open" and self.entries_deadline - now <= timedelta(days=3)

    def sorted_age_groups(self) -> list["AgeGroup"]:
        order = [c for c, _ in AgeGroup.Category.choices]
        return sorted(self.age_groups.all(), key=lambda g: order.index(g.category))

    def age_groups_label(self) -> str:
        return ", ".join(str(g) for g in self.sorted_age_groups())


class AgeGroup(models.Model):
    """Возрастная группа соревнования с годами рождения на этот сезон."""

    class Category(models.TextChoices):
        U14 = "U14", "U14"
        U16 = "U16", "U16"
        U18 = "U18", "U18"
        U20 = "U20", "U20"
        U23 = "U23", "U23"
        SEN = "SEN", "Взрослые"
        MAS = "MAS", "Ветераны"

    competition = models.ForeignKey(Competition, on_delete=models.CASCADE, related_name="age_groups")
    category = models.CharField("категория", max_length=3, choices=Category.choices)
    birth_year_from = models.PositiveSmallIntegerField("год рождения с", null=True, blank=True)
    birth_year_to = models.PositiveSmallIntegerField("год рождения по", null=True, blank=True)

    class Meta:
        ordering = ["competition", "category"]
        unique_together = [("competition", "category")]
        verbose_name = "возрастная группа"
        verbose_name_plural = "возрастные группы"

    def __str__(self):
        title = self.get_category_display()
        if self.category == self.Category.SEN:
            return title
        if self.birth_year_from and self.birth_year_to:
            return f"{title} ({self.birth_year_from}-{self.birth_year_to})"
        if self.birth_year_to:
            return f"{title} ({self.birth_year_to} и старше)"
        return title


class CompetitionEvent(models.Model):
    """Вид программы: дисциплина в группе и поле, со временем старта."""

    competition = models.ForeignKey(Competition, on_delete=models.CASCADE, related_name="events")
    discipline = models.ForeignKey(Discipline, verbose_name="дисциплина", on_delete=models.PROTECT)
    age_group = models.ForeignKey(AgeGroup, verbose_name="группа", on_delete=models.RESTRICT, related_name="events")
    sex = models.CharField("пол", max_length=1, choices=Discipline.Sex.choices)
    start_at = models.DateTimeField("старт", null=True, blank=True)
    team_limit = models.PositiveSmallIntegerField("лимит «к», если не как в соревновании", null=True, blank=True)
    standard = models.CharField("норматив допуска", max_length=20, blank=True)
    # Вес снаряда на этих соревнованиях, если не как обычно у группы: «600 г», «1,5 кг». По нему ЛР и СБ в колонках
    implement = models.CharField("вес снаряда, если не как у группы", max_length=20, blank=True)
    # Стартовый протокол
    lynx_number = models.PositiveIntegerField("номер вида в Lynx", null=True, blank=True)
    lanes = models.PositiveSmallIntegerField("дорожек", null=True, blank=True,
                                             help_text="Пусто: по умолчанию для дисциплины и сезона")
    per_heat = models.PositiveSmallIntegerField("человек в забеге без дорожек", null=True, blank=True)
    heat_interval = models.PositiveSmallIntegerField("минут между забегами", default=5)
    callroom_open_min = models.PositiveSmallIntegerField("call room: за сколько минут до начала открывается регистрация",
                                                         null=True, blank=True)
    results_official_at = models.DateTimeField("результаты утверждены секретарём", null=True, blank=True)
    round_plan = models.JSONField("запланированные круги вида", default=list, blank=True,
                                  help_text="[{'dest': 'final', 'day': '2027-02-21', 'time': '16:05'}]")
    official_round = models.PositiveSmallIntegerField("последний утверждённый круг", null=True, blank=True)
    # Пересмотр после протеста (Дима, 15.12.2026): утверждение не снимается, вид в статусе «Пересмотр», правка открыта.
    # При утверждении без правок время прежнее, с правками — новое и «утверждён с правками» (protocols/services/approval).
    review_at = models.DateTimeField("на пересмотре с", null=True, blank=True)
    review_hash = models.CharField("результаты на начало пересмотра", max_length=40, blank=True)
    official_amended = models.BooleanField("утверждён с правками", default=False)
    bar_heights = models.TextField("подъём высот (высота, шест)", blank=True,
                                   help_text="Высоты через пробел по возрастанию: 1.70 1.75 1.80")
    advance_place = models.PositiveSmallIntegerField("выходят по месту из каждого забега", null=True, blank=True)
    advance_time = models.PositiveSmallIntegerField("выходят по времени", null=True, blank=True)
    advance_rules = models.JSONField("правила выхода в следующий круг", default=list, blank=True)
    combined_program = models.CharField(
        "виды многоборья", max_length=120, blank=True,
        help_text="по порядку, через запятую: 100, LJ, SP, HJ, 400. Пусто — стандартная программа дисциплины")
    combined_times = models.JSONField(
        "начало видов многоборья", default=list, blank=True,
        help_text="по порядку видов: «2026-12-04 10:00», пусто — время не указано")
    combined_lynx_from = models.PositiveIntegerField(
        "номер 1-го вида многоборья в Lynx", null=True, blank=True,
        help_text="виды многоборья идут в Lynx подряд: 9401, 9402, …")
    # Общий старт: вид бежит/идёт одним забегом с другим видом (ходьба 21 км м + ж, марафон). В Lynx один вид
    # с номером основного, результаты раскладываются по своим видам по нагрудному номеру.
    joint_with = models.ForeignKey("self", verbose_name="общий старт с видом", on_delete=models.SET_NULL, null=True,
                                   blank=True, related_name="joint_events")
    multi_round = models.BooleanField("несколько кругов (забеги, полуфинал, финал; квалификация и финал)", default=False)
    schedule_durations = models.JSONField(
        "длительность в техническом расписании, минут", default=dict, blank=True,
        help_text="Правка секретаря по кругам вида; пусто: длительность считается сама")
    # Рекорд РБ и лучший результат сезона для шапки вида: снимок на 00:00 дня соревнований (один раз в день).
    # Дальше их меняет только результат этого вида на этих соревнованиях. {"day", "record", "sb"}
    bests_snapshot = models.JSONField("рекорд и СБ на начало дня", default=dict, blank=True)

    class Meta:
        ordering = ["competition", "start_at", "discipline__sort_order"]
        unique_together = [("competition", "discipline", "age_group", "sex")]
        verbose_name = "вид программы"
        verbose_name_plural = "программа"

    def __str__(self):
        return f"{self.discipline.name} {self.get_sex_display().lower()}, {self.age_group.get_category_display()}"

    @property
    def sex_label(self) -> str:
        """М, Ж; у смешанной эстафеты пусто: «смешанная» уже в названии вида."""
        return {"M": "М", "F": "Ж"}.get(self.sex, "")

    @property
    def full_label(self) -> str:
        """С возрастной группой всегда: так назывались виды в прежних файлах Excel."""
        return " ".join(p for p in (self.discipline.name, self.sex_label, self.age_group.get_category_display()) if p)

    @property
    def short_label(self) -> str:
        """«60 м М» для взрослых, «60 м М U18» для остальных групп."""
        if self.age_group.category == "SEN":
            return f"{self.discipline.name} {self.sex_label}".strip()
        return self.full_label

    @property
    def title_label(self) -> str:
        """Заголовок страницы вида: «60 м · юноши U18», «60 м · мужчины»."""
        from apps.protocols.services.naming import sex_group

        group = sex_group(self.sex, self.age_group.category)
        return f"{self.discipline.name} · {group.lower()}" if group else self.discipline.name


class CompetitionTeam(models.Model):
    """Команда спартакиады ДЮСШ: спортивная школа, отобравшаяся от области. Номер печатается в протоколах
    («9_ГОЦОР_Гомель»), зачёт идёт отдельно среди городских и районных школ."""

    class Category(models.TextChoices):
        CITY = "city", "Городская"
        DISTRICT = "district", "Районная"

    competition = models.ForeignKey(Competition, on_delete=models.CASCADE, related_name="school_team_list")
    school = models.ForeignKey("athletes.SportsSchool", verbose_name="спортивная школа", on_delete=models.PROTECT,
                               related_name="competition_teams")
    number = models.PositiveSmallIntegerField("номер", null=True, blank=True)
    category = models.CharField("зачёт", max_length=10, choices=Category.choices, default=Category.CITY)
    email = models.EmailField("почта представителя школы", blank=True)
    invited_at = models.DateTimeField("приглашение отправлено", null=True, blank=True)
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="добавил", on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["competition", "number", "id"]
        unique_together = [("competition", "school")]
        verbose_name = "команда спортивной школы"
        verbose_name_plural = "команды спортивных школ"

    def __str__(self):
        return self.label

    @property
    def label(self) -> str:
        """Название в протоколах: «9_ГОЦОР Гомель»."""
        return f"{self.number}_{self.school.name}" if self.number else self.school.name


class Venue(models.Model):
    """Спортивный объект, где проводят соревнования: число дорожек вводится один раз и подставляется в жеребьёвку."""

    class Kind(models.TextChoices):
        STADIUM = "stadium", "Стадион"
        INDOOR = "indoor", "Манеж (шорт-трек)"

    name = models.CharField("название", max_length=200, unique=True)
    city = models.CharField("город", max_length=100, blank=True)
    kind = models.CharField("тип", max_length=10, choices=Kind.choices, default=Kind.STADIUM)
    lanes = models.PositiveSmallIntegerField("дорожек на стадионе", default=8,
                                             help_text="Обычно 8, бывает меньше")
    straight_lanes = models.PositiveSmallIntegerField("дорожек в спринте по прямой", default=8,
                                                      help_text="60 м и 60 м с/б в манеже")
    oval_lanes = models.PositiveSmallIntegerField("дорожек по кругу", default=6,
                                                  help_text="200, 300 и 400 м в манеже (шорт-трек)")

    class Meta:
        ordering = ["name"]
        verbose_name = "спортивный объект"
        verbose_name_plural = "спортивные объекты"

    def __str__(self):
        return f"{self.name}, {self.city}" if self.city else self.name

    def summary(self) -> str:
        if self.kind == self.Kind.STADIUM:
            return f"стадион, {self.lanes} дор."
        return f"манеж: прямая {self.straight_lanes}, круг {self.oval_lanes} дор."
