"""Итоговые протоколы Открытого чемпионата РБ в помещении 2026 (PDF) -> docs/sources/test_chrb_2026.json.

Запуск: python tools/parse_chrb_protocols.py <protocols.pdf>
Нужен pdftotext (режим -raw отдаёт строки таблиц целиком). Берутся спортсмены, виды, участие и результат как заявочный.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "docs/sources/test_chrb_2026.json"

REGION = r"(?:Брестская|Витебская|Гомельская|Гродненская|Минская|Могилевская|г\.Минск|Россия|Узбекистан|Казахстан)"
AFF = rf"{REGION}(?:-{REGION})?"
DOB = r"\d{2}\.\d{2}\.\d{4}"
ROW = re.compile(rf"^(?:(?P<lead>к|л|в/к)\s+)?(?:\d+\s+)?(?P<bib>\d{{1,3}})\s+(?P<name>[А-ЯЁ][А-Яа-яЁё\-' ]+?)\s+(?P<dob>{DOB})\s+(?P<aff>{AFF})\d?(?:\s+(?P<rest>.*))?$")
MARK = re.compile(r"^\d+(?:[.:]\d+)*[,.]\d+$")

EVENTS = [  # (шаблон заголовка, код дисциплины)
    (r"Эстафета 4 х 400", "relay-4x400-sh"), (r"ходьба 10 000", "walk-10km"), (r"60 метров с/б", "hurdles-60"),
    (r"^60 метров", "run-60"), (r"^200 метров", "run-200-sh"), (r"^400 метров", "run-400-sh"),
    (r"^800 метров", "run-800-sh"), (r"^1500 метров", "run-1500-sh"), (r"3000 метров с/п", "steeple-3000"),
    (r"^3000 метров", "run-3000-sh"), (r"Прыжок в длину", "long-jump"), (r"Тройной прыжок", "triple-jump"),
    (r"Толкание ядра", "shot-put"), (r"Прыжок в высоту", "high-jump"), (r"Прыжок с шестом", "pole-vault"),
]


def pdf_pages(pdf: str) -> list[list[str]]:
    text = subprocess.run(["pdftotext", "-enc", "UTF-8", "-raw", pdf, "-"], capture_output=True, check=True).stdout.decode("utf-8")
    return [[l.strip() for l in page.splitlines() if l.strip()] for page in text.split("\x0c")]


def page_event(lines: list[str]):
    for line in lines[:14]:
        m = re.search(r"(Мужчины|Женщины)", line)
        if not m:
            continue
        title = line[: m.start()].replace("Место", "").strip().rstrip(".").strip()
        for pattern, code in EVENTS:
            if re.search(pattern, title):
                return code, "M" if m.group(1) == "Мужчины" else "F"
    return None


def clean_mark(token: str) -> str:
    return token.rstrip("*")


def parse(pdf: str) -> dict:
    athletes: dict[tuple, dict] = {}

    def person(name, dob, aff, sex):
        key = (name, dob)
        a = athletes.setdefault(key, {"name": name, "dob": dob, "sex": sex, "aff": aff, "dept": "", "coach": "", "events": {}})
        return a

    for lines in pdf_pages(pdf):
        ev = page_event(lines)
        if not ev:
            continue
        code, sex = ev
        if code.startswith("relay"):
            parse_relay(lines, code, sex, person)
            continue
        for line in lines:
            m = ROW.match(line)
            if not m:
                continue
            a = person(m["name"].strip(), m["dob"], m["aff"], sex)
            rest = (m["rest"] or "").split()
            if rest and not MARK.match(rest[0]) and rest[0] not in ("DNS", "DNF", "DQ", "NM", "-") and not rest[0].isdigit():
                a["dept"] = a["dept"] or rest[0]
            part = next((t for t in rest if t in ("к", "л", "в/к")), None)
            marks = [clean_mark(t) for t in rest if MARK.match(t)]
            e = a["events"].setdefault(code, {"part": None, "seed": None})
            if m["lead"]:
                part = m["lead"]
            if part and not e["part"]:
                e["part"] = part
            if marks and not e["seed"]:
                e["seed"] = marks[0]
            if not e["part"] and any(t.isdigit() for t in rest):
                e["part"] = "к"
    return {"athletes": sorted(athletes.values(), key=lambda a: (a["aff"], a["name"]))}


def parse_relay(lines, code, sex, person):
    """Эстафета в -raw: столбцы подряд (места, номера, имена, даты), потом строка принадлежности."""
    i = 0
    while i < len(lines):
        if re.fullmatch(DOB, lines[i]):
            j = i
            while j < len(lines) and re.fullmatch(DOB, lines[j]):
                j += 1
            n = j - i
            names = lines[i - n:i]
            region = lines[j] if j < len(lines) else ""
            m = re.match(rf"^({AFF})\d?", region)
            if m and all(re.fullmatch(r"[А-ЯЁ][А-Яа-яЁё\-' ]+", x) for x in names):
                for name, dob in zip(names, lines[i:j]):
                    person(name.strip(), dob, m.group(1), sex)
            i = j
        else:
            i += 1


if __name__ == "__main__":
    data = parse(sys.argv[1])
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(data["athletes"]), "спортсменов")
