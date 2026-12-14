"""Только чтение: медленные страницы за 7 дней (часовые счётчики) и размер PDF протоколов (Карбышев и всего)."""
DRY = True
import os
from django.conf import settings
from django.db.models import Count, Sum
from apps.analytics import speed
from apps.protocols.models import PublishedProtocol

hour = int(speed.now() // 3600)
stats = speed.merge(speed.store().hashes_get([f"h:{h}" for h in range(hour - 7 * 24, hour + 1)]))
tot = sum(s.ms for s in stats.values()) or 1
print("WEEK requests", sum(s.n for s in stats.values()), "errors", sum(s.errors for s in stats.values()))
rows = [(g, s) for g, s in stats.items() if s.n >= 3]
print("== по p95 (медленнее всего)")
for g, s in sorted(rows, key=lambda kv: -(kv[1].p95 or 0))[:25]:
    print(f"P95 {speed.label_of(g)} [{g}] n={s.n} avg={round(s.avg or 0)} p95={round(s.p95 or 0)} share={round(100*s.ms/tot,1)}% err={s.errors}")
print("== по общему времени сервера")
for g, s in sorted(rows, key=lambda kv: -kv[1].ms)[:12]:
    print(f"TOT {speed.label_of(g)} [{g}] n={s.n} avg={round(s.avg or 0)} p95={round(s.p95 or 0)} share={round(100*s.ms/tot,1)}%")
for row in (PublishedProtocol.objects.filter(competition_id=6).values("kind")
            .annotate(n=Count("id"), mb=Sum("size"))):
    print("KARB", row["kind"], row["n"], "файлов", round((row["mb"] or 0) / 1e6, 1), "МБ")
for row in PublishedProtocol.objects.filter(competition_id=6, event__isnull=True).values("kind", "name", "size"):
    print("KARB сборник", row)
agg = PublishedProtocol.objects.aggregate(n=Count("id"), b=Sum("size"))
print("ALL published", agg["n"], round((agg["b"] or 0) / 1e6, 1), "МБ")
def du(p):
    t = 0
    for root, _, files in os.walk(p):
        for f in files:
            try: t += os.path.getsize(os.path.join(root, f))
            except OSError: pass
    return round(t / 1e6, 1)
media = settings.MEDIA_ROOT
for d in sorted(os.listdir(media)):
    print("MEDIA", d, du(os.path.join(media, d)), "МБ")
