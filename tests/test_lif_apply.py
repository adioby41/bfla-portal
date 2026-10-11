"""Результаты из .lif: привязка к забегу и спортсменам, места, статусы, нулевая проверка."""

from decimal import Decimal as D

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.lynx.services.lif_apply import apply_lif
from apps.protocols.models import HeatEntry
from tests.test_start_lists import comp  # noqa: F401


def _lif(rows, ev=1, rd=3, ht=1, wind="+1,2"):
    head = f'{ev},{rd},{ht},60m,"{wind}",,,,,60,10:00:00.000\n'
    return (head + "\n".join(rows) + "\n").encode()


def _setup(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    heats = list(run60.heats.order_by("number"))
    return run60, heats


def test_apply_lif_fills_results_places_and_statuses(admin_client, comp):
    run60, heats = _setup(admin_client, comp)
    heat = heats[0]
    items = list(HeatEntry.objects.filter(heat=heat).select_related("entry_row", "athlete").order_by("position"))
    a, b, c = items[:3]
    rows = [f"1,{a.entry_row.bib},{a.position},X,Y,Br,6.912,,,0.152,,,M",
            f"2,{b.entry_row.bib},{b.position},X,Y,Br,6.850,,,0.091,,,M",
            f"DNF,{c.entry_row.bib},{c.position},X,Y,Br,,,,,,,M",
            "3,9999,8,Чужой,Иван,Vt,7.5,,,0.2,,,M"]
    # раунд забега: тот, что записан у Heat
    content = _lif(rows, ev=run60.lynx_number, rd=heat.round, ht=heat.number)
    report = apply_lif(comp, "001-1-01.lif", content)
    assert report.applied == 3 and any("9999" in e for e in report.errors)

    for item in (a, b, c):
        item.refresh_from_db()
    assert (b.place, a.place, c.place) == (1, 2, None)       # места по времени, а не по порядку в файле
    assert a.result_value == D("6.912") and a.result == "6.92"
    assert b.reaction == D("0.091") and a.wind == D("1.2")
    assert c.status == "DNF" and c.result == "DNF"


def test_apply_lif_ignores_zero_check_and_unknown_heat(admin_client, comp):
    _setup(admin_client, comp)
    zero = b"0,0,0,,,,,,,,9:25:18.1227\n1,,4,,,,0.01,,0.001,,,9:25:18.13,,,,0.001,0.001,,\n"
    assert apply_lif(comp, "zero.lif", zero).skipped
    report = apply_lif(comp, "x.lif", _lif(["1,5,1,A,B,Br,7.0,,,,,,M"], ev=77))
    assert report.applied == 0 and "нет забега" in report.errors[0]


def test_upload_lif_view_and_access(admin_client, client, comp):
    run60, heats = _setup(admin_client, comp)
    item = HeatEntry.objects.filter(heat=heats[0]).select_related("entry_row").first()
    content = _lif([f"1,{item.entry_row.bib},{item.position},X,Y,Br,6.700,,,0.140,,,M"], ev=run60.lynx_number,
                   rd=heats[0].round, ht=heats[0].number)
    url = reverse("protocols:upload_lif", args=[comp.pk])
    response = admin_client.post(url, {"files": [SimpleUploadedFile("001-1-01.lif", content),
                                                 SimpleUploadedFile("zero.lif", b"0,0,0,,,,,,,,9:25:18.1227\n")]},
                                 follow=True)
    page = response.content.decode()
    assert "загружено результатов 1" in page and "нулевая проверка" in page
    item.refresh_from_db()
    assert item.result == "6.70" and item.place == 1
    assert "Результаты и реакции из Lynx" not in admin_client.get(reverse("protocols:start", args=[comp.pk])).content.decode()   # блок убран со страницы старта
    assert client.post(url, {}).status_code in (302, 403)  # без входа и без прав нельзя
