"""Версия и дата обновления в подвале сайта."""

from datetime import datetime, timedelta, timezone

from django.urls import reverse

from config.version import parse_version, read_version


def test_parse_version():
    v = parse_version("39bb890|2026-11-11T08:40:12+03:00\n")
    assert v["commit"] == "39bb890"
    assert v["updated_at"] == datetime(2026, 11, 11, 8, 40, 12, tzinfo=timezone(timedelta(hours=3)))
    assert parse_version("") is None and parse_version("abc") is None
    assert parse_version("abc|вчера") is None and parse_version("abc|2026-11-11T08:40:12") is None


def test_read_version_without_file(tmp_path):
    assert read_version(tmp_path) is None
    (tmp_path / "VERSION").write_text("abc1234|2026-11-11T05:40:12+00:00", encoding="utf-8")
    assert read_version(tmp_path)["commit"] == "abc1234"


def test_footer_shows_version_only_to_admin(client, admin_client, db, settings):
    settings.SITE_VERSION = None
    assert "site-version" not in admin_client.get(reverse("competitions:home")).content.decode()
    settings.SITE_VERSION = parse_version("abc1234|2026-11-11T05:40:12+00:00")
    assert "abc1234" not in client.get(reverse("competitions:home")).content.decode()   # гость не видит
    page = admin_client.get(reverse("competitions:home")).content.decode()
    assert "abc1234" in page and "11.11.2026 08:40" in page          # время Минска
