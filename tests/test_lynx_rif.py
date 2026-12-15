"""Реакция ReacTime (RIF): разбор настоящего файла, запись в забег, фальстарт, загрузка файла и поток по порту."""

from decimal import Decimal as D
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.lynx.services import ingest, rif
from apps.protocols.models import HeatEntry
from tests.test_start_lists import comp  # noqa: F401

FIX = Path(__file__).parent / "fixtures/lynx/029-3-01.rif"


def test_parse_real_rif_file_from_reactime():
    heats = rif.parse_rif(FIX.read_bytes())
    assert len(heats) == 1
    h = heats[0]
    assert (h.event, h.round, h.heat, h.name) == (29, 3, 1, "100 Meter Hurdles Women")
    assert len(h.rows) == 8
    first, last = h.rows[0], h.rows[-1]
    assert (first.bib, first.lane, first.last_name, first.first_name, first.team, first.reaction) == (
        230, 1, "Merriman", "Donica", "Ohio State", D("0.423"))
    assert (last.bib, last.lane, last.reaction) == (133, 8, D("0.281"))
    assert [r.reaction for r in h.rows][2:5] == [D("0.828"), D("1.366"), D("0.308")]
    assert rif.is_false_start(D("0.099")) and not rif.is_false_start(D("0.100")) and not rif.is_false_start(None)


def test_decode_variants():
    text = "60,1,2,Бег 60\n,12,3,Иванов,Иван,Брест,0.152,\n"
    for enc in ("utf-16", "utf-8-sig", "cp1251"):
        heats = rif.parse_rif(text.encode(enc))
        assert heats[0].name == "Бег 60" and heats[0].rows[0].reaction == D("0.152") and heats[0].rows[0].lane == 3


def test_apply_rif_sets_reaction_by_bib_then_lane(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    run60.lynx_number = 9
    run60.save()
    items = list(HeatEntry.objects.filter(heat__event=run60, heat__number=1).select_related("entry_row"))
    a, b = items[0], items[1]
    a.entry_row.bib, b.entry_row.bib = 701, 702
    a.entry_row.save()
    b.entry_row.save()
    text = f"9,1,1,Бег 60\n,701,99,Один,А,Т,0.152,\n,555,{b.position},Два,Б,Т,0.091,\n,900,1,Нет,В,Т,0.200,\n"
    report = rif.apply_rif(comp, "t.rif", text)
    a.refresh_from_db()
    b.refresh_from_db()
    assert a.reaction == D("0.152") and b.reaction == D("0.091")        # первый по номеру, второй по дорожке
    assert report.applied == 2 and report.false_starts == 1 and report.errors == ["№ 900 Нет: нет в забеге"]
    assert rif.apply_rif(comp, "x", "ничего").errors == ["в файле нет забегов"]


def test_secretary_uploads_rif_file(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    run60.lynx_number = 9
    run60.save()
    item = HeatEntry.objects.filter(heat__event=run60, heat__number=1).select_related("entry_row").first()
    item.entry_row.bib = 801
    item.entry_row.save()
    data = SimpleUploadedFile("009-1-01.rif", "9,1,1,Бег 60\n,801,1,А,Б,В,0.143,\n".encode("utf-16"))
    page = admin_client.post(reverse("protocols:upload_lif", args=[comp.pk]), {"files": [data]}, follow=True).content.decode()
    item.refresh_from_db()
    assert item.reaction == D("0.143") and "реакций загружено 1" in page


def test_reaction_port_stream_writes_reactions_to_live_competition(db, comp):
    run60 = comp.events.get(discipline__code="run-60")
    run60.lynx_number = 9
    run60.save()
    from apps.protocols.services import start_lists

    start_lists.build_start(comp, seed=1)
    item = HeatEntry.objects.filter(heat__event=run60, heat__number=1).select_related("entry_row").first()
    item.entry_row.bib = 811
    item.entry_row.save()
    router = ingest.Router()
    payload = f"9,1,1,Бег 60\n,811,{item.position},А,Б,В,0.187,\n".encode("utf-16")
    for i in range(0, len(payload), 7):                         # куски по сети
        router.feed(2012, "10.0.0.5:1", payload[i:i + 7])
    item.refresh_from_db()
    assert item.reaction is None                                 # соревнование не в эфире: ничего не записано
    comp.lynx_live = comp.lynx_ports = True
    comp.start_date = timezone.localdate()
    comp.end_date = timezone.localdate()
    comp.save()
    router2 = ingest.Router()
    for i in range(0, len(payload), 7):
        router2.feed(2012, "10.0.0.5:2", payload[i:i + 7])
    item.refresh_from_db()
    assert item.reaction == D("0.187")
    router2.close(2012, "10.0.0.5:2")


def test_rif_stream_keeps_only_unfinished_line():
    """Поток RIF не копит принятое за день: держит только неполную строку и строку текущего забега."""
    from apps.lynx.services.rif import RifStream, parse_rif

    for enc in ("utf-16", "utf-8"):
        stream = RifStream()
        payload = "9,1,1,Бег 60\r\n,811,3,Иванов,Б,В,0.187,\r\n,812,4,Петров,Б,В,0.201,\r\n".encode(enc)
        out = []
        for i in range(0, len(payload), 6):
            text = stream.feed(payload[i:i + 6])
            if text:
                out.append(text)
            assert len(stream.data) < 80
        rows = [r for t in out for h in parse_rif(t) for r in h.rows]
        assert [(r.bib, str(r.reaction)) for r in rows] == [(811, "0.187"), (812, "0.201")]
        assert all(parse_rif(t)[0].event == 9 for t in out)       # у каждого куска своя строка забега
        assert stream.data == b"" and stream.header == "9,1,1,Бег 60"
