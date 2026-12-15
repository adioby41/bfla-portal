"""Табло FinishLynx (порт 2011): стартовые и результаты забегов, неофициально до решения секретаря."""

from decimal import Decimal as D
from pathlib import Path

from django.urls import reverse
from django.utils import timezone

from apps.lynx.models import LiveRun
from apps.lynx.services import finish_stream as finish
from apps.lynx.services import ingest
from apps.lynx.services.field_stream import StreamDecoder
from apps.protocols.models import HeatEntry
from tests.test_start_lists import comp  # noqa: F401

FIX = Path(__file__).parent / "fixtures/lynx/finishlynx_results_stream.bin"


def _runs():
    return [(p, finish.parse_run(f)) for p, f in StreamDecoder().feed_full(FIX.read_bytes())]


def test_parse_real_stream_start_list_and_results():
    runs = _runs()
    prefix, first = runs[0]
    assert "Name=Starts" in prefix and first.event_no == 11 and (first.round, first.heat) == (1, 3)
    assert first.event_name == "Бег 60 Женщины" and not first.finished and not first.lynx_official
    assert [r.bib for r in first.rows] == [19, 59, 17, 250, 104, 62, 1, 97] and first.rows[0].name == "Евгения Кисель"
    assert first.wind is None
    running = runs[1][1]
    assert running.finished and running.rows[0].time == "1.22 " .strip() and running.rows[0].seconds == D("1.22")
    last = runs[-1][1]
    assert last.lynx_official and last.event_no == 1 and last.rows[3].time == "56.444"


def test_wind_text():
    run = finish.FinishRun(False, "", "ВЕТЕР +1.6 м/с", 1, 1, 1)
    assert run.wind == D("1.6")
    assert finish.FinishRun(False, "", "ВЕТЕР НЕ ИЗМЕРЯЛСЯ", 1, 1, 1).wind is None


def test_stream_creates_unofficial_runs_only_for_live_competition(db, comp):
    router = ingest.Router()
    data = FIX.read_bytes()
    for i in range(0, len(data), 555):
        router.feed(2011, "10.0.0.2:1", data[i:i + 555])
    assert LiveRun.objects.count() == 0
    comp.lynx_live = comp.lynx_ports = True
    comp.start_date = timezone.localdate()
    comp.end_date = timezone.localdate()
    comp.save()
    router = ingest.Router()
    for i in range(0, len(data), 555):
        router.feed(2011, "10.0.0.2:2", data[i:i + 555])
    run = LiveRun.objects.get(event_no=1, round=1, heat=1)
    assert run.lynx_official and run.finished and run.approved_at is None
    assert [r["bib"] for r in run.rows] == [77, 204, 75, 194] and run.rows[0]["time"] == "52.01"


