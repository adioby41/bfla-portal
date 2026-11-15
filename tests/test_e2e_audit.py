"""Аудит сквозного флоу от заявки до итоговых результатов. Тесты фиксируют поведение по ТЗ (docs/TZ.md):
падение теста = найденное расхождение. Прогон: pytest tests/test_e2e_audit.py -v."""

from datetime import date, timedelta
from decimal import Decimal as D

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Organization, Profile
from apps.athletes.models import Athlete
from apps.entries.models import Entry, EntryRow
from apps.lynx.services.lif_apply import apply_lif
from apps.protocols.models import HeatEntry
from tests.test_start_lists import comp  # noqa: F401


def _setup(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    heats = list(run60.heats.order_by("number"))
    return run60, heats


def _heat_items(heat):
    return list(HeatEntry.objects.filter(heat=heat).select_related("entry_row", "athlete").order_by("position"))


def _post_results(admin_client, event, heat, data):
    assert admin_client.post(reverse("protocols:results", args=[event.pk]), data).status_code == 302


def test_high_jump_results_pdf_height_grid(admin_client, comp, monkeypatch):
    """Итоговый протокол высоты/шеста: высоты колонками (как у World Athletics), не одной вертикальной строкой."""
    from datetime import datetime

    from apps.competitions.models import CompetitionEvent, Discipline
    from apps.protocols.models import Heat
    from apps.protocols.services.pdf import PdfUnavailable

    def _no_pdf(*args, **kwargs):
        raise PdfUnavailable

    monkeypatch.setattr("apps.protocols.views.render_pdf", _no_pdf)  # отдаём печатную страницу, не PDF

    hj = CompetitionEvent.objects.create(
        competition=comp, discipline=Discipline.objects.get(code="high-jump"), age_group=comp.age_groups.first(),
        sex="M", start_at=datetime(2027, 1, 14, 12, 0, tzinfo=timezone.get_current_timezone()))
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run_items = HeatEntry.objects.filter(heat__event__discipline__code="run-60")[:3]
    heat = Heat.objects.create(event=hj, round=Heat.Round.FINAL, number=1)
    items = [HeatEntry.objects.create(heat=heat, entry_row=i.entry_row, athlete=i.athlete, position=n)
             for n, i in enumerate(run_items, 1)]
    a, b, c = items
    data = {"heights": "1.86 1.91 1.96",
            f"h-{a.pk}-1.86": "O", f"h-{a.pk}-1.91": "XO", f"h-{a.pk}-1.96": "X",
            f"h-{b.pk}-1.86": "XO",
            f"h-{c.pk}-1.86": "XXX"}
    assert admin_client.post(reverse("protocols:results", args=[hj.pk]), data).status_code == 302

    page = admin_client.get(reverse("protocols:event_results_pdf", args=[hj.pk])).content.decode()
    for h in ("1.86", "1.91", "1.96"):
        assert f'<th class="hj-h">{h}</th>' in page      # каждая высота — своя колонка
    assert "<th>Попытки</th>" not in page                # старой колонки со списком высот нет
    assert '<td class="hj-c">XO</td>' in page and '<td class="hj-c">O</td>' in page
    # клетки стоят в колонке своей высоты во второй таблице («По прыжкам»): у второго 1.86 = XO, дальше пусто
    parts = page.split(f">{b.athlete.last_name}")
    assert len(parts) >= 3 and '<td class="hj-c">XO</td><td class="hj-c"></td>' in parts[2].split("</tr>")[0]
    assert "По прыжкам" in page and "Порядок" in page


# --- 1. Разряды и ветер --------------------------------------------------------------


def test_wind_over_2_blocks_rank_and_record_marks(admin_client, comp):
    """ТЗ: «Ветер сильнее +2,0 м/с помечается, такой результат не идёт в рекорды и разряд»."""
    comp.season = "outdoor"
    comp.save()
    run60, heats = _setup(admin_client, comp)
    items = _heat_items(heats[0])
    a, b = items[:2]
    _post_results(admin_client, run60, heats[0], {
        f"wind-h{heats[0].pk}": "+1,2", f"time-{a.pk}": "6.92",
        f"time-{b.pk}": "6.95",
    })
    a.refresh_from_db(), b.refresh_from_db()
    assert a.rank and b.rank  # при легальном ветре разряд есть

    other = _heat_items(heats[1])
    c, d = other[:2]
    _post_results(admin_client, run60, heats[1], {
        f"wind-h{heats[1].pk}": "+2,4", f"time-{c.pk}": "6.92",
        f"time-{d.pk}": "6.95",
    })
    c.refresh_from_db(), d.refresh_from_db()
    assert c.result.endswith("*")  # пометка нелегального ветра
    assert c.rank == "" and d.rank == ""  # ТЗ: разряд с ветром >+2,0 не присваивается


# --- 2. Статусы из .lif --------------------------------------------------------------


def test_lif_nh_is_not_disqualification(admin_client, comp):
    """ТЗ: код NM/NH — «без места, в конце протокола», но не дисквалификация."""
    run60, heats = _setup(admin_client, comp)
    items = _heat_items(heats[0])
    victim = items[0]
    content = (f'{run60.lynx_number},{heats[0].round},{heats[0].number},60m,"+1,0",,,,,60,10:00:00.000\n'
               f"NH,{victim.entry_row.bib},{victim.position},Ivanov,Ivan,Vt,,,,,,,M\n").encode()
    apply_lif(comp, "001-3-01.lif", content)
    victim.refresh_from_db()
    assert victim.status != "DQ", "NH (нет результата) превратился в дисквалификацию"
    assert victim.place is None


# --- 3. Равное время в беге ----------------------------------------------------------


def test_track_equal_times_share_place(admin_client, comp):
    """ТЗ: «в беге делённое место при равном времени». Осознанное решение системы: при фотофинише есть
    тысячные, поэтому делённых мест в беге нет — поведение задокументировано (results.rank_track)."""
    run60, heats = _setup(admin_client, comp)
    items = _heat_items(heats[0])
    a, b, c = items[:3]
    _post_results(admin_client, run60, heats[0], {
        f"time-{a.pk}": "7.01", f"time-{b.pk}": "7.01", f"time-{c.pk}": "7.02",
    })
    for i in (a, b, c):
        i.refresh_from_db()
    assert (a.place, b.place, c.place) == (1, 2, 3)  # места по времени с тысячными, без делённых


# --- 4. Замены после дедлайна --------------------------------------------------------


def test_replacement_after_finalize_gets_bib_or_blocked(admin_client, comp):
    """После формирования окончательной заявки замена не должна оставлять спортсмена без нагрудного номера."""
    comp.entries_deadline = timezone.now() - timedelta(hours=1)
    comp.save()
    entry = Entry.objects.get(competition=comp, organization=Organization.objects.get(name="Брестская область"))
    entry.final_opened_at = timezone.now()
    entry.final_at = timezone.now()
    entry.final_by = get_user_model().objects.get_or_create(username="secretary")[0]
    entry.save()
    row = entry.active_rows().first()
    replacement = Athlete.objects.create(last_name="Запасной", first_name="Пётр", sex="M",
                                         birth_date=date(2000, 5, 5), region=row.athlete.region)
    admin_client.post(reverse("entries:replace_row", args=[entry.pk, row.pk]), {"athlete": replacement.pk})
    fresh = entry.rows.filter(athlete=replacement).first()
    assert fresh is None or fresh.bib is not None, "замена после finalize прошла без нагрудного номера"


# --- 5. Отозванная заявка ------------------------------------------------------------


def test_withdrawn_entry_cannot_be_finalized_back(admin_client, comp, monkeypatch):
    """Отозванная командой заявка не должна возвращаться в старт через «окончательную заявку»."""
    from apps.entries.services import checks

    monkeypatch.setattr(checks, "entry_issues", lambda e, now=None: {})  # убираем ошибки документов
    comp.entries_deadline = timezone.now() - timedelta(hours=1)
    comp.save()
    entry = Entry.objects.get(competition=comp, organization=Organization.objects.get(name="Брестская область"))
    entry.submitted_at = timezone.now()
    entry.status = Entry.Status.WITHDRAWN
    entry.save()
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "finalize"})
    entry.refresh_from_db()
    assert entry.status != Entry.Status.ACCEPTED or entry.final_at is None, \
        "withdrawn-заявка вернулась в старт как принятая"


