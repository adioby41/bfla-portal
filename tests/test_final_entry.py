"""Окончательная заявка секретаря: замены только из предварительной заявки, участие, вид, блокировка команды."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Organization, Profile
from apps.athletes.models import Athlete
from apps.entries.models import Entry, EntryRow
from tests.test_start_lists import comp  # noqa: F401


def _entry(comp):
    # окончательную заявку формируют после окончания приёма предварительных
    comp.entries_deadline = timezone.now() - timedelta(hours=1)
    comp.save()
    entry = Entry.objects.get(competition=comp, organization=Organization.objects.get(name="Брестская область"))
    entry.submitted_at = timezone.now()  # предварительная заявка отправлена
    entry.save(update_fields=["submitted_at"])
    return entry


def _save(client, entry, row, **fields):
    data = {"action": "save", "row": row.pk, "athlete": row.athlete_id, "event": row.event_id,
            "participation": row.participation}
    data.update({k: v for k, v in fields.items()})
    return client.post(reverse("entries:final", args=[entry.pk]), data, follow=True).content.decode()


def test_open_and_replace_from_preliminary_pool(admin_client, comp):
    entry = _entry(comp)
    assert admin_client.get(reverse("entries:final", args=[entry.pk])).status_code == 200
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})
    entry.refresh_from_db()
    assert entry.final_opened_at and len(entry.final_pool) >= 3

    run60 = comp.events.get(discipline__code="run-60")
    lj = comp.events.get(discipline__code="long-jump")
    rows = list(entry.rows.filter(event=lj))
    other = entry.rows.filter(event=run60).exclude(athlete__in=[r.athlete for r in rows]).first().athlete
    row = rows[0]

    # замена на спортсмена из предварительной заявки
    _save(admin_client, entry, row, athlete=other.pk)
    row.refresh_from_db()
    assert row.athlete_id == other.pk and row.final_note.startswith("Было:") and row.bib is None

    # участие и вид
    _save(admin_client, entry, row, participation="l")
    row.refresh_from_db()
    assert row.participation == "l"
    page = _save(admin_client, entry, row, event=run60.pk)
    row.refresh_from_db()
    assert row.event_id == lj.id and "уже заявлен" in page  # этот спортсмен уже бежит 60 м

    # спортсмен вне предварительной заявки не допускается
    stranger = Athlete.objects.create(last_name="Чужой", first_name="Иван", sex="M", birth_date="2000-01-01",
                                      region=other.region)
    page = _save(admin_client, entry, row, athlete=stranger.pk)
    row.refresh_from_db()
    assert row.athlete_id == other.pk and "предварительной заявки" in page


def test_decline_and_finalize_and_lock(client, admin_client, comp, monkeypatch):
    entry = _entry(comp)
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})
    row = entry.rows.first()
    page = _save(admin_client, entry, row, decline="on")
    row.refresh_from_db()
    assert row.status == EntryRow.Status.REMOVED and "Снят секретарём" in row.final_note and "Действия (" in page and "Снят:" in page

    # пока в заявке есть ошибки проверки (у спортсменов нет документов), сформировать нельзя
    page = admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "finalize"}, follow=True).content.decode()
    entry.refresh_from_db()
    assert entry.final_at is None and "остались ошибки" in page
    monkeypatch.setattr("apps.entries.services.checks.entry_issues", lambda e, now=None: {})
    page = admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "finalize"}, follow=True).content.decode()
    entry.refresh_from_db()
    assert entry.final_at and "Окончательная заявка сформирована" in page
    # сформированную заявку правки не меняют
    other = entry.rows.exclude(status=EntryRow.Status.REMOVED).first()
    _save(admin_client, entry, other, participation="vk")
    other.refresh_from_db()
    assert other.participation != "vk"
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "reopen"})
    entry.refresh_from_db()
    assert entry.final_at is None

    # команда после открытия окончательной заявки её не меняет
    rep = get_user_model().objects.create_user("rep-f", password="x-test-123")
    Profile.objects.create(user=rep, organization=entry.organization)
    client.force_login(rep)
    page = client.get(reverse("entries:builder", args=[entry.pk])).content.decode()
    assert "Спортсмены организации" not in page
    assert client.get(reverse("entries:final", args=[entry.pk])).status_code == 403


def test_team_limit_blocks_team_participation(admin_client, comp):
    entry = _entry(comp)
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})
    run60 = comp.events.get(discipline__code="run-60")
    comp.team_limit = 1
    comp.save()
    rows = list(entry.rows.filter(event=run60, participation="k")[:2])
    assert len(rows) == 2
    # у первого «к», второго переводим в «л» и обратно в «к»: места нет
    _save(admin_client, entry, rows[1], participation="l")
    page = _save(admin_client, entry, rows[1], participation="k")
    rows[1].refresh_from_db()
    assert rows[1].participation == "l" and "полный состав" in page


def test_add_pool_athlete_to_extra_event(admin_client, comp):
    entry = _entry(comp)
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})
    entry.refresh_from_db()
    lj = comp.events.get(discipline__code="long-jump")
    run60 = comp.events.get(discipline__code="run-60")
    athlete = entry.rows.filter(event=run60).exclude(athlete__in=entry.rows.filter(event=lj).values("athlete")).first().athlete
    before = entry.active_rows().count()

    url = reverse("entries:final", args=[entry.pk])
    page = admin_client.post(url, {"action": "add", "athlete": athlete.pk, "event": lj.pk, "participation": "l"},
                             follow=True).content.decode()
    assert entry.active_rows().count() == before + 1 and "добавлен на дополнительный вид" in page
    row = entry.active_rows().get(athlete=athlete, event=lj)
    assert row.participation == "l" and row.final_note.startswith("Добавлен секретарём")

    # второй раз тот же вид: дубль
    page = admin_client.post(url, {"action": "add", "athlete": athlete.pk, "event": lj.pk, "participation": "l"},
                             follow=True).content.decode()
    assert entry.active_rows().count() == before + 1 and "уже заявлен" in page

    # вне предварительной заявки: нельзя
    stranger = Athlete.objects.create(last_name="Чужой", first_name="Иван", sex="M", birth_date="2000-01-01",
                                      region=athlete.region)
    page = admin_client.post(url, {"action": "add", "athlete": stranger.pk, "event": lj.pk, "participation": "l"},
                             follow=True).content.decode()
    assert not entry.active_rows().filter(athlete=stranger).exists() and "предварительной заявки" in page


def test_secretary_cannot_edit_preliminary_entry_but_admin_and_rep_can(client, comp):
    entry = _entry(comp)
    row = entry.rows.first()
    User = get_user_model()
    sec = User.objects.create_user("sec-p", password="x-test-123")
    Profile.objects.create(user=sec, role=Profile.Role.ORGANIZER)
    fed = User.objects.create_user("fed-p", password="x-test-123")
    Profile.objects.create(user=fed, role=Profile.Role.ADMIN)
    athlete, event = row.athlete, row.event

    client.force_login(sec)
    page = client.get(reverse("entries:builder", args=[entry.pk])).content.decode()
    assert page and "Спортсмены организации" not in page  # смотреть можно, править нельзя
    assert client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": athlete.pk, "event": event.pk}).status_code == 403
    assert client.post(reverse("entries:delete_row", args=[entry.pk, row.pk])).status_code in (200, 302)
    row.refresh_from_db()
    assert row.status != EntryRow.Status.REMOVED  # снять строку секретарь не смог
    assert client.post(reverse("entries:replace_row", args=[entry.pk, row.pk]), {"athlete": athlete.pk}).status_code == 403
    assert "Править" not in client.get(reverse("entries:organizer", args=[comp.pk])).content.decode()

    client.force_login(fed)  # администратор федерации правит всегда
    assert "Спортсмены организации" in client.get(reverse("entries:builder", args=[entry.pk])).content.decode()


def test_secretary_edits_seed_result_and_sees_team_counts(admin_client, comp):
    entry = _entry(comp)
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})
    run60 = comp.events.get(discipline__code="run-60")
    row = entry.rows.filter(event=run60, participation="k").first()
    page = admin_client.get(reverse("entries:final", args=[entry.pk])).content.decode()
    assert "Командный зачёт: заполнение по видам" in page and "60 м М:" in page and "Взрослые" not in page.split("<table")[0]

    data = {"action": "save", "row": row.pk, "athlete": row.athlete_id, "event": row.event_id,
            "participation": row.participation, "seed_result": "6.55"}
    page = admin_client.post(reverse("entries:final", args=[entry.pk]), data, follow=True).content.decode()
    row.refresh_from_db()
    assert row.seed_result == "6.55" and row.seed_value is not None and not row.seed_from_sb
    assert "заявочный" in page and "6.55" in page  # правка записана в журнал действий


def test_short_label_hides_age_for_adults(comp):
    ev = comp.events.get(discipline__code="run-60")
    assert ev.short_label == "60 м М" and ev.full_label == "60 м М Взрослые"
    ev.age_group.category = "U18"
    assert ev.short_label == "60 м М U18"


def test_admin_changes_after_final_opened_appear_in_final(admin_client, comp):
    entry = _entry(comp)
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})
    entry.refresh_from_db()
    pool_before = set(entry.final_pool)
    lj = comp.events.get(discipline__code="long-jump")
    run60 = comp.events.get(discipline__code="run-60")
    # администратор дозаявляет в предварительную заявку спортсмена организации, которого там не было
    newcomer = Athlete.objects.create(last_name="Новичок", first_name="Пётр", sex="M", birth_date="2001-02-03",
                                      region=entry.organization.region)
    assert newcomer.pk not in pool_before
    response = admin_client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": newcomer.pk, "event": run60.pk})
    assert response.status_code == 200
    assert entry.active_rows().filter(athlete=newcomer, event=run60).exists()

    page = admin_client.get(reverse("entries:final", args=[entry.pk])).content.decode()
    assert "Новичок Пётр" in page  # строка и спортсмен в списках окончательной заявки
    # и его можно поставить на дополнительный вид
    page = admin_client.post(reverse("entries:final", args=[entry.pk]),
                             {"action": "add", "athlete": newcomer.pk, "event": lj.pk, "participation": "l"},
                             follow=True).content.decode()
    assert entry.active_rows().filter(athlete=newcomer, event=lj).exists()


def test_removed_athlete_leaves_final_pool(admin_client, comp):
    entry = _entry(comp)
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})
    lj = comp.events.get(discipline__code="long-jump")
    run60 = comp.events.get(discipline__code="run-60")
    # у спортсмена одна строка (60 м): после снятия его нет в предварительной и добавить его нельзя
    row = entry.rows.filter(event=run60).exclude(athlete__in=entry.rows.filter(event=lj).values("athlete")).first()
    athlete = row.athlete
    assert entry.active_rows().filter(athlete=athlete).count() == 1
    page = _save(admin_client, entry, row, decline="on")
    assert not entry.active_rows().filter(athlete=athlete).exists()
    page = admin_client.post(reverse("entries:final", args=[entry.pk]),
                             {"action": "add", "athlete": athlete.pk, "event": lj.pk, "participation": "l"},
                             follow=True).content.decode()
    assert not entry.active_rows().filter(athlete=athlete).exists() and "предварительной заявки" in page
    # администратор возвращает его через предварительную заявку: и в окончательной он снова доступен
    admin_client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": athlete.pk, "event": lj.pk})
    assert entry.active_rows().filter(athlete=athlete, event=lj).exists()
    admin_client.post(reverse("entries:final", args=[entry.pk]),
                      {"action": "add", "athlete": athlete.pk, "event": run60.pk, "participation": "l"})
    assert entry.active_rows().filter(athlete=athlete, event=run60).exists()


def test_removed_and_replaced_rows_are_hidden_in_preliminary_entry(admin_client, comp):
    entry = _entry(comp)
    rows = list(entry.rows.all()[:2])
    admin_client.post(reverse("entries:delete_row", args=[entry.pk, rows[0].pk]))  # отправленная: уходит в «снята»
    rows[0].refresh_from_db()
    assert rows[0].status == EntryRow.Status.REMOVED
    admin_client.post(reverse("entries:replace_row", args=[entry.pk, rows[1].pk]), {"athlete": rows[0].athlete_id})
    rows[1].refresh_from_db()
    assert rows[1].status == EntryRow.Status.REPLACED
    page = admin_client.get(reverse("entries:builder", args=[entry.pk])).content.decode()
    assert "Снята" not in page and "Заменена" not in page
    assert f'id="row-{rows[0].pk}"' not in page and f'id="row-{rows[1].pk}"' not in page


def test_athlete_of_another_team_is_not_in_final_pool(admin_client, comp):
    entry = _entry(comp)
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})
    foreign = Athlete.objects.create(last_name="Чужая", first_name="Анна", sex="F", birth_date="2005-03-22",
                                     region=Organization.objects.get(name="Гродненская область").region)
    entry.refresh_from_db()
    entry.final_pool = sorted(set(entry.final_pool) | {foreign.pk})  # попала в снимок (как в старых данных)
    entry.save()
    page = admin_client.get(reverse("entries:final", args=[entry.pk])).content.decode()
    assert "Чужая Анна" not in page
    run60 = comp.events.get(discipline__code="run-60")
    admin_client.post(reverse("entries:final", args=[entry.pk]),
                      {"action": "add", "athlete": foreign.pk, "event": run60.pk, "participation": "l"})
    assert not entry.active_rows().filter(athlete=foreign).exists()


def test_secretary_workflow_statuses_buttons_and_gates(client, admin_client, comp, monkeypatch):
    # у тестовых спортсменов нет документов и заявочных: заявку с ошибками проверки секретарь принять не может
    monkeypatch.setattr("apps.entries.services.checks.entry_issues", lambda e, now=None: {})
    entry = _entry(comp)
    entry.status = Entry.Status.SUBMITTED
    entry.save()
    org_url = reverse("entries:organizer", args=[comp.pk])
    sec = get_user_model().objects.create_user("sec-w", password="x-test-123")
    Profile.objects.create(user=sec, role=Profile.Role.ORGANIZER)
    client.force_login(sec)

    def card_of(page):
        return page.split(f'id="entry-{entry.pk}"')[1].split("<details")[0]

    # 1. пока заявка не принята: решение и комментарий, окончательной заявки нет
    page = client.get(org_url).content.decode()
    card = card_of(page)
    assert "Принять</button>" in card and "Комментарий команде" in card and "Окончательная заявка</button>" not in card
    assert 'class="btn small disabled"' in page and "Скачать окончательную заявку в Excel" in page  # кнопки неактивны

    # 2. принята: решения и комментарий пропали, появилась «Окончательная заявка»
    client.post(reverse("entries:organizer_entry", args=[entry.pk]), {"status": "accepted"})
    page = client.get(org_url).content.decode()
    card = card_of(page)
    assert "Принять</button>" not in card and "Комментарий команде" not in card
    assert "Окончательная заявка</button>" in card and 'class="badge ok">Принята' in card

    # 3. нажали: статус «Идёт окончательное формирование» жёлтым
    client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})
    page = client.get(org_url).content.decode()
    assert 'class="badge warn">Идёт окончательное формирование' in card_of(page)

    # 4. сформировали: синий статус, у заявки нет кнопок, Excel и протоколы пока ждут остальных
    client.post(reverse("entries:final", args=[entry.pk]), {"action": "finalize"})
    page = client.get(org_url).content.decode()
    card = card_of(page)
    assert 'class="badge running">Окончательная заявка сформирована' in card and "<button" not in card
    # пока у остальных команд окончательная не сформирована, Excel и протоколы неактивны
    assert 'href="%s"' % reverse("entries:organizer_export", args=[comp.pk]) not in page
    Entry.objects.exclude(pk=entry.pk).exclude(status=Entry.Status.DRAFT).update(final_at=timezone.now())
    page = client.get(org_url).content.decode()
    # все заявки сформированы: Excel и стартовые протоколы активны
    assert 'href="%s"' % reverse("entries:organizer_export", args=[comp.pk]) in page
    assert 'href="%s"' % reverse("protocols:start", args=[comp.pk]) in page
    assert client.get(reverse("entries:organizer_export", args=[comp.pk])).status_code == 200

    # пока у одной из команд окончательная не сформирована, всё снова неактивно
    other = Entry.objects.create(competition=comp, organization=Organization.objects.get(name="Минская область"),
                                 status=Entry.Status.SUBMITTED, submitted_at=timezone.now())
    page = client.get(org_url).content.decode()
    assert 'href="%s"' % reverse("entries:organizer_export", args=[comp.pk]) not in page
    assert client.get(reverse("entries:organizer_export", args=[comp.pk])).status_code == 302


def test_manage_list_shows_requests_button_then_start(client, comp):
    sec = get_user_model().objects.create_user("sec-m", password="x-test-123")
    Profile.objects.create(user=sec, role=Profile.Role.ORGANIZER)
    client.force_login(sec)
    url = reverse("competitions:manage")
    page = client.get(url).content.decode()
    assert 'class="btn primary small" href="%s">Заявки</a>' % reverse("entries:organizer", args=[comp.pk]) in page
    assert "Старт</a>" not in page
    Entry.objects.exclude(status=Entry.Status.DRAFT).update(final_at=timezone.now())
    page = client.get(url).content.decode()
    assert 'class="btn dark small" href="%s">Старт</a>' % reverse("protocols:start", args=[comp.pk]) in page
    assert 'href="%s">Заявки</a>' % reverse("entries:organizer", args=[comp.pk]) not in page


def test_admin_rolls_entry_back_step_by_step(client, admin_client, comp, monkeypatch):
    entry = _entry(comp)
    entry.status = Entry.Status.ACCEPTED
    entry.save()
    monkeypatch.setattr("apps.entries.services.checks.entry_issues", lambda e, now=None: {})
    url = reverse("entries:final", args=[entry.pk])
    admin_client.post(url, {"action": "open"})
    admin_client.post(url, {"action": "finalize"})
    entry.refresh_from_db()
    assert entry.final_at

    # секретарь откатить не может, кнопки у него нет
    sec = get_user_model().objects.create_user("sec-r", password="x-test-123")
    Profile.objects.create(user=sec, role=Profile.Role.ORGANIZER)
    client.force_login(sec)
    assert client.post(url, {"action": "rollback"}).status_code == 403
    assert client.post(url, {"action": "reopen"}).status_code == 403
    assert "Откатить на шаг назад" not in client.get(reverse("entries:organizer", args=[comp.pk])).content.decode()

    page = admin_client.get(reverse("entries:organizer", args=[comp.pk])).content.decode()
    assert "Откатить на шаг назад" in page
    steps = []
    for _ in range(3):
        admin_client.post(url, {"action": "rollback"})
        entry.refresh_from_db()
        steps.append((bool(entry.final_at), bool(entry.final_opened_at), entry.status))
    # сформирована → идёт формирование → принята → отправлена (на проверке у секретаря)
    assert steps == [(False, True, "accepted"), (False, False, "accepted"), (False, False, "submitted")]
    assert [a["text"] for a in entry.final_log][-3:] == [
        "Откат на шаг назад: Идёт окончательное формирование", "Откат на шаг назад: Принята",
        "Откат на шаг назад: Отправлена"]
    admin_client.post(url, {"action": "rollback"})  # дальше откатывать нечего
    assert Entry.objects.get(pk=entry.pk).status == "submitted"


def test_bibs_are_given_in_order_from_competition_range_on_finalize(admin_client, comp, monkeypatch):
    monkeypatch.setattr("apps.entries.services.checks.entry_issues", lambda e, now=None: {})
    comp.bib_from, comp.bib_to = 200, 230
    comp.save()
    brest = _entry(comp)
    vit = Entry.objects.exclude(pk=brest.pk).filter(competition=comp).exclude(status=Entry.Status.DRAFT).first()
    vit.submitted_at = timezone.now()
    vit.save()
    for entry in (brest, vit):
        entry.rows.update(bib=None)
        admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})

    admin_client.post(reverse("entries:final", args=[brest.pk]), {"action": "finalize"})
    first = {r.athlete.last_name: r.bib for r in brest.active_rows().select_related("athlete")}
    brest_athletes = sorted({r.athlete for r in brest.active_rows()}, key=lambda a: (a.last_name, a.first_name))
    assert sorted(set(first.values())) == list(range(200, 200 + len(brest_athletes)))  # подряд с начала диапазона
    assert [first[a.last_name] for a in brest_athletes] == sorted(first.values())      # по алфавиту
    # у спортсмена с несколькими стартами один номер
    per_athlete = {}
    for r in brest.active_rows():
        per_athlete.setdefault(r.athlete_id, set()).add(r.bib)
    assert all(len(v) == 1 for v in per_athlete.values())

    # следующая команда продолжает нумерацию
    admin_client.post(reverse("entries:final", args=[vit.pk]), {"action": "finalize"})
    vit_bibs = {r.bib for r in vit.active_rows()}
    assert min(vit_bibs) == 200 + len(brest_athletes) and not vit_bibs & set(first.values())

    # диапазон кончился: заявка не формируется
    admin_client.post(reverse("entries:final", args=[vit.pk]), {"action": "rollback"})
    comp.bib_to = 200 + len(brest_athletes) + 1
    comp.save()
    vit.rows.update(bib=None)
    page = admin_client.post(reverse("entries:final", args=[vit.pk]), {"action": "finalize"}, follow=True).content.decode()
    vit.refresh_from_db()
    assert vit.final_at is None and "Закончились нагрудные номера" in page


def test_bib_range_is_set_in_competition_settings(comp):
    from apps.competitions.manage_views import CompetitionForm

    form = CompetitionForm(instance=comp)
    assert {"bib_from", "bib_to", "license_blocks", "antidoping_blocks"} <= set(form.fields)
    bad = CompetitionForm({"name": "X", "city": "Y", "start_date": "2027-01-01", "end_date": "2027-01-01",
                           "entries_deadline": "2026-12-01 00:00", "season": "outdoor", "level": comp.level,
                           "bib_from": 500, "bib_to": 100, "team_limit": 3, "max_team_disciplines": 2,
                           "max_team_relays": 1, "affiliation_mode": "region"}, instance=comp)
    assert not bad.is_valid() and "bib_to" in bad.errors


def test_license_block_can_be_turned_off(comp):
    from datetime import date

    from apps.entries.services import validation as v
    from apps.entries.services.checks import rules_for

    athlete = v.AthleteInfo(id=1, sex="M", birth_date=date(2000, 1, 1), documents=[])  # ни лицензии, ни НАДА
    levels = {i.code: i.level for i in v.check_documents(athlete, rules_for(comp), 1)}
    assert levels["license"] == v.ERROR and levels["antidoping"] == v.ERROR  # по умолчанию блокируют

    comp.license_blocks = False
    levels = {i.code: i.level for i in v.check_documents(athlete, rules_for(comp), 1)}
    assert levels["license"] == v.WARNING and levels["antidoping"] == v.ERROR  # лицензия только предупреждение


def test_final_cannot_be_opened_while_preliminary_entries_are_accepted(admin_client, comp):
    entry = _entry(comp)
    entry.status = Entry.Status.ACCEPTED
    entry.save()
    comp.entries_deadline = timezone.now() + timedelta(days=3)  # приём ещё идёт
    comp.save()
    page = admin_client.get(reverse("entries:organizer", args=[comp.pk])).content.decode()
    card = page.split(f'id="entry-{entry.pk}"')[1].split("<details")[0]
    assert 'class="btn small disabled"' in card and "Окончательная заявка</button>" not in card
    page = admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"}, follow=True).content.decode()
    entry.refresh_from_db()
    assert entry.final_opened_at is None and "после окончания приёма" in page

    comp.entries_deadline = timezone.now() - timedelta(minutes=1)  # приём закончился
    comp.save()
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})
    entry.refresh_from_db()
    assert entry.final_opened_at is not None


def test_team_downloads_final_entry_pdf_sorted_by_name_and_by_bib(client, admin_client, comp, monkeypatch):
    monkeypatch.setattr("apps.entries.services.checks.entry_issues", lambda e, now=None: {})
    entry = _entry(comp)
    entry.rows.update(bib=None)
    rep = get_user_model().objects.create_user("rep-pdf", password="x-test-123")
    Profile.objects.create(user=rep, organization=entry.organization)
    other_rep = get_user_model().objects.create_user("rep-other", password="x-test-123")
    Profile.objects.create(user=other_rep, organization=Organization.objects.get(name="Гомельская область"))
    name_url = reverse("entries:final_pdf", args=[entry.pk, "name"])
    bib_url = reverse("entries:final_pdf", args=[entry.pk, "bib"])

    client.force_login(rep)
    assert client.get(name_url).status_code == 403  # пока окончательная не сформирована
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "finalize"})
    entry.refresh_from_db()
    assert entry.final_at

    def check(url):
        response = client.get(url)
        assert response.status_code == 200
        if response["Content-Type"] == "application/pdf":
            assert response.content[:4] == b"%PDF"
            return None
        return response.content.decode()

    by_name, by_bib = check(name_url), check(bib_url)
    if by_name is not None:  # без WeasyPrint проверяем страницу для печати
        assert "Окончательная заявка" in by_name and entry.organization.name in by_name
        assert "по фамилии" not in by_name and "по стартовому номеру" not in by_bib   # подписи сортировки убраны
        assert all(w in by_name for w in ("Спортсменов", "Видов", "Мужчин", "Женщин")) and "Стартов" not in by_name
        assert "Человеко-видов" not in by_name and by_name.index("Видов") < by_name.index("Мужчин") < by_name.index("Женщин")
        surnames = [r.athlete.last_name for r in entry.rows.exclude(status__in=EntryRow.NOT_ENTERED)]
        first_by_name = min(surnames)
        assert by_name.index(first_by_name) < by_name.index(max(surnames))
        bibs = sorted(entry.rows.exclude(status__in=EntryRow.NOT_ENTERED).values_list("bib", "athlete__last_name"))
        assert by_bib.index(bibs[0][1]) < by_bib.index(bibs[-1][1])
        for part in ("Дата рожд.", "Принадлежность", "Заявочный", "Вид"):
            assert part in by_name

    client.force_login(other_rep)
    assert client.get(name_url).status_code == 403  # чужая команда
    # ссылки у команды на странице заявки и в «Моих заявках»
    client.force_login(rep)
    assert name_url in client.get(reverse("entries:builder", args=[entry.pk])).content.decode()
    assert bib_url in client.get(reverse("entries:my")).content.decode()


def test_final_page_has_two_sorts_by_event_and_by_name(admin_client, comp):
    entry = _entry(comp)
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})
    url = reverse("entries:final", args=[entry.pk])

    def order(page):
        import re

        return [int(x) for x in re.findall(r'id="row-(\d+)"', page)]

    by_event = order(admin_client.get(url).content.decode())
    page = admin_client.get(url, {"sort": "name"}).content.decode()
    by_name = order(page)
    assert sorted(by_event) == sorted(by_name) and len(by_name) >= 4
    surnames = [entry.rows.get(pk=pk).athlete.last_name for pk in by_name]
    assert surnames == sorted(surnames)                         # по фамилии
    events = [entry.rows.get(pk=pk).event_id for pk in by_event]
    runs = [e for i, e in enumerate(events) if i == 0 or e != events[i - 1]]
    assert len(runs) == len(set(events))  # по виду: строки одного вида идут подряд
    assert "По фамилии" in page and "По виду" in page
    # после правки в режиме «по фамилии» остаёмся в нём
    row = entry.rows.get(pk=by_name[0])
    response = admin_client.post(url + "?sort=name", {"action": "save", "row": row.pk, "athlete": row.athlete_id,
                                                      "event": row.event_id, "participation": row.participation,
                                                      "seed_result": "7.77"})
    assert response.url.endswith("?sort=name")


def test_final_page_keeps_scroll_position_script(admin_client, comp):
    """Правка ячейки перезагружает страницу: скрипт запоминает прокрутку и возвращает на то же место."""
    entry = _entry(comp)
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})
    page = admin_client.get(reverse("entries:final", args=[entry.pk])).content.decode()
    assert f"final-scroll-{entry.pk}" in page and "sessionStorage" in page and "scrollTo" in page