def test_online_page_shows_run_as_unofficial_and_secretary_approves(db, admin_client, client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    run60.lynx_number = 9
    run60.save()
    comp.lynx_live = True
    comp.published = True
    comp.save()
    items = list(HeatEntry.objects.filter(heat__event=run60, heat__number=1).select_related("entry_row"))
    a, b = items[0], items[1]
    a.entry_row.bib, b.entry_row.bib = 901, 902
    a.entry_row.save()
    b.entry_row.save()
    rows = [{"place": 1, "status": "", "lane": a.position, "bib": 901, "name": "А", "team": "К", "time": "7.231",
             "reaction": "0.152"},
            {"place": None, "status": "DQ", "lane": b.position, "bib": 902, "name": "Б", "team": "К", "time": "",
             "reaction": "0.091"}]
    run = LiveRun.objects.create(competition=comp, event=run60, event_no=9, round=1, heat=1, lynx_official=True,
                                 finished=True, rows=rows)
    event_url = reverse("lynx:online_event", args=[comp.pk, run60.pk])
    page = client.get(event_url).content.decode()
    assert "Неофициально" in page and "фальстарт" in page and "ОФИЦИАЛЬНЫЕ" not in page   # забег закончен, свой статус у забега
    assert "Принять забег" not in page                                  # публике кнопки нет
    hub = client.get(reverse("lynx:online", args=[comp.pk])).content.decode()
    assert event_url in hub and "st live" in hub                       # в расписании круг идёт
    admin_page = admin_client.get(event_url).content.decode()
    assert "Принять забег в протокол" in admin_page
    admin_client.post(reverse("lynx:approve_run", args=[run.pk]))
    a.refresh_from_db()
    b.refresh_from_db()
    run.refresh_from_db()
    assert a.result_value == D("7.24") and a.reaction == D("0.152")     # округление вверх до 0,01
    assert b.status == "DQ" and run.approved_at is not None
    assert client.post(reverse("lynx:approve_run", args=[run.pk])).status_code == 302   # без входа


def test_online_marks_pb_sb_nr(db, admin_client, client, comp):
    from datetime import date

    from apps.athletes.models import PersonalBest, SeasonBest
    from apps.lynx.services import marks

    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    run60.lynx_number = 9
    run60.save()
    comp.lynx_live = True
    comp.published = True
    comp.save()
    first, second = list(HeatEntry.objects.filter(heat__event=run60, heat__number=1).select_related("entry_row", "athlete"))[:2]
    first.entry_row.bib, second.entry_row.bib = 911, 912
    first.entry_row.save()
    second.entry_row.save()
    PersonalBest.objects.create(athlete=first.athlete, discipline=run60.discipline, result="7.50", date=date(2025, 1, 1))
    SeasonBest.objects.create(athlete=second.athlete, discipline=run60.discipline, result="7.40",
                              date=date(comp.start_date.year, 1, 2))
    rows = [{"place": 1, "status": "", "lane": 1, "bib": 911, "name": "А", "team": "К", "time": "7.231", "reaction": ""},
            {"place": 2, "status": "", "lane": 2, "bib": 912, "name": "Б", "team": "К", "time": "7.401", "reaction": ""}]
    LiveRun.objects.create(competition=comp, event=run60, event_no=9, round=1, heat=1, finished=True, rows=rows)
    bench = marks.Benchmarks(run60, [first.athlete_id, second.athlete_id])
    assert bench.flags(first.athlete_id, D("7.24")) == ["PB"] and bench.flags(second.athlete_id, D("7.41")) == []
    page = client.get(reverse("lynx:online_event", args=[comp.pk, run60.pk])).content.decode()
    assert 'mark-tag pb' in page and 'mark-tag sb' not in page          # 7.401 округляется до 7.41: хуже СБ 7.40


def test_secretary_uploads_photofinish_by_file_name(db, admin_client, client, comp, settings, tmp_path):
    from django.core.files.uploadedfile import SimpleUploadedFile

    settings.MEDIA_ROOT = tmp_path
    comp.published = True
    comp.save()
    rows = [{"place": 1, "status": "", "lane": 1, "bib": 1, "name": "Первый", "team": "К", "time": "7.20", "reaction": ""}]
    run = LiveRun.objects.create(competition=comp, event_no=9, round=1, heat=1, finished=True, rows=rows)
    png = _png()
    url = reverse("lynx:upload_photos", args=[comp.pk])
    admin_client.post(url, {"photos": [SimpleUploadedFile("009-1-01.png", png), SimpleUploadedFile("bad.png", png),
                                      SimpleUploadedFile("099-1-01.png", png)]})
    run.refresh_from_db()
    assert run.photo and "Фотофиниш" in admin_client.get(reverse("lynx:online", args=[comp.pk])).content.decode()
    page = admin_client.get(reverse("lynx:online", args=[comp.pk])).content.decode()
    assert "Первый" in page
    # снимок под таблицей результатов, без своего списка мест (места 1–3 на карточке Сборщика в самом снимке)
    assert page.index("</table>") < page.index('class="photofinish"') and 'class="top3"' not in page
    run.finished = False                                   # результатов забега ещё нет: снимок не показываем
    run.save()
    assert 'class="photofinish"' not in admin_client.get(reverse("lynx:online", args=[comp.pk])).content.decode()
    assert client.post(url, {}).status_code in (302, 403)


def test_foul_photo_is_attached_to_attempt(db, admin_client, client, comp, settings, tmp_path):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.lynx.models import LiveAttempt

    settings.MEDIA_ROOT = tmp_path
    comp.published = True
    comp.save()
    LiveAttempt.objects.create(competition=comp, event_no=15, bib=121, name="А", attempt=2, kind="X")
    png = _png()
    url = reverse("lynx:upload_fouls", args=[comp.pk])
    admin_client.post(url, {"fouls": [SimpleUploadedFile("z15-121-2.png", png), SimpleUploadedFile("z15-121-5.png", png)]})
    attempt = LiveAttempt.objects.get(bib=121)
    assert attempt.photo
    assert "Кадр заступа" in admin_client.get(reverse("lynx:online", args=[comp.pk])).content.decode()


def test_russian_finishlynx_statuses():
    from apps.lynx.services import finish_stream as fst
    from apps.lynx.services import field_stream as fs

    def row(place, lane, bib, time=""):
        return [place, str(lane), str(bib), "Имя", "Команда", time] + [""] * 9

    header = ["ПРЕДВАРИТЕЛЬНЫЕ", "", "", "5", "1", "2", "5-1-2", "60 м", ""]
    body = header + row("1", 5, 162, "8.88") + row("НФ", 8, 300) + row("ДК", 7, 135) + row("ФС", 6, 154) + row("НС", 1, 9)
    run = fst.parse_run("R" + fs.STX + fs.ENQ.join(body) + fs.ETX)
    assert [(r.bib, r.status) for r in run.rows] == [(162, ""), (300, "DNF"), (135, "DQ"), (154, "DQ"), (9, "DNS")]


def test_russian_status_codes_from_lynx():
    """Кадр 12.11: НФ, ДК и ФС в колонке места (ДК и ФС раньше не распознавались и пропадали из онлайна)."""
    E = ""
    head = ["ПРЕДВАРИТЕЛЬНЫЕ", "Бег 60 Мужчины", "ВЕТЕР НЕ ИЗМЕРЯЛСЯ", "2", "1", "2", "2-1-2", "14:25", "3"]

    def row(place, lane, bib, name):
        return [place, str(lane), str(bib), name, "г.Минск"] + [""] * 10

    body = head + row("НФ", 8, 300, "Андрей Шамборский") + row("ДК", 7, 135, "Даниил Якимов") + row("ФС", 6, 154, "Кирилл Кулеш")
    run = finish.parse_run("R" + E.join(body) + "")
    assert [(r.bib, r.status, r.note) for r in run.rows] == [(300, "DNF", ""), (135, "DQ", ""), (154, "DQ", "TR 16.8")]
    assert run.finished


def _png() -> bytes:
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (2, 2)).save(buf, "PNG")
    return buf.getvalue()


