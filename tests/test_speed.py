"""Страница «Скорость сайта»: замер времени ответа, расчёты по гистограмме, доступ, проверка основных страниц."""

import json

import pytest
from django.urls import reverse

from apps.analytics import speed


@pytest.fixture(autouse=True)
def _fresh_store():
    speed._memory.clear()
    yield
    speed._memory.clear()


def test_group_of():
    assert speed.group_of("competitions:home", "/") == "competitions:home"
    assert speed.group_of("competitions:home", "/", tab="past") == "competitions:home?past"
    assert speed.group_of("competitions:detail", "/competitions/5/") == "competitions:detail?info"
    assert speed.group_of("competitions:detail", "/competitions/5/", tab="results") == "competitions:detail?results"
    # мусор в ?tab= не плодит ключи
    assert speed.group_of("competitions:detail", "/competitions/5/", tab="x' or 1=1") == "competitions:detail?info"
    assert speed.group_of("athletes:registry", "/athletes/", htmx=True) == "athletes:registry+hx"
    assert speed.group_of(None, "/static/css/main.css") is None
    assert speed.group_of(None, "/nope/") is None
    assert speed.group_of("analytics:speed", "/analytics/speed/") is None
    assert speed.group_of("admin:index", "/admin/") == "admin"
    assert speed.label_of("athletes:registry+hx") == "Спортсмены · поиск"
    assert speed.label_of("athletes:detail+hx") == "Карточка спортсмена · обновление"
    assert speed.label_of("entries:sent") == "entries:sent"


def test_buckets_and_percentiles():
    assert speed.bucket_of(5) == 0
    assert speed.bucket_of(10) == 0
    assert speed.bucket_of(11) == 1
    assert speed.bucket_of(20000) == len(speed.BOUNDS_MS)
    hist = [0] * (len(speed.BOUNDS_MS) + 1)
    hist[speed.bucket_of(180)] = 100      # все ответы 150–200 мс
    assert speed.percentile(hist, 0.5) == pytest.approx(175)
    assert speed.percentile(hist, 0.95) == pytest.approx(197.5)
    hist[-1] = 100                        # половина дольше 10 с
    assert speed.percentile(hist, 0.95) == 10000
    assert speed.percentile([0] * len(hist), 0.5) is None


def test_record_and_merge():
    st = speed._memory
    t = 1_800_000_000.0
    for ms in (80, 120, 1500):
        st.record(speed.record_ops("competitions:home", ms, 200, "/", t))
    st.record(speed.record_ops("competitions:home", 90, 500, "/", t + 3600))
    minute = speed.merge(st.hashes_get([f"m:{int(t // 60)}"]))["competitions:home"]
    assert (minute.n, minute.ms, minute.errors) == (3, 1700, 0)
    assert minute.slow_share == pytest.approx(1 / 3)
    hours = speed.merge(st.hashes_get([f"h:{int(t // 3600)}", f"h:{int(t // 3600) + 1}"]))["competitions:home"]
    assert (hours.n, hours.errors) == (4, 1)
    last = [json.loads(x)["ms"] for x in st.lists_get(["last:competitions:home"])[0]]
    assert last == [90, 1500, 120, 80]
    slow = [json.loads(x)["ms"] for x in st.lists_get(["slow"])[0]]
    assert slow == [90, 1500]           # ошибка 500 и ответ дольше секунды


def test_last_list_is_trimmed():
    for i in range(speed.LAST_PER_GROUP + 5):
        speed._memory.record(speed.record_ops("competitions:home", i, 200, "/", 1_800_000_000.0))
    assert len(speed._memory.lists_get(["last:competitions:home"])[0]) == speed.LAST_PER_GROUP


def test_middleware_records_real_requests(client, db):
    client.get(reverse("competitions:home"))
    client.get(reverse("athletes:registry"), {"q": "Иван"}, headers={"HX-Request": "true"})
    client.get("/static/css/main.css")
    stats = speed.merge(speed._memory.hashes_get([f"h:{int(speed.now() // 3600)}"]))
    assert set(stats) == {"competitions:home", "athletes:registry+hx"}
    assert stats["competitions:home"].n == 1


def test_access(client, django_user_model, db):
    url = reverse("analytics:speed")
    assert client.get(url).status_code == 302
    client.force_login(django_user_model.objects.create_user("x", password="p-12345678"))
    assert client.get(url).status_code == 403
    client.force_login(django_user_model.objects.create_user("staff", password="p-12345678", is_staff=True))
    assert client.get(url).status_code == 200


@pytest.mark.parametrize("period", ["hour", "day", "week", "bogus"])
def test_page_renders_and_is_not_counted(admin_client, period):
    admin_client.get(reverse("competitions:home"))
    response = admin_client.get(reverse("analytics:speed"), {"period": period})
    assert response.status_code == 200
    text = response.content.decode()
    assert "Главная" in text
    assert "Скорость сайта" in text
    response = admin_client.get(reverse("analytics:speed"), {"period": period, "page": "competitions:home"},
                                headers={"HX-Request": "true"})
    assert response.status_code == 200
    assert "<html" not in response.content.decode()
    stats = speed.merge(speed._memory.hashes_get([f"h:{int(speed.now() // 3600)}"]))
    assert "analytics:speed" not in str(list(stats))


def test_probe_opens_main_pages_once_a_minute(admin_client):
    url = reverse("analytics:speed")
    assert admin_client.post(url).status_code == 302
    text = admin_client.get(url).content.decode()
    assert "Рекорды" in text and "проверка" in text
    # проверочные запросы не смешиваются с настоящими посетителями
    stats = speed.merge(speed._memory.hashes_get([f"h:{int(speed.now() // 3600)}"]))
    assert "competitions:home" not in stats
    from django.core.cache import cache
    first = cache.get("speed:probe")
    admin_client.post(url)
    assert cache.get("speed:probe") == first      # второй раз в ту же минуту не запускается
