"""Инструкции из docs/guides/*.md как страницы сайта: простой Markdown (заголовки, списки, таблицы,
**жирный**, *курсив*, `код`) в HTML. Весь текст экранируется, сырой HTML из файла не проходит."""

import re
from html import escape
from pathlib import Path

from django.conf import settings

GUIDES_DIR = Path(settings.BASE_DIR) / "docs" / "guides"
# адрес → (файл без расширения, заголовок вкладки)
GUIDES = {
    "predstavitel": ("01_predstavitel", "Инструкция для представителя команды"),
    "sekretar": ("02_sekretar", "Инструкция для секретаря соревнований"),
    "operator": ("03_operator", "Инструкция для оператора ввода результатов"),
}

_INLINE = re.compile(r"\*\*(.+?)\*\*|\*(.+?)\*|`(.+?)`")


def inline(text: str) -> str:
    out, last = [], 0
    for m in _INLINE.finditer(text):
        out.append(escape(text[last:m.start()]))
        bold, italic, code = m.groups()
        if bold is not None:
            out.append(f"<b>{inline(bold)}</b>")
        elif italic is not None:
            out.append(f"<i>{inline(italic)}</i>")
        else:
            out.append(f"<code>{escape(code)}</code>")
        last = m.end()
    out.append(escape(text[last:]))
    return "".join(out)


def _table(lines: list[str]) -> str:
    rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in lines]
    head, body = rows[0], [r for r in rows[1:] if not all(re.fullmatch(r":?-+:?", c) for c in r)]
    html = ['<div class="table-scroll"><table class="list"><tr>']
    html += [f"<th>{inline(c)}</th>" for c in head]
    html.append("</tr>")
    for r in body:
        html.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>")
    html.append("</table></div>")
    return "".join(html)


def render(markdown: str) -> str:
    """Markdown инструкции → HTML для страницы."""
    lines = markdown.splitlines()
    html: list[str] = []
    stack: list[str] = []          # открытые списки: "ul" или "ol"
    i = 0

    def close_lists(depth: int = 0):
        while len(stack) > depth:
            html.append(f"</li></{stack.pop()}>")

    while i < len(lines):
        line = lines[i]
        if line.lstrip().startswith("|"):
            close_lists()
            block = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                block.append(lines[i])
                i += 1
            html.append(_table(block))
            continue
        m_head = re.match(r"^(#{1,3}) (.*)", line)
        m_item = re.match(r"^(\s*)([-*]|\d+\.) (.*)", line)
        if m_head:
            close_lists()
            level = len(m_head.group(1))
            html.append(f"<h{level}>{inline(m_head.group(2))}</h{level}>")
        elif line.strip() == "---":
            close_lists()
            html.append("<hr>")
        elif m_item:
            depth = len(m_item.group(1)) // 2 + 1
            kind = "ol" if m_item.group(2)[0].isdigit() else "ul"
            if len(stack) >= depth and stack[depth - 1] != kind:
                close_lists(depth - 1)
            if len(stack) < depth:
                while len(stack) < depth:
                    html.append(f"<{kind}><li>")
                    stack.append(kind)
            else:
                close_lists(depth)
                html.append("</li><li>")
            html.append(inline(m_item.group(3)))
        elif not line.strip():
            # пустая строка закрывает список, только если дальше не продолжение списка
            nxt = next((l for l in lines[i + 1:] if l.strip()), "")
            if not re.match(r"^(\s*)([-*]|\d+\.) |^\s{2,}\S", nxt):
                close_lists()
        elif stack and re.match(r"^\s{2,}\S", line):
            html.append("<br>" + inline(line.strip()))      # продолжение пункта списка
        else:
            close_lists()
            html.append(f"<p>{inline(line.strip())}</p>")
        i += 1
    close_lists()
    return "\n".join(html)


def load(slug: str) -> tuple[str, str] | None:
    """(заголовок, HTML) инструкции или None."""
    if slug not in GUIDES:
        return None
    name, title = GUIDES[slug]
    path = GUIDES_DIR / f"{name}.md"
    if not path.is_file():
        return None
    return title, render(path.read_text(encoding="utf-8"))


def docx_path(slug: str) -> Path | None:
    if slug not in GUIDES:
        return None
    path = GUIDES_DIR / f"{GUIDES[slug][0]}.docx"
    return path if path.is_file() else None