def test_pb_never_worse_than_sb(db, admin_client, comp):
    """ЛР в базе на «взрослом» снаряде хуже СБ сезона на юношеском (Бушунова: ЛР 58.46, СБ 61.61): в колонке ЛР
    и в отметках ЛР не хуже СБ, результат между ними не отмечается ни PB, ни SB."""
    from datetime import date

    from apps.athletes.models import PersonalBest, SeasonBest
    from apps.athletes.services import records
    from apps.lynx.services import marks

    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    a, b = [i.athlete for i in HeatEntry.objects.filter(heat__event=run60).select_related("athlete")[:2]]
    PersonalBest.objects.create(athlete=a, discipline=run60.discipline, result="7.50", date=date(2025, 1, 1))
    SeasonBest.objects.create(athlete=a, discipline=run60.discipline, result="7.30", date=date(comp.start_date.year, 1, 2))
    PersonalBest.objects.create(athlete=b, discipline=run60.discipline, result="7.20", date=date(2025, 1, 1))
    SeasonBest.objects.create(athlete=b, discipline=run60.discipline, result="7.40", date=date(comp.start_date.year, 1, 2))
    pb, sb = records.athlete_bests(run60, [a.pk, b.pk])
    assert (pb[a.pk], sb[a.pk]) == ("7.30", "7.30") and (pb[b.pk], sb[b.pk]) == ("7.20", "7.40")
    bench = marks.Benchmarks(run60, [a.pk, b.pk])
    assert bench.flags(a.pk, D("7.35")) == [] and bench.flags(a.pk, D("7.25")) == ["PB"]
    assert bench.flags(b.pk, D("7.30")) == ["SB"] and bench.flags(b.pk, D("7.10")) == ["PB"]


def test_entry_pb_not_worse_than_sb(db, comp):
    """Заявки и список заявленных: ЛР не хуже СБ сезона, проверка «лучше ЛР» идёт по нему же."""
    from datetime import date

    from apps.athletes.models import Athlete, PersonalBest, SeasonBest
    from apps.competitions.models import Discipline
    from apps.entries.services import checks

    event = comp.events.select_related("discipline", "competition").first()
    athlete = Athlete.objects.first()
    PersonalBest.objects.create(athlete=athlete, discipline=event.discipline, result="7.50", date=date(2025, 1, 1))
    SeasonBest.objects.create(athlete=athlete, discipline=event.discipline, result="7.30", date=date(comp.start_date.year, 1, 2))
    better = "7.30" if event.discipline.lower_is_better else "7.50"
    assert checks.personal_best(athlete, event).result == better
    assert checks.athlete_pb(Athlete.objects.prefetch_related("personalbests", "seasonbests").get(pk=athlete.pk),
                             event).result == better


