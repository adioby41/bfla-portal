"""Кабинет организатора на сайте: соревнования, настройки по положению, группы и программа."""

from datetime import datetime

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import ProtectedError, RestrictedError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.models import Profile
from apps.accounts.roles import can_manage, is_federation_admin, is_organizer, managed_competitions

from .models import AgeGroup, Competition, CompetitionEvent, Discipline, Venue
from .services import import_apply, import_excel

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _organizer(request, obj=None):
    if not is_organizer(request.user):
        raise PermissionDenied("Только для организатора")
    if obj is not None and not can_manage(request.user, obj):
        raise PermissionDenied("Это соревнование ведёт другой секретарь")


def _federation(request):
    """Создавать и менять соревнования, программу и загружать их из Excel может только администратор федерации.
    Организатор и секретарь ведут заявки и старт."""
    if not is_federation_admin(request.user):
        raise PermissionDenied("Соревнования создаёт и меняет администратор федерации")


class CompetitionForm(forms.ModelForm):
    # Объекта нет в базе: его можно описать прямо здесь, он сохранится в базу и выберется
    new_arena_name = forms.CharField(label="Название нового объекта", required=False, max_length=200)
    new_arena_kind = forms.ChoiceField(label="Тип", required=False, choices=Venue.Kind.choices, initial="stadium")
    new_arena_lanes = forms.IntegerField(label="Дорожек на стадионе", required=False, min_value=1, max_value=12,
                                         initial=8)
    new_arena_straight = forms.IntegerField(label="Дорожек в спринте по прямой", required=False, min_value=1,
                                            max_value=12, initial=8)
    new_arena_oval = forms.IntegerField(label="Дорожек по кругу", required=False, min_value=1, max_value=12, initial=6)

    LABELS = {
        "level": ("Тип соревнования", None),
        "season": ("Формат", "Шорт-трек: без ветра, свои нормы разрядов"),
        "published": ("Опубликовано в календаре", None),
        "entries_mode": ("Как набираются участники", "Без заявок: команды не подают заявки, участников вносит секретарь "
                         "(Excel, вручную или из Lynx), ручной ввод сразу виден в онлайне как «Неофициально»"),
        "entries_open_at": ("Приём заявок с", "Пусто: сразу после публикации"),
        "entries_public": ("Список заявленных виден всем до дедлайна", None),
        "foreign_entries": ("Иностранцы подают заявку сами на сайте", None),
        "license_blocks": ("Нет действующей лицензии БФЛА", None),
        "antidoping_blocks": ("Нет антидопингового сертификата", None),
        "school_required": ("Не указано учреждение (СУСУ)", None),
        "team_scoring": ("Есть командный зачёт", "Выключите для личных соревнований: нет командного зачёта, "
                         "лимитов и участия «к»"),
        "school_teams": ("Команды — спортивные школы из списка (спартакиада ДЮСШ)",
                         "Представитель области выбирает отобравшиеся школы и приглашает их по почте. «к» только у "
                         "этих школ, остальные заявляются лично. В протоколах — школа, итог отдельно у городских и "
                         "районных"),
        "team_limit": ("«к» от команды в виде", "Свой лимит для вида можно задать в программе"),
        "max_team_disciplines": ("Видов на спортсмена «к»", None),
        "max_team_relays": ("Эстафет на спортсмена «к»", None),
        "scoring_system": ("Очки за места", None),
        "scoring_custom": ("Своя таблица очков", "Через запятую за 1, 2, 3… место, например 8,7,6,5,4,3,2,1"),
        "scoring_min_rank": ("Минимальный разряд для очков", "Ниже этого разряда место есть, очков нет"),
        "scoring_best_n": ("Сколько лучших результатов в зачёт (N)", "Пусто: идут все результаты"),
        "scoring_relays": ("Эстафет сверх N", "Например, 30 + 2: N = 30, эстафет 2"),
        "scoring_relays_in_best": ("Эстафеты считаются внутри N", "Спартакиада ДЮСШ: 12 лучших вместе с "
                                   "эстафетами. Выключено: эстафеты идут сверх N"),
        "affiliation_mode": ("Графа «Принадлежность»", "В стартовых, итоговых, Lynx и Excel. У спартакиады "
                             "ДЮСШ всегда школа"),
        "bib_from": ("Нагрудные номера с", None),
        "bib_to": ("Нагрудные номера по", "Выдаются по порядку при окончательной заявке"),
        "file_code": ("Код в имени файлов протоколов", None),
        "meet_records": ("Рекорды турнира", None),
        "records_file": ("Рекорды турнира (файл для скачивания)", None),
        "image": ("Обложка", None),
        "contacts": ("Описание и контакты", None),
        "photo_report_url": ("Фотоотчёт (ссылка)", None),
        "masters": ("Чемпионат ветеранов (WMA)", "Группы по 5 лет на день старта, коэффициенты WMA 2023, абсолютный "
                    "результат. Командный зачёт ветеранов — очки WA, настройки ниже"),
        "masters_min_age": ("С какого возраста в зачёте", "Моложе — вне конкурса"),
        "masters_best_men": ("Лучших результатов мужчин", None),
        "masters_best_women": ("Лучших результатов женщин", None),
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Поля командного зачёта отключаются на странице, когда зачёта нет: в запрос они не приходят
        for name in ("bib_from", "bib_to", "scoring_system", "scoring_relays", "team_limit", "max_team_disciplines",
                     "max_team_relays", "scoring_min_rank", "lynx_group", "entries_mode", "masters_min_age",
                     "masters_best_men", "masters_best_women"):
            if name in self.fields:
                self.fields[name].required = False
        # Подписи и подсказки на странице настроек (в модели и миграциях не меняются)
        for name, (label, help_text) in self.LABELS.items():
            if name in self.fields:
                if label:
                    self.fields[name].label = label
                if help_text is not None:
                    self.fields[name].help_text = help_text
        if "secretaries" in self.fields:
            field = self.fields["secretaries"]
            field.widget = forms.CheckboxSelectMultiple()
            field.queryset = (get_user_model().objects.filter(is_active=True, profile__role=Profile.Role.ORGANIZER)
                              .order_by("last_name", "first_name", "username"))
            field.label_from_instance = lambda u: u.get_full_name() or u.username

    class Meta:
        model = Competition
        fields = ["name", "level", "season", "city", "file_code", "venue", "arena", "start_date", "end_date", "entries_open_at",
                  "entries_deadline", "published", "is_test", "entries_mode", "entries_public", "foreign_entries", "masters", "masters_min_age", "masters_best_men", "masters_best_women", "team_scoring", "scoring_system", "scoring_custom", "scoring_best_n", "scoring_relays", "scoring_relays_in_best", "scoring_min_rank", "bib_from", "bib_to", "team_limit", "max_team_disciplines",
                  "max_team_relays", "license_blocks", "antidoping_blocks", "school_required", "affiliation_mode", "school_teams", "contacts",
                  "image", "protocol_logo", "partners_image", "regulations", "rules_file", "schedule_file", "records_file", "meet_records", "photo_report_url", "lynx_live", "lynx_group", "secretaries"]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "end_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "entries_open_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "entries_deadline": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "contacts": forms.Textarea(attrs={"rows": 3}),
        }

    def clean(self):
        data = super().clean()
        if not data.get("entries_mode"):
            # поле не пришло (старый шаблон, импорт): режим не меняется, у нового соревнования — через заявки
            data["entries_mode"] = (self.instance.entries_mode if self.instance and self.instance.pk
                                    else Competition.EntriesMode.ENTRIES)
        if data.get("lynx_group") in (None, ""):
            data["lynx_group"] = self.instance.lynx_group if self.instance and self.instance.pk else 0
        if data.get("lynx_live"):
            busy = Competition.objects.filter(lynx_live=True, lynx_ports=True, lynx_group=data.get("lynx_group") or 0)
            if self.instance.pk:
                busy = busy.exclude(pk=self.instance.pk)
            if busy.exists():
                self.add_error("lynx_live", f"В этой группе портов уже в эфире «{busy.first().name}». "
                                            "Выберите другую группу или снимите галочку у того соревнования.")
        new_name = (data.get("new_arena_name") or "").strip()
        if new_name:
            kind = data.get("new_arena_kind") or "stadium"
            venue, _ = Venue.objects.get_or_create(name=new_name, defaults={
                "city": data.get("city") or "", "kind": kind, "lanes": data.get("new_arena_lanes") or 8,
                "straight_lanes": data.get("new_arena_straight") or 8, "oval_lanes": data.get("new_arena_oval") or 6})
            data["arena"] = self.instance.arena = venue
        if data.get("arena") and not data.get("venue"):
            data["venue"] = data["arena"].name  # место проведения берётся из объекта
        keep = self.instance if self.instance and self.instance.pk else None
        for name, default in (("team_limit", 3), ("max_team_disciplines", 2), ("max_team_relays", 1)):
            if data.get(name) in (None, ""):
                data[name] = getattr(keep, name, default) if keep else default
        if not data.get("team_scoring"):
            # командного зачёта нет: настройки зачёта не меняются
            defaults = {"scoring_system": "table1", "scoring_custom": "", "scoring_best_n": None, "scoring_relays": 0,
                        "scoring_min_rank": ""}
            for name, default in defaults.items():
                data[name] = getattr(keep, name) if keep else default
            data["scoring_system"] = data.get("scoring_system") or "table1"
        data["scoring_system"] = data.get("scoring_system") or "table1"
        custom = (data.get("scoring_custom") or "").strip()
        if data["scoring_system"] == "custom":
            try:
                values = [int(x) for x in custom.replace(";", ",").split(",") if x.strip()]
            except ValueError:
                values = []
            if not values or values != sorted(values, reverse=True):
                self.add_error("scoring_custom", "Очки за места через запятую по убыванию, например 10,8,6,5,4,3,2,1")
            else:
                data["scoring_custom"] = ",".join(str(v) for v in values)
        data["scoring_relays"] = data.get("scoring_relays") or 0
        for name, default in (("masters_min_age", 35), ("masters_best_men", 5), ("masters_best_women", 3)):
            if data.get(name) in (None, ""):
                data[name] = getattr(keep, name, default) if keep else default
        if data.get("school_teams"):
            data["affiliation_mode"] = "school"  # спартакиада: в протоколах команда-школа
        data["bib_from"] = data.get("bib_from") or 1
        data["bib_to"] = data.get("bib_to") or 999
        if data["bib_from"] > data["bib_to"]:
            self.add_error("bib_to", "Конец диапазона номеров меньше начала")
        if data.get("start_date") and data.get("end_date") and data["end_date"] < data["start_date"]:
            self.add_error("end_date", "Окончание раньше начала.")
        if data.get("entries_open_at") and data.get("entries_deadline") and data["entries_deadline"] <= data["entries_open_at"]:
            self.add_error("entries_deadline", "Приём заявок заканчивается раньше, чем начинается.")
        return data


