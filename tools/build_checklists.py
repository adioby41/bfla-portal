"""Чек-листы проверки портала: docs/checklists/*.md → PDF (WeasyPrint).

Формат исходника:
    # Заголовок
    > Подзаголовок
    ## Раздел
    - что сделать :: что должно получиться

Запуск: python tools/build_checklists.py  (PDF кладутся рядом с .md)
"""

import re
import sys
from html import escape
from pathlib import Path

from weasyprint import HTML

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "docs" / "checklists"

CSS = """
@page { size: A4; margin: 14mm 12mm 16mm 12mm;
        @bottom-left { content: "Портал БФЛА · проверка"; font: 8pt 'DejaVu Sans'; color: #888; }
        @bottom-right { content: "стр. " counter(page) " из " counter(pages); font: 8pt 'DejaVu Sans'; color: #888; } }
body { font-family: 'DejaVu Sans', sans-serif; font-size: 8.6pt; color: #1b1b2f; }
.head { background: #232357; color: #fff; padding: 9px 12px; border-radius: 6px; }
.head h1 { margin: 0; font-size: 13.5pt; }
.head p { margin: 3px 0 0; font-size: 8.4pt; color: #d8d8f0; }
.meta { width: 100%; border-collapse: collapse; margin: 8px 0 4px; }
.meta td { border: 1px solid #c9c9d6; padding: 5px 6px; font-size: 8pt; color: #555; width: 25%; height: 15px; vertical-align: top; }
h2 { font-size: 10.5pt; color: #232357; margin: 12px 0 4px; border-bottom: 2px solid #EDC168; padding-bottom: 2px;
     page-break-after: avoid; }
table.cl { width: 100%; border-collapse: collapse; }
table.cl th { background: #EEEEF6; color: #232357; font-size: 7.6pt; text-align: left; padding: 3px 4px;
              border: 1px solid #c9c9d6; }
table.cl td { border: 1px solid #c9c9d6; padding: 3px 4px; vertical-align: top; }
table.cl tr { page-break-inside: avoid; }
td.n { width: 7mm; color: #666; font-size: 7.6pt; }
td.do { width: 56mm; }
td.ok, td.bad { width: 9mm; text-align: center; }
td.cm { width: 28mm; }
.box { display: inline-block; width: 9px; height: 9px; border: 1.2px solid #232357; border-radius: 2px; }
.sum { margin-top: 12px; border: 1px solid #c9c9d6; border-radius: 6px; padding: 8px 10px; page-break-inside: avoid; }
.sum td { padding: 4px 8px 4px 0; font-size: 8.4pt; }
.line { display: inline-block; border-bottom: 1px solid #555; width: 48mm; }
"""


def parse(text: str):
    title, subtitle, sections = "", "", []
    for line in text.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
        elif line.startswith("> "):
            subtitle = line[2:].strip()
        elif line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif line.startswith("- ") and sections:
            do, _, expect = line[2:].partition("::")
            sections[-1][1].append((do.strip(), expect.strip()))
    return title, subtitle, sections


def render(title, subtitle, sections) -> tuple[str, int]:
    out = [f"<html><head><meta charset='utf-8'><style>{CSS}</style></head><body>",
           f"<div class='head'><h1>{escape(title)}</h1><p>{escape(subtitle)}</p></div>",
           "<table class='meta'><tr><td>Проверяющий</td><td>Дата</td><td>Учётка / роль</td>"
           "<td>Устройство и браузер</td></tr></table>"]
    total = 0
    for s_no, (name, items) in enumerate(sections, 1):
        section_no = re.match(r"^(\d+)\.", name)
        prefix = section_no.group(1) if section_no else str(s_no)
        out.append(f"<h2>{escape(name)}</h2><table class='cl'><tr><th>№</th><th>Что сделать</th>"
                   "<th>Должно быть</th><th>ОК</th><th>Ошибка</th><th>Комментарий</th></tr>")
        for i, (do, expect) in enumerate(items, 1):
            total += 1
            out.append(f"<tr><td class='n'>{prefix}.{i}</td><td class='do'>{escape(do)}</td>"
                       f"<td>{escape(expect)}</td><td class='ok'><span class='box'></span></td>"
                       f"<td class='bad'><span class='box'></span></td><td class='cm'></td></tr>")
        out.append("</table>")
    out.append("<div class='sum'><b>Итог</b><table><tr>"
               f"<td>Пунктов: <b>{total}</b></td><td>ОК: <span class='line' style='width:20mm'></span></td>"
               "<td>Ошибок: <span class='line' style='width:20mm'></span></td></tr>"
               "<tr><td colspan='3'>Проверку провёл: <span class='line'></span> &nbsp; подпись "
               "<span class='line' style='width:30mm'></span></td></tr></table></div>")
    out.append("</body></html>")
    return "".join(out), total


def main(names=None):
    files = sorted(SRC.glob("*.md"))
    for md in files:
        if names and md.stem not in names:
            continue
        html, total = render(*parse(md.read_text(encoding="utf-8")))
        pdf = md.with_suffix(".pdf")
        HTML(string=html, base_url=str(SRC)).write_pdf(pdf)
        print(f"{pdf.name}: пунктов {total}")


if __name__ == "__main__":
    main(sys.argv[1:])
