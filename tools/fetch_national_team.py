"""Сбор PB и SB национальной команды: список с bfla.eu/national-team, затем профиль World Athletics каждого.

Запуск: python tools/fetch_national_team.py
Результат: docs/sources/national_team_wa.json (имя, дата рождения, ссылка WA, PB, SB).
Читаются только страницы спортсменов из списка (около 70), с паузой между запросами.
Дальше: python manage.py import_wa_bests docs/sources/national_team_wa.json (без --apply только отчёт)."""

import html
import json
import re
import time
import urllib.request
from pathlib import Path

BASE = "https://bfla.eu"
TARGET = Path(__file__).resolve().parent.parent / "docs" / "sources" / "national_team_wa.json"
SECTIONS = ["Jumps", "metania", "mnogobore", "sportivnaa-hodba", "sprint-barery", "vynoslivost"]
PAUSE = 10.0
HEADERS = {"User-Agent": "Mozilla/5.0 (BFLA portal; data sync by the federation)"}


def get(url: str) -> str:
    time.sleep(PAUSE)
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=40) as response:
        return response.read().decode("utf-8", errors="replace")


def text_of(page: str) -> str:
    body = re.sub(r"<script.*?</script>|<style.*?</style>", "", page, flags=re.S)
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))).strip()


def team_ids() -> list[int]:
    ids = set()
    for section in SECTIONS:
        ids |= {int(i) for i in re.findall(r"/athlete/view/(\d+)", get(f"{BASE}/national-team/{section}"))}
    return sorted(ids)


def bfla_athlete(athlete_id: int) -> dict:
    page = get(f"{BASE}/athlete/view/{athlete_id}")
    heading = re.search(r"Главная / Спортсмены / (.+?) \1 (\d\d\.\d\d\.\d{4})", text_of(page))
    wa = re.search(r'href="(https://worldathletics\.org/athletes/[^"]+)"', page)
    return {"bfla_id": athlete_id, "name": heading.group(1) if heading else "",
            "birth_date": heading.group(2) if heading else "", "wa_url": wa.group(1) if wa else ""}


def wa_profile(url: str) -> dict:
    page = get(url)
    data = json.loads(re.search(r'__NEXT_DATA__[^>]*>(.*?)</script>', page, re.S).group(1))
    state = data["props"]["apolloState"]["data"]
    slug_id = url.rstrip("/").rsplit("-", 1)[-1]
    competitor = state.get(f"singleCompetitor:{slug_id}")
    if not competitor:
        return {}
    basic = competitor["basicData"]

    def results(block):
        return [{"discipline": r["discipline"], "mark": r["mark"], "wind": r.get("wind"), "date": r["date"],
                 "venue": r.get("venue") or "", "competition": r.get("competition") or "",
                 "indoor": bool(r.get("indoor")), "not_legal": bool(r.get("notLegal"))}
                for r in (block or {}).get("results", [])]

    return {"wa_family": basic.get("familyName"), "wa_given": basic.get("givenName"),
            "wa_birth": basic.get("birthDate"), "wa_country": basic.get("countryCode"),
            "pb": results(competitor.get("personalBests")),
            "sb": results(competitor.get("seasonsBests")),
            "sb_season": ((competitor.get("seasonsBests") or {}).get("parameters") or {}).get("seasonsBestsSeason")}


def main():
    """Повторный запуск дозагружает только спортсменов с ошибкой, уже собранные не трогает."""
    done = {r["bfla_id"]: r for r in json.loads(TARGET.read_text(encoding="utf-8"))} if TARGET.exists() else {}
    ids = team_ids() if not done else sorted(done)
    print("спортсменов в списке:", len(ids))
    out = []
    failures = 0
    for n, athlete_id in enumerate(ids, 1):
        row = done.get(athlete_id)
        if row is None:
            row = bfla_athlete(athlete_id)
        if row["wa_url"] and (row.get("error") or "pb" not in row):
            row.pop("error", None)
            try:
                row.update(wa_profile(row["wa_url"]))
            except Exception as exc:  # одна страница не должна ронять весь сбор
                row["error"] = str(exc)
                failures += 1
            else:
                failures = 0
        out.append(row)
        print(n, row["name"], row["birth_date"], "PB", len(row.get("pb", [])), "SB", len(row.get("sb", [])),
              row.get("error", ""), flush=True)
        TARGET.write_text(json.dumps(out + [done[i] for i in ids[n:] if i in done], ensure_ascii=False, indent=1),
                          encoding="utf-8")
        if failures >= 3:  # сайт снова отдаёт пустые страницы: не давим, остановка
            print("три пустых ответа подряд, остановка")
            break
    print("готово:", TARGET)


if __name__ == "__main__":
    main()
