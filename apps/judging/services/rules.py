"""Раздел «Правила»: переводы правил и руководств WA, EA, WMA (apps/judging/rules/*.md) как страницы сайта
в виде книги WA: номера пунктов на полях, зелёные толкования, курсивные примечания, рисунки из оригинала.

Разметка файлов (общая для всех документов, см. STYLE.md перевода):
- шапка YAML: title, original, org, date;
- `#`…`####` заголовки, `## TR17. Название` — правило;
- абзац `**17.3.1** текст` — пункт правила (номер уходит на поля);
- `::: note` … `:::` примечание (Note), `::: comment` … `:::` зелёный текст толкований,
  `::: figure стр=N` … `:::` рисунок со страницы N оригинала (static/rules/<slug>/pN.png) и подпись;
- `{изм}` в начале абзаца — двойная черта на полях (правило изменено);
- таблицы `| … |`, списки `- `/`1. `, `- [ ]`, сноски `[^1]`, **жирный**, *курсив*, ~~зачёркнутый~~, `<br>` в ячейках.
Весь текст экранируется, сырой HTML из файла не проходит (кроме <br>).
"""

import hashlib
import re
from dataclasses import dataclass, field
from functools import lru_cache
from html import escape
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.templatetags.static import static

RULES_DIR = Path(__file__).resolve().parent.parent / "rules"

# Разделы каталога: (код, заголовок, slug-и по порядку)
GROUPS = [
    ("wa-rules", "Правила World Athletics", [
        "wa-cr-tr-2026", "wa-amend-2026-03", "wa-amend-2026-07", "wa-shoe-regulations", "wa-mechanical-aids",
        "wa-was-regulations", "wa-was-app1-officials", "wa-was-app3-entries", "wa-was-app5-rounds",
    ]),
    ("wa-guides", "Руководства World Athletics", [
        "wa-td-guidelines", "wa-gold-referee", "wa-starting", "wa-photo-finish", "wa-manual-timekeeping",
        "wa-lap-scoring", "wa-umpire", "wa-video-referee", "wa-race-walking-guide", "wa-one-hour", "wa-dq-rules",
        "wa-shoe-control", "wa-shoe-faq", "wa-replacement-policy", "wa-throwing-equipment",
        "wa-terms",
    ]),
    ("ea", "Руководства European Athletics", [
        "ea-tic", "ea-call-room", "ea-infield", "ea-infield-layouts", "ea-dq-cards", "ea-protest",
        "ea-combined-events", "ea-throwing-implements", "ea-officiating-persons", "ea-timetable", "ea-rehearsal",
        "ea-video-recording", "ea-warm-up", "ea-tech-partner", "ea-tech-partner-other", "ea-area-records",
        "ea-abbreviations",
    ]),
    ("wma", "Ветераны (World Masters Athletics)", ["wma-rules-2026"]),
    ("wa-org", "World Athletics: устав и управление (книги A и B)", [
        "wa-a1-constitution", "wa-a2-congress", "wa-b11-member-federations", "wa-b21-area-associations",
        "wa-b31-governance", "wa-b32-vetting", "wa-b33-conflicts", "wa-b34-candidacy", "wa-b35-honorary",
        "wa-b36-gifts", "wa-definitions", "wa-interpretation",
    ]),
    ("wa-comp", "World Athletics: соревнования, допуск, туры, реклама (книга C)", [
        "wa-c13-diamond-league", "wa-c14-continental-tour", "wa-c15-indoor-tour", "wa-c16-label-road",
        "wa-c17-race-walking-tour", "wa-c18-combined-tour", "wa-c19-cross-country-tour", "wa-was-app2-travel",
        "wa-was-app4-subsidies", "wa-c31-ultimate", "wa-c33a-eligibility", "wa-c34-allegiance",
        "wa-c35a-female-category", "wa-c51-representatives", "wa-c61-bidding", "wa-c71-marketing",
        "wa-c72-clothing-was", "wa-c73-branding-was", "wa-c74-clothing-meetings", "wa-c75-branding-dl",
        "wa-kit-national", "wa-kit-personal", "wa-la28-qualification", "wa-ma-terms", "wa-ma-bl", "wa-ma-fj",
        "wa-ma-oh",
    ]),
    ("wa-integrity", "World Athletics: честность, антидопинг, дисциплина (книга D)", [
        "wa-d11-integrity-code", "wa-d12-safeguarding-rules", "wa-d21-aiu", "wa-d31-anti-doping",
        "wa-d31-app1-definitions", "wa-d31-app2-protocols", "wa-d41-non-doping", "wa-d42-manipulation",
        "wa-manipulation-watch", "wa-d51-tribunal", "wa-d52-disputes", "wa-data-protection",
    ]),
    ("wa-safeguarding", "World Athletics: защита от насилия и домогательств (safeguarding)", [
        "wa-sg-policy", "wa-sg-human-rights", "wa-sg-intro", "wa-sg-guide", "wa-sg-starter-pack",
        "wa-sg-app1-mf-policy", "wa-sg-app2-code", "wa-sg-app4-mf-rules", "wa-sg-app5-club-policy",
        "wa-sg-app7-report-form", "wa-sg-reporting-guidance",
    ]),
    ("wa-facilities", "World Athletics: сооружения и сертификация", [
        "wa-facilities-ch1-3", "wa-facilities-ch4-8", "wa-cert-procedures", "wa-cert-surface-specs",
        "wa-cert-brand",
    ]),
    ("ea-regs", "European Athletics: регламенты чемпионатов и турниров", [
        "ea-ch-regs", "ea-indoor-regs", "ea-team-regs", "ea-u23-regs", "ea-u20-regs", "ea-u18-regs",
        "ea-throwing-cup-regs", "ea-10000-cup-regs", "ea-race-walking-regs", "ea-cross-regs", "ea-eccc-regs",
        "ea-running-regs", "ea-trail-regs", "ea-principles-outdoor", "ea-principles-indoor",
        "ea-principles-combined", "ea-principles-cross", "ea-principles-walking", "ea-biomechanics",
        "ea-club-guidelines", "ea-cross-guidelines", "ea-cross-tech-partner",
    ]),
]

