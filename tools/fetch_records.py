"""Рекорды Республики Беларусь с bfla.eu/record в docs/sources/records_bfla.json.

Запуск: python tools/fetch_records.py
Категории: 1 рекорды РБ, 2 высшие национальные достижения, 3 ВНД U23, 4 ВНД U20, 5 ВНД U18.
Пол: male, female, mix. Таблица постраничная: страницы читаются, пока в них есть строки.
Читаются только эти страницы (около 60), с паузой между запросами.
Дальше: python manage.py import_records docs/sources/records_bfla.json"""

import html
import json
import re
import time
import urllib.request
from pathlib import Path

BASE = "https://bfla.eu"
TARGET = Path(__file__).resolve().parent.parent / "docs" / "sources" / "records_bfla.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (BFLA portal; data sync by the federation)"}
PAUSE = 2.0
CATEGORIES = {1: "RB", 2: "VND", 3: "U23", 4: "U20", 5: "U18"}
SEXES = {"male": "M", "female": "F", "mix": "X"}


def get(url: str) -> str:
    time.sleep(PAUSE)
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=40) as response:
        return response.read().decode("utf-8", errors="replace")


def rows_of(page: str) -> list[list[str]]:
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
                 for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
        if cells and cells[0] != "Дисциплина":
            rows.append(cells)
    return rows


def main():
    out = []
    for category, code in CATEGORIES.items():
        for sex_path, sex in SEXES.items():
            seen = set()
            for page_no in range(1, 30):
                url = f"{BASE}/record/{page_no}/{sex_path}/all/{category}"
                try:
                    rows = rows_of(get(url))
                except Exception as exc:  # страница без данных или сбой: переходим к следующей группе
                    print(url, "ошибка", exc)
                    break
                new = [r for r in rows if tuple(r) not in seen]
                if not new:
                    break
                seen.update(tuple(r) for r in new)
                for r in new:
                    r = (r + [""] * 5)[:5]
                    out.append({"category": code, "sex": sex, "discipline": r[0], "result": r[1], "athletes": r[2],
                                "date": r[3], "place": r[4]})
            print(code, sex, len(seen), flush=True)
    TARGET.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("готово:", len(out), TARGET)


if __name__ == "__main__":
    main()
