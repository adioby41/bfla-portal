"""Итоговые протоколы для публики: PDF утверждённого вида и сборник всех утверждённых видов.

Файл собирается при первом скачивании после утверждения или правки и лежит в media, пока не поменяются
результаты вида, шапка или код соревнования (source_hash). Так вкладка «Информация» показывает размер файла,
а сотня зрителей не пересобирает PDF каждый."""

import hashlib

from django.core.files.base import ContentFile

from ..models import ProtocolIssue, PublishedProtocol
from . import documents

VERSION = "rs-2026-12-10-combined"
BASE_URL = "https://portal.bfla.eu/"      # для ссылок внутри PDF; картинки и шрифты берутся с диска          # меняется вместе с шаблоном: старые файлы пересоберутся


def event_hash(event) -> str:
    competition = event.competition
    parts = [VERSION, documents.content_key(event, ProtocolIssue.Kind.RESULTS), documents.layout_key(competition),
             str(event.results_official_at), competition.file_code, competition.team_scoring,
             competition.scoring_system, competition.affiliation_mode, competition.meet_records_id]
    return hashlib.sha1(repr(parts).encode()).hexdigest()


def official_events(competition) -> list:
    """Утверждённые виды в порядке сборника (Дима, 10.12): бег, барьеры, препятствия, ходьба, эстафеты,
    прыжки, метания, многоборье; внутри — по дистанции, мужчины раньше женщин, старшие раньше младших."""
    from .result_doc import event_order_key

    events = (competition.events.select_related("discipline", "age_group", "competition")
              .filter(results_official_at__isnull=False, heats__isnull=False).distinct()
              .order_by("start_at", "lynx_number", "pk"))
    return sorted(events, key=event_order_key)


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


def event_protocol(event, base_url: str = BASE_URL) -> PublishedProtocol:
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


def collection_protocol(competition, base_url: str = BASE_URL) -> PublishedProtocol | None:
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


def collection_tile(competition) -> dict | None:
    """Плитка «Итоговые протоколы» на вкладке «Информация»: появляется, когда общий файл уже собран."""
    stored = PublishedProtocol.objects.filter(competition=competition, event__isnull=True).first()
    return {"size": size_text(stored.size)} if stored and stored.file else None


def ready_events(competition) -> set[int]:
    """Виды, у которых готов PDF: только у них в «Результатах» кнопка «Официальный протокол»."""
    return set(PublishedProtocol.objects.filter(competition=competition, event__isnull=False)
               .values_list("event_id", flat=True))


def build_competition(competition, base_url: str = BASE_URL) -> int:
    """Собрать устаревшие PDF утверждённых видов и сборник; убрать файлы видов, с которых сняли утверждение."""
    events = list(official_events(competition))
    ids = {e.pk for e in events}
    for row in PublishedProtocol.objects.filter(competition=competition, event__isnull=False).exclude(event_id__in=ids):
        row.file.delete(save=False)
        row.delete()
    stored = {p.event_id: p for p in PublishedProtocol.objects.filter(competition=competition)}
    built = 0
    for event in events:
        if not _fresh(stored.get(event.pk), event_hash(event)):
            event_protocol(event, base_url)
            built += 1
    if not events:
        if None in stored:
            stored[None].file.delete(save=False)
            stored[None].delete()
    elif not _fresh(stored.get(None), collection_hash(competition)):
        collection_protocol(competition, base_url)
        built += 1
    return built


def _build_in_background(competition_id: int) -> None:
    """Один сборщик на соревнование: если во время сборки пришли новые правки, он проходит ещё раз."""
    from django.core.cache import cache
    from django.db import close_old_connections, connection

    from apps.competitions.models import Competition

    lock, dirty = f"rs-build:{competition_id}", f"rs-build-dirty:{competition_id}"
    if not cache.add(lock, 1, 1800):
        cache.set(dirty, 1, 1800)
        return
    try:
        close_old_connections()
        while True:
            cache.delete(dirty)
            competition = Competition.objects.filter(pk=competition_id).first()
            if competition is None:
                return
            try:
                build_competition(competition)
            except Exception:  # noqa: BLE001  не собрали — соберёт планировщик через 10 минут
                import logging

                logging.getLogger(__name__).exception("Итоговые протоколы: сборка PDF")
                return
            if not cache.get(dirty):
                return
    finally:
        cache.delete(lock)
        connection.close()


def schedule(competition_id: int) -> None:
    """После утверждения, снятия или правки результатов: собрать PDF в фоне, после сохранения в базе."""
    from django.conf import settings
    from django.db import transaction

    if not getattr(settings, "PROTOCOL_PDF_BACKGROUND", True):
        return

    def start():
        import threading

        threading.Thread(target=_build_in_background, args=(competition_id,), daemon=True).start()

    transaction.on_commit(start)


def warm_recent(days: int = 14) -> str:
    """Планировщик: пересобрать устаревшие PDF видов и сборников соревнований, идущих сейчас или недавно закончившихся."""
    from datetime import timedelta

    from django.utils import timezone

    from apps.competitions.models import Competition

    from .pdf import PdfUnavailable

    since = timezone.localdate() - timedelta(days=days)
    built = 0
    from django.core.cache import cache

    for competition in Competition.objects.filter(published=True, end_date__gte=since,
                                                  events__results_official_at__isnull=False).distinct():
        lock = f"rs-build:{competition.pk}"
        if not cache.add(lock, 1, 1800):
            continue                                    # сейчас собирает фоновый сборщик после утверждения
        try:
            built += build_competition(competition)
        except PdfUnavailable:
            return "WeasyPrint недоступен"
        finally:
            cache.delete(lock)
    return f"собрано файлов: {built}"
