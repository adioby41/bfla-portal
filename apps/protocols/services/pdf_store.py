"""Готовые PDF судейских документов (технический протокол, бланки судей) на диске.

WeasyPrint — самая дорогая часть: технический протокол соревнования собирался ~73 с, бланки ~11 с.
HTML же рендерится за миллисекунды, поэтому ключ файла — хеш самого HTML: любая правка данных, шаблона или
шапки даёт новый HTML и новый файл, а одинаковый HTML отдаётся с диска. Части сборника хранятся по одной,
поэтому после правки одного вида пересобирается только он.

Файлы соревнования хранятся, пока не прошла неделя после старта (решение Димы 14.12.2026), потом удаляются;
после этого документ собирается по запросу и на диске не остаётся.
"""

import hashlib
from datetime import timedelta

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.http import Http404
from django.utils import timezone

from .pdf import PdfUnavailable

ROOT = "protocols/judges"
KEEP_DAYS = 7
VERSION = "1"


def keeps(competition) -> bool:
    start = getattr(competition, "start_date", None)
    return bool(start) and start >= timezone.localdate() - timedelta(days=KEEP_DAYS)


def _name(competition, key: str) -> str:
    return f"{ROOT}/{competition.pk}/{key}.pdf"


def key_of(*parts: str) -> str:
    return hashlib.sha1("\x00".join((VERSION,) + parts).encode()).hexdigest()


def get(competition, key: str) -> bytes | None:
    if not keeps(competition):
        return None
    name = _name(competition, key)
    try:
        if default_storage.exists(name):
            with default_storage.open(name, "rb") as f:
                return f.read()
    except OSError:
        return None
    return None


def put(competition, key: str, content: bytes) -> None:
    if not keeps(competition):
        return
    name = _name(competition, key)
    try:
        if not default_storage.exists(name):
            default_storage.save(name, ContentFile(content))
    except OSError:  # не сохранили — соберём в следующий раз
        pass


def cached(competition, template: str, context: dict, base_url: str | None, render, volatile: tuple = ()
           ) -> tuple[str, bytes]:
    """PDF шаблона: с диска, если такой же HTML уже собирали, иначе render(template, context, base_url=...).
    volatile — строки, которые не должны менять ключ (время формирования бланков). Возвращает (ключ, PDF)."""
    from django.template.loader import render_to_string

    src = render_to_string(template, context)
    for v in volatile:
        if v:
            src = src.replace(v, "")
    key = key_of(src)                     # адрес сайта в ключ не входит: картинки и шрифты берутся с диска
    content = get(competition, key)
    if content is None:
        content = render(template, context, base_url=base_url)
        put(competition, key, content)
    return key, content


def purge(today=None) -> int:
    """Удалить файлы соревнований, у которых со старта прошло больше недели (и удалённых соревнований)."""
    from apps.competitions.models import Competition

    try:
        dirs, _ = default_storage.listdir(ROOT)
    except (FileNotFoundError, OSError):
        return 0
    ids = [int(d) for d in dirs if d.isdecimal()]
    alive = {c.pk: c for c in Competition.objects.filter(pk__in=ids)}
    removed = 0
    for pk in ids:
        competition = alive.get(pk)
        if competition is not None and keeps(competition):
            continue
        _, files = default_storage.listdir(f"{ROOT}/{pk}")
        for f in files:
            default_storage.delete(f"{ROOT}/{pk}/{f}")
            removed += 1
    return removed


WARM_AHEAD_DAYS = 14


def warm(today=None) -> str:
    """Планировщик: удалить старое и заготовить техпротокол и бланки (всё соревнование и по дням) для идущих и
    ближайших соревнований. Пересобираются только изменившиеся части: неизменный HTML берётся с диска."""
    from apps.competitions.models import Competition
    from apps.protocols import views

    today = today or timezone.localdate()
    removed = purge(today)
    built = 0
    competitions = Competition.objects.filter(start_date__lte=today + timedelta(days=WARM_AHEAD_DAYS),
                                              end_date__gte=today, events__heats__isnull=False).distinct()
    try:
        for competition in competitions:
            days = sorted({timezone.localtime(e.start_at).date().isoformat()
                           for e in competition.events.filter(heats__isnull=False, start_at__isnull=False)})
            for day in [""] + (days if len(days) > 1 else []):
                if views.tech_content(competition, day):
                    built += 1
                try:
                    views.judge_forms_content(competition, day)
                    built += 1
                except Http404:                       # у дня нет бланков
                    pass
    except PdfUnavailable:
        return f"удалено {removed}; WeasyPrint недоступен"
    return f"удалено файлов: {removed}, готово документов: {built}"