_INLINE = re.compile(r"\*\*(.+?)\*\*|~~(.+?)~~|(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])|`(.+?)`|\[\^(\w+)\]|<br\s*/?>")
_RULE_PARA = re.compile(r"^\*\*(\d+(?:\.\d+)+\.?)\*\*\s*(.*)$", re.S)
_RULE_HEAD = re.compile(r"^((?:CR|TR)\s?\d+[A-Z]?)\.\s*(.*)$")
_LIST = re.compile(r"^(\s*)([-*•]|\d+[.)]) (.*)$")


@dataclass
class Doc:
    slug: str
    title: str
    original: str = ""
    org: str = ""
    date: str = ""
    html: str = ""
    toc: list = field(default_factory=list)       # [(уровень, якорь, текст)]
    blocks: list = field(default_factory=list)    # [(якорь, заголовок раздела, обычный текст)] для поиска


def plain(text: str) -> str:
    """Текст без разметки (для поиска и оглавления)."""
    text = re.sub(r"\[\^\w+\]|<br\s*/?>|\{изм\}", " ", text)
    return re.sub(r"\s+", " ", re.sub(r"[*~`]", "", text)).strip()


def slugify(text: str) -> str:
    s = re.sub(r"[^\w.-]+", "-", plain(text).lower()).strip("-")
    return s[:60] or "s"


