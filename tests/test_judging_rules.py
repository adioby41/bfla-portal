"""Раздел «Правила»: переводы правил WA/EA/WMA в виде книги."""
import re
from pathlib import Path

import pytest
from django.conf import settings

from apps.judging.services import rules


def test_every_file_is_in_catalog_and_renders():
    listed = [s for _, _, slugs in rules.GROUPS for s in slugs]
    files = sorted(p.stem for p in rules.RULES_DIR.glob("*.md"))
    assert sorted(listed) == files
    for slug in files:
        doc = rules.load(slug)
        assert doc.title and doc.title != slug, slug
        assert doc.org in {"World Athletics", "European Athletics", "World Masters Athletics"}, slug
        assert doc.html, slug


def test_rules_book_numbers_and_colours():
    doc = rules.load("wa-cr-tr-2026")
    assert 'id="p17.3.1"' in doc.html and 'id="tr27"' in doc.html and 'id="cr18"' in doc.html
    assert doc.html.count('class="rcomment') > 100       # зелёные толкования
    assert doc.html.count('class="rnote') > 150          # примечания Note
    assert ":::" not in doc.html and "{изм}" not in doc.html
    # все пункты книги: от правил толкования до TR57
    nums = re.findall(r'class="rp[^"]*" id="p([\d.]+)(?:-\d+)?"', doc.html)
    assert len(nums) >= 860 and "57.10" in nums


def test_figures_exist():
    for slug in [s for _, _, slugs in rules.GROUPS for s in slugs]:
        text = (rules.RULES_DIR / f"{slug}.md").read_text(encoding="utf-8")
        for page in re.findall(r"^::: figure стр=(\d+)", text, re.M):
            assert (Path(settings.BASE_DIR) / "static" / "rules" / slug / f"p{page}.png").is_file(), (slug, page)


def test_markup_is_escaped():
    r = rules._Renderer("x")
    html = r.render(["<script>alert(1)</script> **17.1** a", "", "**3.2** <b>x</b><br>y"])
    assert "<script>" not in html and "&lt;b&gt;" in html and "<br>" in html
    assert 'id="p3.2"' in html


def test_search():
    hits = rules.search("фальстарт")
    assert hits and all("фальстарт" in h["match"].lower() for h in hits)
    assert rules.search("ab") == []


@pytest.mark.django_db
def test_pages(client):
    r = client.get("/judges/rules/")
    assert r.status_code == 200 and "Правила соревнований и технические правила" in r.content.decode()
    r = client.get("/judges/rules/?q=ветромер")
    assert r.status_code == 200 and "<mark>" in r.content.decode()
    r = client.get("/judges/rules/wa-starting/")
    assert r.status_code == 200 and "rb-page" in r.content.decode()
    assert client.get("/judges/rules/net-takogo/").status_code == 404


def test_catalog_does_not_parse_documents(monkeypatch):
    """Каталог читает только шапки файлов: после перезапуска сервера страница не ждёт разбора 132 документов."""
    monkeypatch.setattr(rules, "_load", lambda *a: pytest.fail("каталог разобрал документ целиком"))
    rules._head.cache_clear()
    docs = [d for _, _, group in rules.catalog() for d in group]
    assert len(docs) == sum(len(slugs) for _, _, slugs in rules.GROUPS)
    assert all(d.title != d.slug and d.org for d in docs)


def test_catalog_heads_match_full_documents():
    for d in [d for _, _, group in rules.catalog() for d in group]:
        full = rules.load(d.slug)
        assert (d.title, d.original, d.org, d.date) == (full.title, full.original, full.org, full.date)


def test_search_index_is_shared_through_cache(monkeypatch):
    """Второй процесс сайта берёт готовые тексты из общего кеша, а не разбирает документы заново."""
    from django.core.cache import cache

    cache.clear()
    rules._index.clear()
    rules.warm()
    expected = [(h["doc"].slug, h["anchor"], h["match"]) for h in rules.search("ветромер")]
    rules._index.clear()                                  # другой процесс: своя память пуста
    monkeypatch.setattr(rules, "_blocks", lambda *a: pytest.fail("документы разобраны заново"))
    assert expected and [(h["doc"].slug, h["anchor"], h["match"]) for h in rules.search("ветромер")] == expected


def test_search_index_needs_no_collected_static(monkeypatch):
    """В контейнере планировщика статика не собрана: адрес рисунка получить нельзя, а тексты собрать надо."""
    monkeypatch.setattr(rules, "static", lambda path: pytest.fail(path))
    for slug in ("wa-cr-tr-2026", "wa-photo-finish"):
        assert rules._blocks(slug)


def test_search_index_blocks_match_pages():
    for slug in ("wa-cr-tr-2026", "wa-photo-finish"):
        assert rules._blocks(slug) == rules.load(slug).blocks
