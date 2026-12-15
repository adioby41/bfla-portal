"""Справочники судейства: категории, должности, СОАТО."""

from django.core.management import call_command

from apps.judging.models import JudgeCategory, Position, Settlement
from apps.judging.services.soato import parse, split_kind


def test_seeded_categories_and_positions(db):
    cats = list(JudgeCategory.objects.values_list("code", "min_competitions", "min_gsk", "reattest_months"))
    assert cats == [("sport", 2, 0, 12), ("first", 6, 0, 12), ("national", 12, 6, 24), ("higher", 25, 10, 48)]
    # Порог в каждые 12 месяцев только у первой категории (п. 6 Положения № 14)
    assert list(JudgeCategory.objects.filter(every_12_months=True).values_list("code", flat=True)) == ["first"]
    gsk = set(Position.objects.filter(gsk=True).values_list("name", flat=True))
    assert gsk == {"Главный судья", "Заместитель главного судьи", "Главный секретарь",
                   "Заместитель главного секретаря", "Директор соревнований"}
    assert Position.objects.filter(name="Технический делегат", gsk=False).exists()
    assert not Position.objects.filter(name="Рефери", gsk=True).exists()


def test_home_states_thresholds_per_window(client, db):
    html = client.get("/judges/").content.decode()
    assert "за этот срок не менее 12" in html and "за этот срок не менее 25" in html
    assert "ежегодно не менее 12" not in html and "ежегодно не менее 25" not in html
    assert "внутреннее правило БФЛА" in html


ROWS = [
    ("1000000000", "Брестская область"),
    ("1201000000", "Брестский район"),
    ("1201800000", "Тельминский сельсовет"),
    ("1201800001", "аг. Тельмы"),
    ("1401000000", "г. Брест"),
    ("4220000000", "Гродненский район"),
    ("4220801013", "д. Стайки"),
    ("5000000000", "г. Минск"),
    ("6250000000", "Минский район", ""),
    ("6250856004", "Стайки", "д."),
    ("код", "название"),
]


def test_parse_soato():
    places = {p.code: p for p in parse(ROWS)}
    assert set(places) == {"1201800001", "1401000000", "4220801013", "6250856004"}
    assert places["1201800001"].district == "Брестский район" and places["1201800001"].kind == "аг."
    assert places["4220801013"].region == "Гродненская"
    assert places["6250856004"].kind == "д." and places["6250856004"].region == "Минская"
    assert split_kind("г.п. Шарковщина") == ("Шарковщина", "г.п.")


def test_load_command(db, tmp_path):
    f = tmp_path / "soato.csv"
    f.write_text("\n".join(";".join(r) for r in ROWS[:-1]), encoding="cp1251")
    call_command("load_soato", str(f))
    call_command("load_soato", str(f))
    assert Settlement.objects.count() == 4
    assert set(Settlement.objects.filter(name="Стайки").values_list("region__name", flat=True)) == {
        "Гродненская", "Минская"}