class _Renderer:
    def __init__(self, slug: str):
        self.slug = slug
        self.toc: list = []
        self.blocks: list = []
        self.ids: set = set()
        self.notes: dict = {}
        self.section = ""
        self.anchor = "top"

    def uid(self, base: str) -> str:
        base = base or "s"
        anchor, n = base, 2
        while anchor in self.ids:
            anchor, n = f"{base}-{n}", n + 1
        self.ids.add(anchor)
        return anchor

    def inline(self, text: str) -> str:
        out, last = [], 0
        for m in _INLINE.finditer(text):
            out.append(escape(text[last:m.start()]))
            bold, strike, italic, code, note = m.groups()
            if bold is not None:
                out.append(f"<b>{self.inline(bold)}</b>")
            elif strike is not None:
                out.append(f"<s>{self.inline(strike)}</s>")
            elif italic is not None:
                out.append(f"<i>{self.inline(italic)}</i>")
            elif code is not None:
                out.append(f"<code>{escape(code)}</code>")
            elif note is not None:
                out.append(f'<sup class="fn"><a href="#fn-{escape(note)}">{escape(note)}</a></sup>')
            else:
                out.append("<br>")
            last = m.end()
        out.append(escape(text[last:]))
        return "".join(out)

    # --- блоки ---
    def paragraph(self, text: str) -> str:
        changed = "{изм}" in text
        text = re.sub(r"\s*\{изм\}\s*", " ", text).strip() if changed else text
        cls = ["chg"] if changed else []
        m = _RULE_PARA.match(text)
        if m:
            num = m.group(1).rstrip(".")
            rest = m.group(2)
            if rest.startswith("{изм}"):
                rest, cls = rest[5:].lstrip(), cls + ["chg"]
            anchor = self.uid("p" + num)
            self.anchor = anchor
            self.blocks.append((anchor, self.section, f"{num} {plain(rest)}"))
            cls_attr = " ".join(["rp"] + cls)
            return f'<p class="{cls_attr}" id="{anchor}"><a class="rn" href="#{anchor}">{escape(num)}</a>{self.inline(rest)}</p>'
        self.blocks.append((self.anchor, self.section, plain(text)))
        cls_attr = f' class="{" ".join(cls)}"' if cls else ""
        return f"<p{cls_attr}>{self.inline(text)}</p>"

    def heading(self, level: int, text: str) -> str:
        text = text.strip()
        m = _RULE_HEAD.match(plain(text)) if level == 2 else None
        if m:
            code = m.group(1).replace(" ", "")
            anchor = self.uid(code.lower())
            self.toc.append((level, anchor, f"{code}. {m.group(2)}"))
            self.section, self.anchor = f"{code}. {m.group(2)}", anchor
            self.blocks.append((anchor, self.section, plain(text)))
            return (f'<h2 class="rh" id="{anchor}"><a class="rn" href="#{anchor}">{escape(code)}</a>'
                    f"{self.inline(m.group(2))}</h2>")
        anchor = self.uid(slugify(text))
        if level <= 3:
            self.toc.append((level, anchor, plain(text)))
        if level <= 2:
            self.section = plain(text)
        self.anchor = anchor
        self.blocks.append((anchor, self.section, plain(text)))
        return f'<h{level} id="{anchor}">{self.inline(text)}</h{level}>'

    def table(self, lines: list) -> str:
        rows = [[c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))] for line in lines]
        sep = next((i for i, r in enumerate(rows) if r and all(re.fullmatch(r":?-{2,}:?", c) for c in r if c)), None)
        head = rows[:sep] if sep is not None else []
        body = rows[sep + 1:] if sep is not None else rows
        html = ['<div class="table-scroll"><table class="rt">']
        for r in head:
            if any(c for c in r):
                html.append("<tr>" + "".join(f"<th>{self.inline(c)}</th>" for c in r) + "</tr>")
        for r in body:
            chg = any("{изм}" in c for c in r)
            r = [c.replace("{изм}", "").strip() for c in r]
            html.append(("<tr class=\"chg\">" if chg else "<tr>") + "".join(f"<td>{self.inline(c)}</td>" for c in r) + "</tr>")
            self.blocks.append((self.anchor, self.section, plain(" · ".join(r))))
        html.append("</table></div>")
        return "".join(html)

    def lst(self, lines: list) -> str:
        html, stack = [], []          # stack: [(отступ, тег)]
        for line in lines:
            m = _LIST.match(line)
            if not m:   # продолжение пункта
                html.append(" " + self.inline(line.strip()))
                continue
            ind, mark, text = len(m.group(1).expandtabs(4)), m.group(2), m.group(3)
            tag = "ol" if mark[0].isdigit() else "ul"
            while stack and stack[-1][0] > ind:
                html.append(f"</li></{stack.pop()[1]}>")
            if stack and stack[-1][0] == ind:
                if stack[-1][1] != tag:
                    html.append(f"</li></{stack.pop()[1]}>")
                else:
                    html.append("</li>")
            if not stack or stack[-1][0] < ind:
                start = f' start="{int(mark[:-1])}"' if tag == "ol" and mark[:-1] != "1" else ""
                html.append(f"<{tag}{start}>")
                stack.append((ind, tag))
            chg = "{изм}" in text
            text = text.replace("{изм}", "").strip()
            box = re.match(r"^\[( |x|X)\]\s*(.*)$", text)
            if box:
                text = box.group(2)
                html.append(f'<li class="box{" chg" if chg else ""}">' + ("☑ " if box.group(1).strip() else "☐ "))
            else:
                html.append('<li class="chg">' if chg else "<li>")
            html.append(self.inline(text))
            self.blocks.append((self.anchor, self.section, plain(text)))
        while stack:
            html.append(f"</li></{stack.pop()[1]}>")
        return "".join(html)

    def figure(self, page: str, inner: list) -> str:
        caption = self.render(inner) if any(l.strip() for l in inner) else ""
        src = static(f"rules/{self.slug}/p{page}.png")
        exists = (Path(settings.BASE_DIR) / "static" / "rules" / self.slug / f"p{page}.png").is_file()
        img = (f'<a href="{src}" target="_blank" rel="noopener"><img src="{src}" alt="Рисунок со стр. {escape(page)} '
               f'оригинала" loading="lazy"></a>') if exists else ""
        return f'<figure class="rf">{img}{f"<figcaption>{caption}</figcaption>" if caption else ""}</figure>'

    def render(self, lines: list) -> str:
        html, i, para = [], 0, []

        def flush():
            if para:
                html.append(self.paragraph(" ".join(s.strip() for s in para)))
                para.clear()

        while i < len(lines):
            line = lines[i]
            s = line.strip()
            m_block = re.match(r"^:::\s*(note|comment|figure)\b\s*(.*)$", s)
            if m_block:
                flush()
                kind, arg = m_block.group(1), m_block.group(2)
                depth, inner, i = 1, [], i + 1
                while i < len(lines):
                    t = lines[i].strip()
                    if re.match(r"^:::\s*(note|comment|figure)\b", t):
                        depth += 1
                    elif t == ":::":
                        depth -= 1
                        if depth == 0:
                            break
                    inner.append(lines[i])
                    i += 1
                i += 1
                if kind == "figure":
                    page = re.search(r"(\d+)", arg)
                    html.append(self.figure(page.group(1) if page else "0", inner))
                else:
                    changed = any("{изм}" in l[:12] for l in inner[:1])
                    cls = f"r{kind}" + (" chg" if changed else "")
                    html.append(f'<div class="{cls}">{self.render(inner)}</div>')
                continue
            if not s:
                flush()
                i += 1
                continue
            m_fn = re.match(r"^\[\^(\w+)\]:\s*(.*)$", s)
            if m_fn:
                flush()
                self.notes[m_fn.group(1)] = m_fn.group(2)
                i += 1
                continue
            m_head = re.match(r"^(#{1,4})\s+(.*)$", s)
            if m_head:
                flush()
                html.append(self.heading(len(m_head.group(1)), m_head.group(2)))
                i += 1
                continue
            if s.startswith("|"):
                flush()
                block = []
                while i < len(lines) and lines[i].strip().startswith("|"):
                    block.append(lines[i])
                    i += 1
                html.append(self.table(block))
                continue
            if re.fullmatch(r"-{3,}|\*{3,}|_{3,}", s) and not para:
                html.append("<hr>")
                i += 1
                continue
            if s.startswith(">"):
                flush()
                block = []
                while i < len(lines) and lines[i].strip().startswith(">"):
                    block.append(re.sub(r"^\s*>\s?", "", lines[i]))
                    i += 1
                html.append(f"<blockquote>{self.render(block)}</blockquote>")
                continue
            if _LIST.match(line) and not para:
                block = []
                while i < len(lines):
                    t = lines[i]
                    if _LIST.match(t) or (block and t.strip() and t[:1] in " \t" and not t.strip().startswith(":::")):
                        block.append(t)
                        i += 1
                    elif not t.strip() and i + 1 < len(lines) and _LIST.match(lines[i + 1]) and \
                            len(_LIST.match(lines[i + 1]).group(1)) > 0:
                        i += 1          # пустая строка внутри вложенного списка
                    else:
                        break
                html.append(self.lst(block))
                continue
            if para and re.match(r"^(\{изм\}\s*)?\*\*\d+(\.\d+)+\.?\*\*", s):
                flush()             # новый пункт с новой строки — новый абзац
            para.append(line)
            i += 1
        flush()
        return "\n".join(html)


