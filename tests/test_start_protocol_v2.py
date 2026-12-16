"""Стартовый протокол нового образца (10.12.2026): колонки PB/SB без разряда, PDF вида на «Стартовых»,
сборник плиткой на «Информации»."""

from django.urls import reverse

from apps.protocols.models import Heat, PublishedProtocol
from apps.protocols.services import published, result_doc
from tests.test_start_lists import comp  # noqa: F401


def test_start_table_columns_pb_sb_without_rank(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    from apps.protocols import views

    run = comp.events.get(discipline__code="run-60")
    block = views._round_blocks(run)[0]
    views._start_sections(block)
    heads = [c.head for c in block["sections"][0]["table"].cols]
    assert "PB" in heads and "SB" in heads and "Разр." not in heads and "ЛР" not in heads
    assert heads[:3] == ["Дор", "№", "Фамилия, имя"] or heads[:3] == ["Пор", "№", "Фамилия, имя"]
    assert ("PB", "личный рекорд") in result_doc.START_LEGEND


def test_relay_document_code_like_world_athletics():
    from types import SimpleNamespace

    from apps.protocols.services.documents import discipline_code

    relay = SimpleNamespace(code="relay-4x100", group="relay", distance_m=400, short_track=False)
    mixed = SimpleNamespace(code="relay-mixed-4x400", group="relay", distance_m=1600, short_track=False)
    assert discipline_code(relay) == "4X100" and discipline_code(mixed) == "4X400MX"


def test_start_pdfs_published_on_start_tab_and_info(admin_client, client, comp, monkeypatch):
    rendered = []

    def fake_start(competition, blocks, base_url, collection=False):
        rendered.append(collection)
        return b"%PDF-start" + (b"-all" if collection else b"")

    from apps.protocols import views

    monkeypatch.setattr(views, "render_start", fake_start)
    comp.published = True
    comp.save()
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run = comp.events.get(discipline__code="run-60")
    url = reverse("protocols:public_event_start", args=[comp.pk, run.pk])
    assert client.get(url).status_code == 404                    # старт не опубликован
    assert published.build_start(comp) == 0
    admin_client.post(reverse("protocols:publish_start", args=[comp.pk]))
    comp.refresh_from_db()
    n_events = comp.events.filter(heats__isnull=False).distinct().count()
    assert published.build_start(comp) == n_events + 1           # виды и сборник
    assert published.build_start(comp) == 0                     # ничего не поменялось
    response = client.get(url)
    assert response.status_code == 200 and b"".join(response.streaming_content) == b"%PDF-start"
    assert ".SL1..v1.pdf" in response["Content-Disposition"]
    start_tab = client.get(reverse("competitions:detail", args=[comp.pk]), {"tab": "start"}).content.decode()
    assert url in start_tab and f"{url}?view=1" in start_tab and "Открыть стартовый протокол" in start_tab
    shown = client.get(url, {"view": "1"})                         # посмотреть в браузере, а не только скачать
    assert shown.status_code == 200 and shown["Content-Disposition"].startswith("inline")
    info = client.get(reverse("competitions:detail", args=[comp.pk])).content.decode()
    assert "Стартовые протоколы" in info and reverse("protocols:public_start_collection", args=[comp.pk]) in info
    assert "Итоговые протоколы" not in info
    all_pdf = client.get(reverse("protocols:public_start_collection", args=[comp.pk]))
    assert b"".join(all_pdf.streaming_content) == b"%PDF-start-all"
    # перестановка в забеге: вид собирается заново при скачивании, номер документа растёт
    heat = Heat.objects.filter(event=run).first()
    a, b = list(heat.entries.order_by("position"))[:2]
    a.position, b.position = b.position, a.position
    a.save()
    b.save()
    assert ".SL2..v1.pdf" in client.get(url)["Content-Disposition"]
    # итоговые и стартовые не путаются
    assert not PublishedProtocol.objects.filter(competition=comp, kind="RS").exists()
    # старт снят с публикации: файлы убираются
    admin_client.post(reverse("protocols:publish_start", args=[comp.pk]), {"action": "hide"})
    comp.refresh_from_db()
    published.build_start(comp)
    assert not PublishedProtocol.objects.filter(competition=comp, kind="SL").exists()
    assert client.get(url).status_code == 404


def test_start_shows_national_meet_record_and_season_leader_always(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    from apps.protocols import views

    run = comp.events.get(discipline__code="run-60")
    block = views._round_blocks(run)[0]
    views._start_sections(block)
    labels = [r["label"] for r in block["recs"]]
    assert labels[0].startswith("Рекорд РБ") and labels[-1] == "Лидер сезона"
    assert result_doc.meet_record_label(comp) in labels and len(labels) == 3


def test_start_collection_download_checks_freshness_in_background_once_a_minute(admin_client, client, comp,
                                                                                  monkeypatch):
    """Скачивание сборника стартовых не сверяет все забеги (2,5–3,5 с на сервере): сверка в фоне, раз в минуту."""
    from django.core.cache import cache

    from apps.protocols import views

    monkeypatch.setattr(views, "render_start", lambda *a, **k: b"%PDF-start")
    comp.published = True
    comp.save()
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    admin_client.post(reverse("protocols:publish_start", args=[comp.pk]))
    comp.refresh_from_db()
    published.build_start(comp)
    cache.delete(f"sl-check:{comp.pk}")
    monkeypatch.setattr(published, "start_collection_hash",
                        lambda c: (_ for _ in ()).throw(AssertionError("сверка в запросе")))
    scheduled = []
    monkeypatch.setattr(published, "schedule", scheduled.append)
    url = reverse("protocols:public_start_collection", args=[comp.pk])
    for _ in range(3):
        response = client.get(url)
        assert response.status_code == 200 and b"".join(response.streaming_content) == b"%PDF-start"
    assert scheduled == [comp.pk]


def test_tabs_follow_competition_stage_participants_then_start_then_only_pdf(admin_client, client, comp):
    """«Участники» до публикации стартовых, потом «Стартовые», после утверждения всех видов вкладки нет."""
    from django.utils import timezone

    comp.published = True
    comp.save()
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    page = reverse("competitions:detail", args=[comp.pk])
    html = client.get(page).content.decode()
    assert "?tab=entered" in html and "?tab=start" not in html
    admin_client.post(reverse("protocols:publish_start", args=[comp.pk]))
    html = client.get(page).content.decode()
    assert "?tab=entered" not in html and "?tab=start" in html
    comp.events.filter(heats__isnull=False).update(results_official_at=timezone.now())
    html = client.get(page).content.decode()
    assert "?tab=entered" not in html and "?tab=start" not in html
    assert client.get(page, {"tab": "start"}).status_code == 200                 # старые ссылки работают


def test_start_collection_has_no_coaches_roster(admin_client, comp, monkeypatch):
    """Дима 15.12.2026: «Список участников с тренерами» только в итоговом, в стартовом сборнике его нет."""
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    from apps.protocols import views

    parts = []
    real = views.render_pdf

    def spy(template, ctx, **kw):
        parts.append(ctx.get("part"))
        return real(template, ctx, **kw)

    monkeypatch.setattr(views, "render_pdf", spy)
    blocks = [b for ev in comp.events.filter(heats__isnull=False).distinct() for b in views._round_blocks(ev)]
    for b in blocks:
        views._start_sections(b)
    pdf = views.render_start(comp, blocks, base_url="/", collection=True)
    assert pdf.startswith(b"%PDF") and "roster" not in parts and {"cover", "tech", "event"} <= set(parts)
