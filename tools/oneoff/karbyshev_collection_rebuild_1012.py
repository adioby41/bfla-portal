"""10.12.2026, Дима: убрать с сайта старый общий протокол (сборник) Карбышева и собрать новый.
Удаляет PublishedProtocol сборника (event пуст) соревнования «Карбышев…». Если на сервере уже новый шаблон
(published.VERSION == NEW), сразу собирает сборник и PDF видов заново и печатает время и размер."""

DRY = True

import time

from django.db import transaction
from django.utils import timezone

from apps.competitions.models import Competition
from apps.protocols.models import PublishedProtocol
from apps.protocols.services import published

NEW = "rs-2026-12-10c"

comps = list(Competition.objects.filter(name__icontains="Карбышев").order_by("-start_date"))
print("соревнования:", [(c.pk, c.name, str(c.start_date)) for c in comps])
print("версия шаблона на сервере:", published.VERSION)
for comp in comps[:1]:
    rows = PublishedProtocol.objects.filter(competition=comp, event__isnull=True)
    print("сборников:", rows.count(), [(r.name, r.size) for r in rows])
    if not DRY:
        for r in rows:
            if r.file:
                r.file.delete(save=False)
            r.delete()
        print("сборник удалён", timezone.localtime().strftime("%H:%M:%S"))
        if published.VERSION == NEW:
            t = time.monotonic()
            built = published.build_competition(comp)
            row = PublishedProtocol.objects.filter(competition=comp, event__isnull=True).first()
            print("собрано файлов:", built, "за", round(time.monotonic() - t), "с;",
                  "сборник:", row and (row.name, published.size_text(row.size)),
                  "готов в", timezone.localtime().strftime("%H:%M:%S"))
    else:
        with transaction.atomic():
            pass