def parse(text: str) -> tuple[dict, str]:
    meta = {}
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.S)
    if m:
        for line in m.group(1).splitlines():
            k, _, v = line.partition(":")
            if k.strip():
                meta[k.strip()] = v.strip().strip('"«»').strip()
        text = text[m.end():]
    return meta, text


def path_for(slug: str) -> Path | None:
    if not re.fullmatch(r"[a-z0-9-]+", slug or ""):
        return None
    p = RULES_DIR / f"{slug}.md"
    return p if p.is_file() else None


def _doc(slug: str, meta: dict, **body) -> Doc:
    return Doc(slug=slug, title=meta.get("title", slug), original=meta.get("original", ""), org=meta.get("org", ""),
               date=meta.get("date", ""), **body)


# Документов 132: при maxsize=64 каждый проход по каталогу вытеснял сам себя и разбирал все файлы заново
# (страница «Правила» 0,6–3,9 с). Держим все, с запасом.
@lru_cache(maxsize=512)
def _load(slug: str, mtime: float) -> Doc:
    meta, body = parse((RULES_DIR / f"{slug}.md").read_text(encoding="utf-8"))
    r = _Renderer(slug)
    html = r.render(body.splitlines())
    if r.notes:
        items = "".join(f'<li id="fn-{escape(k)}">{r.inline(v)}</li>' for k, v in r.notes.items())
        html += f'<ol class="rfn">{items}</ol>'
    return _doc(slug, meta, html=html, toc=r.toc, blocks=r.blocks)


