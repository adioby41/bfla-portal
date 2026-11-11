"""Версия сайта для подвала: короткий коммит и время последнего изменения.

Файл VERSION пишет deploy/update.sh перед сборкой образа (в образе нет .git).
"""

from datetime import datetime
from pathlib import Path


def parse_version(text: str) -> dict | None:
    """«39bb890|2026-11-11T08:40:12+03:00» -> {"commit": ..., "updated_at": datetime}. Мусор даёт None."""
    commit, _, stamp = text.strip().partition("|")
    if not commit or not stamp:
        return None
    try:
        updated_at = datetime.fromisoformat(stamp.strip())
    except ValueError:
        return None
    if updated_at.tzinfo is None:
        return None
    return {"commit": commit.strip()[:12], "updated_at": updated_at}


def read_version(base_dir: Path) -> dict | None:
    try:
        return parse_version((base_dir / "VERSION").read_text(encoding="utf-8"))
    except OSError:
        return None
