"""Профиль спортсмена с публичной страницы World Athletics в JSON (для manage.py import_wa_profile).

Запуск: python tools/fetch_wa_profile.py <ссылка на профиль WA> <файл.json>
Берётся одна страница: достижения, ЛР, прогрессия СБ по сезонам, результаты последнего сезона.
Результаты прошлых сезонов страница подгружает в браузере через внутренний интерфейс WA — их не берём."""

import json
import re
import sys
import urllib.request

HEADERS = {"User-Agent": "Mozilla/5.0 (BFLA portal; data sync by the federation)"}


def fetch(url: str) -> dict:
    page = urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60).read().decode("utf-8", "replace")
    state = json.loads(re.search(r'__NEXT_DATA__[^>]*>(.*?)</script>', page, re.S).group(1))["props"]["apolloState"]["data"]
    athlete_id = url.rstrip("/").rsplit("-", 1)[-1]
    c = state[f"singleCompetitor:{athlete_id}"]
    years = c["resultsByYear"]
    return {"id": athlete_id, "url": url, "basic": c["basicData"], "honours": c["honours"], "pb": c["personalBests"],
            "progression": c["progressionOfSeasonsBests"],
            "years": {str(years["parameters"]["resultsByYear"]): years["resultsByEvent"]}}


if __name__ == "__main__":
    json.dump(fetch(sys.argv[1]), open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False)