class RegulationForm(CompetitionForm):
    """Часть настроек «по положению», которую правит секретарь: командный зачёт, лимиты, номера, принадлежность."""

    class Meta(CompetitionForm.Meta):
        fields = ["masters", "masters_min_age", "masters_best_men", "masters_best_women",
                  "team_scoring", "scoring_system", "scoring_custom", "scoring_best_n", "scoring_relays",
                  "scoring_relays_in_best", "scoring_min_rank", "team_limit", "max_team_disciplines", "max_team_relays",
                  "bib_from", "bib_to", "affiliation_mode", "school_teams"]
        widgets = {}


class AgeGroupForm(forms.ModelForm):
    class Meta:
        model = AgeGroup
        fields = ["category", "birth_year_from", "birth_year_to"]


class EventForm(forms.Form):
    discipline = forms.ModelChoiceField(Discipline.objects.all(), label="Вид")
    sex = forms.ChoiceField(choices=Discipline.Sex.choices, label="Пол")
    age_group = forms.ModelChoiceField(AgeGroup.objects.none(), label="Группа")
    day = forms.DateField(label="Дата", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    at = forms.TimeField(label="Время", required=False, widget=forms.TimeInput(attrs={"type": "time"}))
    team_limit = forms.IntegerField(label="Свой лимит «к»", required=False, min_value=0)
    standard = forms.CharField(label="Норматив", required=False, max_length=20)
    round = forms.ChoiceField(label="Круг", required=False, choices=[
        ("", "Один круг"), ("heats", "Забеги или квалификация (первый круг)"), ("semi", "Полуфинал"), ("final", "Финал"),
        ("finalA", "Финал А"), ("finalB", "Финал Б")])

    def __init__(self, competition, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["age_group"].queryset = competition.age_groups.all()


@login_required
def manage(request):
    _organizer(request)
    competitions = managed_competitions(
        request.user, Competition.objects.prefetch_related("age_groups").order_by("-start_date"))
    # Соревнование, которое уже завершилось по датам, уходит во вкладку «Прошедшие»
    today = timezone.localdate()
    past = competitions.filter(end_date__lt=today)
    current = competitions.exclude(end_date__lt=today)
    tab = "past" if request.GET.get("tab") == "past" else "current"
    errors = []
    if request.method == "POST" and request.FILES.get("file"):
        _federation(request)
        try:
            parsed = import_excel.parse_competitions(request.FILES["file"].read())
        except ValueError as exc:
            errors = [str(exc)]
        else:
            errors = parsed.errors
            if not errors:
                created, updated = import_apply.apply_competitions(parsed.rows)
                messages.success(request, f"Мероприятий создано: {created}, обновлено: {updated}. "
                                          "Программу каждого добавьте на странице «Программа».")
                return redirect("competitions:manage")
    return render(request, "competitions/manage/list.html", {
        "competitions": past if tab == "past" else current, "errors": errors, "tab": tab,
        "n_current": current.count(), "n_past": past.count()})


@login_required
def competitions_template(request):
    _federation(request)
    response = HttpResponse(import_excel.competitions_template(), content_type=XLSX)
    response["Content-Disposition"] = 'attachment; filename="meropriyatiya_shablon.xlsx"'
    return response


# Разделы страницы настроек по порядку работы над соревнованием (оглавление сверху страницы)
SETTINGS_SECTIONS = [("set-main", "Основное"), ("set-entries", "Участники и заявки"),
                     ("set-team", "Команды и зачёт"), ("set-protocol", "Протоколы и номера"),
                     ("set-live", "Онлайн и Lynx"), ("set-page", "Страница соревнования")]


@login_required
def regulation(request, pk):
    """Настройки соревнования «по положению» для секретаря: командный зачёт, лимиты, нагрудные номера, принадлежность."""
    competition = get_object_or_404(Competition, pk=pk)
    _organizer(request, competition)
    form = RegulationForm(request.POST or None, instance=competition)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Настройки по положению сохранены.")
        return redirect("competitions:regulation", pk=competition.pk)
    return render(request, "competitions/manage/regulation.html", {"form": form, "competition": competition})


@login_required
def edit(request, pk=None):
    _federation(request)
    competition = get_object_or_404(Competition, pk=pk) if pk else None
    form = CompetitionForm(request.POST or None, request.FILES or None, instance=competition)
    if request.method == "POST" and form.is_valid():
        competition = form.save()
        messages.success(request, "Соревнование сохранено.")
        if not pk:
            return redirect("competitions:manage_program", pk=competition.pk)
        return redirect("competitions:manage_edit", pk=competition.pk)
    return render(request, "competitions/manage/edit.html", {
        "form": form, "competition": competition, "sections": SETTINGS_SECTIONS,
        "cover_specs": ["Обложка в календаре и в шапке соревнования", "Размер 1200 × 675 px (16 : 9), JPG или PNG",
                        "Если не загружать, ставится заглушка с логотипом БФЛА"],
        "logo_specs": ["Печатается сверху стартовых, итоговых и технических протоколов и окончательной заявки",
                       "Размер около 650 × 215 px (3 : 1), PNG с прозрачным фоном",
                       "В протоколе вписывается в рамку 55 × 18 мм (в окончательной заявке 50 × 16 мм)"],
        "partners_specs": ["Одна картинка-полоса с логотипами партнёров, печатается внизу каждого листа протокола на всю ширину",
                           "Размер 2200 × 280 px (8 : 1), PNG или JPG, до 2 МБ",
                           "Высота в протоколе до 22 мм (в окончательной заявке до 24 мм), выше уменьшится"]})


@login_required
@require_POST
def delete(request, pk):
    _federation(request)
    competition = get_object_or_404(Competition, pk=pk)
    name = competition.name
    competition.delete()
    messages.success(request, f"Соревнование «{name}» удалено вместе с программой, заявками и стартом.")
    return redirect("competitions:manage")


@login_required
def program(request, pk):
    _federation(request)
    competition = get_object_or_404(Competition, pk=pk)
    groups = list(competition.sorted_age_groups())
    group_form = AgeGroupForm(prefix="group")
    event_form = EventForm(competition, prefix="event")
    errors = []
    action = request.POST.get("action") if request.method == "POST" else None

    if action == "add_group":
        group_form = AgeGroupForm(request.POST, prefix="group")
        if group_form.is_valid():
            group = group_form.save(commit=False)
            group.competition = competition
            if competition.age_groups.filter(category=group.category).exists():
                group_form.add_error("category", "Такая группа уже есть.")
            else:
                group.save()
                return redirect("competitions:manage_program", pk=pk)
    elif action == "add_event":
        event_form = EventForm(competition, request.POST, prefix="event")
        if event_form.is_valid():
            d = event_form.cleaned_data
            start_at = None
            if d["day"]:
                start_at = timezone.make_aware(datetime.combine(d["day"], d["at"] or datetime.min.time()))
            round_key = d["round"]
            if d["discipline"].group in ("jump_h", "jump_v", "throw") and round_key in ("semi", "finalA", "finalB"):
                event_form.add_error("round", "В технических видах из квалификации выходят только в «Финал».")
            elif round_key in ("semi", "final", "finalA", "finalB"):
                event = CompetitionEvent.objects.filter(competition=competition, discipline=d["discipline"],
                                                        age_group=d["age_group"], sex=d["sex"]).first()
                if event is None:
                    event_form.add_error("round", "Сначала добавьте этот вид с первым кругом (забеги или квалификация).")
                elif not d["day"] or not d["at"]:
                    event_form.add_error("round", "Для круга укажите дату и время.")
                else:
                    plan = [p for p in (event.round_plan or []) if p.get("dest") != round_key]
                    plan.append({"dest": round_key, "day": d["day"].isoformat(), "time": d["at"].strftime("%H:%M")})
                    event.round_plan = plan
                    event.multi_round = True
                    event.save(update_fields=["round_plan", "multi_round"])
                    messages.success(request, "Круг добавлен в программу. Задайте правила выхода на странице вида, "
                                              "без них следующий круг не сформируется.")
                    return redirect("competitions:manage_program", pk=pk)
            else:
                defaults = {"start_at": start_at, "team_limit": d["team_limit"], "standard": d["standard"]}
                if round_key == "heats":
                    defaults["multi_round"] = True
                _, created = CompetitionEvent.objects.update_or_create(
                    competition=competition, discipline=d["discipline"], age_group=d["age_group"], sex=d["sex"],
                    defaults=defaults)
                messages.success(request, "Вид добавлен." if created else "Вид обновлён.")
                return redirect("competitions:manage_program", pk=pk)
    elif action == "upload" and request.FILES.get("file"):
        try:
            parsed_groups, parsed_program = import_excel.parse_program(request.FILES["file"].read(),
                                                                       import_apply.discipline_names())
        except ValueError as exc:
            errors = [str(exc)]
        else:
            errors = parsed_groups.errors + parsed_program.errors
            if not errors:
                import_apply.apply_program(competition, parsed_groups.rows, parsed_program.rows)
                messages.success(request, f"Групп: {len(parsed_groups.rows)}, видов: {len(parsed_program.rows)}.")
                return redirect("competitions:manage_program", pk=pk)

    events = competition.events.select_related("discipline", "age_group").order_by(
        "start_at", "discipline__sort_order", "sex")
    from apps.protocols.services import advance as advance_rules
    from .services import rounds as round_service

    events = list(events)
    for e in events:
        have = {t["dest"] for t in advance_rules.rules(e)}
        e.plan_rows = []
        for p in round_service.plan(e):
            try:
                day = datetime.strptime(p.get("day", ""), "%Y-%m-%d").date()
            except ValueError:
                day = None
            e.plan_rows.append({"dest": p["dest"], "day": day, "time": p.get("time", ""),
                                "label": advance_rules.DEST[p["dest"]], "has_rules": p["dest"] in have})
    return render(request, "competitions/manage/program.html", {
        "competition": competition, "groups": groups, "events": events, "group_form": group_form,
        "event_form": event_form, "errors": errors,
    })


@login_required
@require_POST
def delete_round(request, pk, event_id, dest):
    """Убирает запланированный круг вида из программы."""
    _federation(request)
    event = get_object_or_404(CompetitionEvent, pk=event_id, competition_id=pk)
    event.round_plan = [p for p in (event.round_plan or []) if p.get("dest") != dest]
    event.save(update_fields=["round_plan"])
    messages.success(request, "Круг убран из программы.")
    return redirect("competitions:manage_program", pk=pk)


@login_required
@require_POST
def delete_event(request, pk, event_id):
    _federation(request)
    event = get_object_or_404(CompetitionEvent, pk=event_id, competition_id=pk)
    try:
        event.delete()
        messages.success(request, "Вид удалён из программы.")
    except (ProtectedError, RestrictedError):
        messages.error(request, "На этот вид уже есть заявки, удалить его нельзя.")
    return redirect("competitions:manage_program", pk=pk)


@login_required
@require_POST
def delete_group(request, pk, group_id):
    _federation(request)
    group = get_object_or_404(AgeGroup, pk=group_id, competition_id=pk)
    try:
        group.delete()
        messages.success(request, "Группа удалена.")
    except (ProtectedError, RestrictedError):
        messages.error(request, "В этой группе есть виды программы. Сначала удалите их.")
    return redirect("competitions:manage_program", pk=pk)


@login_required
def program_template(request, pk):
    _federation(request)
    response = HttpResponse(import_apply.program_template(), content_type=XLSX)
    response["Content-Disposition"] = 'attachment; filename="programma_shablon.xlsx"'
    return response


class VenueForm(forms.ModelForm):
    class Meta:
        model = Venue
        fields = ["name", "city", "kind", "lanes", "straight_lanes", "oval_lanes"]

    def clean(self):
        data = super().clean()
        for name in ("lanes", "straight_lanes", "oval_lanes"):
            value = data.get(name)
            if value is not None and not 1 <= value <= 12:
                self.add_error(name, "От 1 до 12 дорожек")
        return data


@login_required
def venues(request, pk=None):
    """База спортивных объектов: добавить и поправить число дорожек. Объект выбирают в настройках соревнования."""
    _federation(request)
    instance = get_object_or_404(Venue, pk=pk) if pk else None
    form = VenueForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Спортивный объект сохранён.")
        return redirect("competitions:manage_venues")
    return render(request, "competitions/manage/venues.html",
                  {"venues": Venue.objects.all(), "form": form, "editing": instance})


@login_required
def callroom_edit(request, pk):
    """Секретарь: предварительное расписание call room, правка минут у видов, публикация."""
    from .services import callroom

    competition = get_object_or_404(Competition, pk=pk)
    _organizer(request, competition)
    events = list(competition.events.select_related("discipline", "age_group").prefetch_related("heats"))
    if request.method == "POST":
        for event in events:
            value = request.POST.get(f"open-{event.pk}", "").strip()
            minutes = int(value) if value.isdecimal() and 0 < int(value) < 240 else None
            if value == "" or minutes is not None:
                event.callroom_open_min = minutes if value != "" else None
                event.save(update_fields=["callroom_open_min"])
        action = request.POST.get("action")
        if action == "publish":
            competition.callroom_published_at = timezone.now()
            competition.save(update_fields=["callroom_published_at"])
            messages.success(request, "Расписание call room опубликовано: оно появилось на странице мероприятия.")
        elif action == "unpublish":
            competition.callroom_published_at = None
            competition.save(update_fields=["callroom_published_at"])
            messages.info(request, "Расписание call room снято с публикации.")
        elif action == "publish_changes" and competition.callroom_published_at:
            competition.callroom_published_at = timezone.now()
            competition.save(update_fields=["callroom_published_at"])
            messages.success(request, "Изменения опубликованы.")
        else:
            messages.success(request, "Минуты сохранены.")
        return redirect("competitions:callroom_edit", pk=competition.pk)
    days = callroom.by_day(competition, events)
    return render(request, "competitions/callroom_edit.html", {
        "competition": competition, "days": days,
        "no_time": [e for e in events if not callroom.rows(competition, [e])]})
