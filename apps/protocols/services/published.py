"""Итоговые протоколы для публики: PDF утверждённого вида и сборник всех утверждённых видов.

Файл собирается при первом скачивании после утверждения или правки и лежит в media, пока не поменяются
результаты вида, шапка или код соревнования (source_hash). Так вкладка «Информация» показывает размер файла,
а сотня зрителей не пересобирает PDF каждый."""

import hashlib

from django.core.files.base import ContentFile

from ..models import ProtocolIssue, PublishedProtocol
from . import documents

VERSION = "rs-2026-12-09"          # меняется вместе с шаблоном: старые файлы пересоберутся


def event_hash(event) -> str:
    competition = event.competition
    parts = [VERSION, documents.content_key(event, ProtocolIssue.Kind.RESULTS), documents.layout_key(competition),
             str(event.results_official_at), competition.file_code, competition.team_scoring,
             competition.scoring_system, competition.affiliation_mode, competition.meet_records_id]
    return hashlib.sha1(repr(parts).encode()).hexdigest()


def official_events(competition):
    return (competition.events.select_related("discipline", "age_group", "competition")
            .filter(results_official_at__isnull=False, heats__isnull=False).distinct()
            .order_by("start_at", "lynx_number", "pk"))


def collection_hash(competition) -> str:
    return hashlib.sha1("|".join(event_hash(e) for e in official_events(competition)).encode()).hexdigest()


def _store(competition, event, name: str, source: str, content: bytes) -> PublishedProtocol:
    row = PublishedProtocol.objects.filter(competition=competition, event=event).first()
    if row is None:
        row = PublishedProtocol(competition=competition, event=event)
    elif row.file:
        row.file.delete(save=False)
    row.name, row.size, row.source_hash = name, len(content), source
    row.file.save(name, ContentFile(content), save=False)
    row.save()
    return row


def _fresh(row, source: str) -> bool:
    if row is None or row.source_hash != source or not row.file:
        return False
    try:
        return row.file.storage.exists(row.file.name)
    except Exception:  # noqa: BLE001
        return False


def event_protocol(event, base_url: str) -> PublishedProtocol:
    from apps.protocols import views

    from . import result_doc

    source = event_hash(event)
    row = PublishedProtocol.objects.filter(competition=event.competition, event=event).first()
    if _fresh(row, source):
        return row
    competition = event.competition
    blocks = [views._event_block(event)]
    views._pdf_context(blocks, competition, ProtocolIssue.Kind.RESULTS, None)
    content = views.render_results(competition, blocks, base_url)
    return _store(competition, event, result_doc.event_file_name(competition, blocks[0]["doc"]["name"]), source, content)


def collection_protocol(competition, base_url: str) -> PublishedProtocol | None:
    from apps.protocols import views

    from . import result_doc

    events = list(official_events(competition))
    if not events:
        return None
    source = collection_hash(competition)
    row = PublishedProtocol.objects.filter(competition=competition, event__isnull=True).first()
    if _fresh(row, source):
        return row
    blocks = [views._event_block(e) for e in events]
    views._pdf_context(blocks, competition, ProtocolIssue.Kind.RESULTS, None)
    content = views.render_results(competition, blocks, base_url, collection=True)
    name = result_doc.collection_file_name(competition, ProtocolIssue.Kind.RESULTS)
    return _store(competition, None, name, source, content)


def size_text(size: int) -> str:
    """«PDF, 107 KB» как в списке документов."""
    if not size:
        return "PDF"
    if size >= 1024 * 1024:
        return f"PDF, {size / 1024 / 1024:.1f} MB".replace(".", ",")
    return f"PDF, {max(1, round(size / 1024))} KB"


def info_list(competition) -> list[dict]:
    """Список «Итоговые протоколы» на вкладке «Информация»: сборник и каждый утверждённый вид."""
    events = list(official_events(competition))
    if not events:
        return []
    stored = {p.event_id: p for p in PublishedProtocol.objects.filter(competition=competition)}
    out = [{"title": "Итоговые протоколы · все виды", "event": None,
            "size": size_text(stored[None].size) if None in stored else "PDF"}]
    for e in events:
        p = stored.get(e.pk)
        out.append({"title": f"Итоговый протокол · {e.short_label}", "event": e,
                    "size": size_text(p.size) if p else "PDF"})
    return out


def warm_recent(days: int = 3, base_url: str = "https://portal.bfla.eu/") -> str:
    """Планировщик: пересобрать устаревшие PDF видов и сборников соревнований, идущих сейчас или недавно закончившихся."""
    from datetime import timedelta

    from django.utils import timezone

    from apps.competitions.models import Competition

    from .pdf import PdfUnavailable

    since = timezone.localdate() - timedelta(days=days)
    built = 0
    for competition in Competition.objects.filter(published=True, end_date__gte=since,
                                                  events__results_official_at__isnull=False).distinct():
        stored = {p.event_id: p for p in PublishedProtocol.objects.filter(competition=competition)}
        try:
            for event in official_events(competition):
                if not _fresh(stored.get(event.pk), event_hash(event)):
                    event_protocol(event, base_url)
                    built += 1
            if not _fresh(stored.get(None), collection_hash(competition)):
                collection_protocol(competition, base_url)
                built += 1
        except PdfUnavailable:
            return "WeasyPrint недоступен"
    return f"собрано файлов: {built}"
