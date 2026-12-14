"""После выкладки: убрать из кеша только то, что зависит от кода и шаблонов (готовые страницы и сводки онлайна).

Счётчики скорости, лимиты входа, аналитика и прочее остаются: полная очистка (FLUSHALL) давала минуту медленных
страниц после каждой выкладки. Последняя готовая страница (`pc:last:…`, `results-tab:…:last`) тоже остаётся:
пока один запрос считает новую, остальные зрители получают её, а не ждут."""

from django.core.cache import cache
from django.core.management.base import BaseCommand

# что удалить; ключи «последней страницы» не трогаем
PATTERNS = ["pc:*", "results-tab:*", "liveidx:*", "leaders:*"]


def clear() -> int:
    client = cache._cache.get_client(None, write=True)
    prefix = cache.key_prefix
    removed = 0
    for pattern in PATTERNS:
        batch = []
        for key in client.scan_iter(match=f"{prefix}:*:{pattern}", count=1000):
            name = key.decode() if isinstance(key, bytes) else key
            if ":pc:last:" in name or name.endswith(":last"):
                continue
            batch.append(key)
            if len(batch) >= 500:
                removed += client.delete(*batch)
                batch = []
        if batch:
            removed += client.delete(*batch)
    return removed


class Command(BaseCommand):
    help = "Очистить кеш готовых страниц после выкладки (без FLUSHALL)"

    def handle(self, *args, **options):
        if not hasattr(cache, "_cache") or not hasattr(cache._cache, "get_client"):
            self.stdout.write("кеш не Redis: нечего чистить")
            return
        self.stdout.write(f"удалено ключей: {clear()}")
        # Вкладку «Результаты» недавних соревнований собираем сразу: иначе первый зритель после выкладки или
        # сброса кеша ждёт пересчёт ~2 с (проверка бота 14.12.2026 22:18 — 1,77 с после FLUSHALL разового скрипта).
        from apps.competitions.views import warm_results_tabs

        try:
            self.stdout.write(f"вкладка «Результаты» прогрета: {warm_results_tabs()}")
        except Exception as exc:  # noqa: BLE001 — прогрев не должен ронять выкладку
            self.stdout.write(f"прогрев вкладки «Результаты» не удался: {exc}")