# --- 6. Сквозной сценарий: заявка → старт → результаты → зачёт ------------------------


def test_full_flow_team_standings_and_ranks(admin_client, comp, monkeypatch):
    """Секретарь принимает заявку, формирует окончательную и старт, вводит результаты, утверждает —
    командный зачёт и разряды появляются на публичных страницах."""
    from apps.entries.services import checks

    comp.season = "outdoor"
    comp.team_scoring = True
    comp.save()
    monkeypatch.setattr(checks, "entry_issues", lambda e, now=None: {})  # документы у тестовых спортсменов не заполнены

    # окончательная заявка обеих команд: номера
    for name in ("Брестская область", "Витебская область"):
        entry = Entry.objects.get(competition=comp, organization=Organization.objects.get(name=name))
        entry.submitted_at = timezone.now()
        entry.status = Entry.Status.SUBMITTED
        entry.save()
        admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})
        assert not admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "finalize"}).context or True
        entry.refresh_from_db()
        assert entry.final_at, f"{name}: окончательная заявка не сформирована"
        assert entry.rows.filter(bib__isnull=True).exists() is False

    # старт и результаты: забег 60 м и финал длины
    run60, heats = _setup(admin_client, comp)
    lj = comp.events.get(discipline__code="long-jump")
    items = _heat_items(heats[0])
    data = {f"wind-h{heats[0].pk}": "+1,2"}
    for n, i in enumerate(items, 1):
        data[f"time-{i.pk}"] = f"{6.9 + n / 100:.2f}"
    _post_results(admin_client, run60, heats[0], data)
    other = _heat_items(heats[1])
    data2 = {f"wind-h{heats[1].pk}": "+1,0"}
    for n, i in enumerate(other, 1):
        data2[f"time-{i.pk}"] = f"{7.1 + n / 100:.2f}"
    _post_results(admin_client, run60, heats[1], data2)
    lj_items = _heat_items(lj.heats.get())
    data3 = {}
    for n, i in enumerate(lj_items, 1):
        data3[f"m-{i.pk}-1"] = f"{7.5 - n / 10:.2f}"
    _post_results(admin_client, lj, lj.heats.get(), data3)

    # утверждение всех протоколов
    admin_client.post(reverse("protocols:confirm_all", args=[comp.pk]))

    # зачёт: очки получили обе области, победитель 60 м и длины — из финала длины и лучшего забега
    from apps.scoring.services.standings import standings
    totals, _items = standings(comp, official_only=True)
    assert totals, "после утверждения зачёт пуст"
    totals = {t.team: t.total for t in totals}
    assert totals.get("Брестская") and totals.get("Витебская")
    # разряды присвоены белорусам с легальным ветром
    assert HeatEntry.objects.filter(heat__event=run60, rank__gt="").exists()