def test_throw_bests_by_event_implement(db, comp):
    """Метания: ЛР и СБ тем весом снаряда, что на виде (Бушунова: молот 3 кг у девушек U18), результаты соревнований
    и после них не считаются; вес на виде можно задать вручную («4 кг»)."""
    from datetime import date

    from apps.athletes.models import Athlete, PersonalBest, ProtocolResult, SeasonBest
    from apps.athletes.services import records
    from apps.competitions.models import AgeGroup, CompetitionEvent, Discipline
    from apps.lynx.services import marks

    u18 = AgeGroup.objects.create(competition=comp, category="U18", birth_year_from=2010)
    hammer = Discipline.objects.get(code="hammer")
    ev = CompetitionEvent.objects.create(competition=comp, discipline=hammer, age_group=u18, sex="F")
    a = Athlete.objects.create(last_name="Бушунова", first_name="Дарья", sex="F", birth_date=date(2010, 2, 22),
                               region=Athlete.objects.first().region)
    year = comp.start_date.year
    for d, res, note in ((date(year - 2, 12, 18), "58.46", ""), (date(year - 2, 11, 21), "60.02", "молот 3 кг (U16)"),
                         (date(year - 1, 4, 23), "61.61", "молот 3 кг (U18)"),
                         (date(year, 1, 10), "57.00", "молот 3 кг (U18)"), (comp.start_date, "65.00", "молот 3 кг (U18)")):
        ProtocolResult.objects.create(athlete=a, discipline=hammer, result=res, value=D(res), date=d, implement=note,
                                      competition="Т")
    PersonalBest.objects.create(athlete=a, discipline=hammer, result="58.46", date=date(year - 2, 12, 18))
    SeasonBest.objects.create(athlete=a, discipline=hammer, result="57.00", date=date(year, 1, 10))
    assert records.athlete_bests(ev, [a.pk]) == ({a.pk: "61.61"}, {a.pk: "57.00"})
    bench = marks.Benchmarks(ev, [a.pk])
    assert bench.flags(a.pk, D("61.19")) == ["SB"] and bench.flags(a.pk, D("62.00")) == ["PB"]
    ev.implement = "4 кг"
    assert records.athlete_bests(ev, [a.pk]) == ({a.pk: "58.46"}, {})


def test_secretary_uploads_photofinish_to_one_heat(db, admin_client, client, comp, settings, tmp_path):
    """Снимка из Lynx нет: секретарь загружает фотофиниш на забег вручную, зритель видит кнопку «Фотофиниш»."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.live.services.photos import competition_photos
    from apps.protocols.models import Heat

    settings.MEDIA_ROOT = tmp_path
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    run60.lynx_number = 9
    run60.save()
    comp.lynx_live = comp.published = True
    comp.save()
    heat = Heat.objects.filter(event=run60).first()
    items = list(heat.entries.select_related("entry_row"))
    items[0].entry_row.bib = 901
    items[0].entry_row.save()
    rows = [{"place": 1, "status": "", "lane": items[0].position, "bib": 901, "name": "А", "team": "К", "time": "7.231",
             "reaction": "0.152"}]
    LiveRun.objects.create(competition=comp, event=run60, event_no=9, round=heat.round, heat=heat.number,
                           finished=True, rows=rows)
    event_url = reverse("lynx:online_event", args=[comp.pk, run60.pk])
    assert "Загрузить фотофиниш" in admin_client.get(event_url).content.decode()
    assert "Загрузить фотофиниш" not in client.get(event_url).content.decode()      # публике нет
    url = reverse("lynx:upload_heat_photo", args=[heat.pk])
    assert client.post(url, {"photo": SimpleUploadedFile("x.png", _png())}).status_code == 302   # без входа
    heat.refresh_from_db()
    assert not heat.photo
    admin_client.post(url, {"photo": SimpleUploadedFile("my.png", _png())})
    heat.refresh_from_db()
    assert heat.photo.name.startswith("photofinish/")
    page = client.get(event_url).content.decode()
    assert 'class="pf-btn"' in page and heat.photo.url in page
    assert url not in admin_client.get(event_url).content.decode()       # у этого забега снимок есть: формы нет
    assert competition_photos(comp)[run60.pk]["finish"][0]["url"] == heat.photo.url