def load(slug: str) -> Doc | None:
    p = path_for(slug)
    if p is None:
        return None
    return _load(slug, p.stat().st_mtime)


@lru_cache(maxsize=512)
def _head(slug: str, mtime: float) -> Doc:
    """Только шапка файла (название, организация, дата): каталогу текст не нужен, а разбор всех документов —
    2–3 с после каждого перезапуска сервера."""
    lines = []
    with (RULES_DIR / f"{slug}.md").open(encoding="utf-8") as f:
        for n, line in enumerate(f):
            lines.append(line)
            if n and line.strip() == "---":
                break
    meta, _ = parse("".join(lines))
    return _doc(slug, meta)


def catalog() -> list[tuple[str, str, list[Doc]]]:
    out = []
    for code, title, slugs in GROUPS:
        docs = [_head(s, p.stat().st_mtime) for s in slugs if (p := path_for(s))]
        if docs:
            out.append((code, title, docs))
    return out


# ─── поиск ───────────────────────────────────────────────────────────────────────────────────────────────
# Тексты всех документов для поиска лежат в общем кеше (Redis): их собирает планировщик или первый запрос,
# а три процесса сайта берут готовые. У себя в памяти процесс держит последнюю версию.
INDEX_VERSION = "1"                       # меняется вместе с разбором текста (_Renderer.blocks)
INDEX_TTL = 30 * 24 * 3600
_index: dict = {}                         # {ключ: [(slug, якорь, раздел, текст, текст для сравнения)]}


def _norm(text: str) -> str:
    return text.lower().replace("ё", "е")


def _index_key() -> str:
    """Меняется вместе с любым файлом правил. Содержимое, а не время файла: оно одинаково во всех контейнерах."""
    h = hashlib.sha1(INDEX_VERSION.encode())
    for _, _, slugs in GROUPS:
        for slug in slugs:
            p = path_for(slug)
            if p:
                h.update(f"|{slug}:".encode() + _digest(slug, p.stat().st_mtime))
    return f"rules-index:{h.hexdigest()}"


@lru_cache(maxsize=512)
def _digest(slug: str, mtime: float) -> bytes:
    return hashlib.sha1((RULES_DIR / f"{slug}.md").read_bytes()).digest()


class _TextOnly(_Renderer):
    """Разбор ради текста: рисунки не ищутся. У планировщика нет собранной статики, адрес картинки там не получить."""

    def figure(self, page: str, inner: list) -> str:
        return self.render(inner)


def _blocks(slug: str) -> list:
    _, body = parse((RULES_DIR / f"{slug}.md").read_text(encoding="utf-8"))
    r = _TextOnly(slug)
    r.render(body.splitlines())
    return r.blocks


def search_index() -> list[tuple]:
    key = _index_key()
    rows = _index.get(key)
    if rows is None:
        found = cache.get(key)
        if found is None:
            found = [(slug, anchor, section, text) for _, _, slugs in GROUPS for slug in slugs
                     if path_for(slug) for anchor, section, text in _blocks(slug)]
            cache.set(key, found, INDEX_TTL)
        rows = [(*row, _norm(row[3])) for row in found]      # второй экземпляр текста в Redis не нужен
        _index.clear()
        _index[key] = rows
    return rows


def warm() -> str:
    """Планировщик: тексты для поиска готовы до первого посетителя."""
    return f"абзацев для поиска: {len(search_index())}"


def search(query: str, limit: int = 60) -> list[dict]:
    """Поиск по всем документам: фраза целиком, без учёта регистра и ё/е."""
    q = _norm(query.strip())
    if len(q) < 3:
        return []
    docs = {d.slug: d for _, _, group in catalog() for d in group}
    hits = []
    for slug, anchor, section, text, normal in search_index():
        pos = normal.find(q)
        if pos < 0:
            continue
        start = max(0, pos - 90)
        end = min(len(text), pos + len(q) + 140)
        hits.append({"doc": docs[slug], "anchor": anchor, "section": section,
                     "before": ("…" if start else "") + text[start:pos], "match": text[pos:pos + len(q)],
                     "after": text[pos + len(q):end] + ("…" if end < len(text) else "")})
        if len(hits) >= limit:
            break
    return hits
