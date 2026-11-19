"""Инструкции на сайте: страницы из docs/guides, Word-версии, noindex, экранирование."""

from apps.accounts.services import guides


def test_markdown_render_basics():
    html = guides.render("# Заголовок\n\nТекст **жирный** и `код` <script>\n\n- раз\n  - вложенный\n- два\n\n"
                         "1. первый\n2. второй\n\n| A | B |\n|---|---|\n| x | **y** |\n")
    assert "<h1>Заголовок</h1>" in html and "<b>жирный</b>" in html and "<code>код</code>" in html
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert html.count("<ul>") == 2 and "<ol>" in html and "<th>A</th>" in html and "<td><b>y</b></td>" in html


def test_guide_pages_are_public_noindex_and_offer_docx(client, db):
    for slug in guides.GUIDES:
        page = client.get(f"/help/{slug}/")
        assert page.status_code == 200
        text = page.content.decode()
        assert 'name="robots" content="noindex, nofollow"' in text and "Скачать Word" in text
        doc = client.get(f"/help/{slug}.docx")
        assert doc.status_code == 200 and doc["Content-Disposition"].startswith("attachment")
    assert client.get("/help/nope/").status_code == 404


def test_guides_are_not_linked_from_menu(client, db):
    assert "/help/" not in client.get("/").content.decode()
