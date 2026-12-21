# Рождественские старты (№27), 21.12.2026: в базе нет части попыток FieldLynx (длина Ж, 3-я попытка у Козловской
# и других), хотя в сыром потоке сектора они есть. Перечитываем сырые файлы секторов за день и дописываем
# недостающие попытки (последний пакет по ключу). Существующие попытки не трогаем.
from pathlib import Path

from django.conf import settings
from django.db import transaction

from apps.competitions.models import Competition
from apps.lynx.models import LiveAttempt
from apps.lynx.services import field_stream as fs

DRY = True
c = Competition.objects.get(pk=27)
d = Path(settings.LYNX_LOG_DIR) / "ingest" / "2026-12-21"
last: dict[tuple, fs.FieldRow] = {}
for f in sorted(d.glob("c27-field[0-9]*.raw")):
    dec = fs.StreamDecoder()
    rows = [fs.parse_frame(fr) for fr in dec.feed(f.read_bytes())]
    n = 0
    for row in rows:
        if not isinstance(row, fs.FieldRow) or row.event_no is None or row.bib is None or row.called:
            continue
        ev = c.events.filter(lynx_number=row.event_no).select_related("discipline").first()
        if ev is not None and ev.discipline.group == "jump_v":
            height, cell = fs.split_height(row.mark)
            if height is None or not cell:
                continue
            key = (row.event_no, row.round or 1, row.bib, 0, height)
        else:
            if row.attempt is None:
                continue
            key = (row.event_no, row.round or 1, row.bib, row.attempt, 0)
        last[key] = row
        n += 1
    print("ФАЙЛ", f.name, "попыток в потоке", n)
have = {(a.event_no, a.round, a.bib, a.attempt, a.height): a
        for a in LiveAttempt.objects.filter(competition=c)}
missing = [k for k in last if k not in {(e, r, b, a, h if h else 0) for (e, r, b, a, h) in have}]
from decimal import Decimal
have_keys = {(e, r, b, a, Decimal(h)) for (e, r, b, a, h) in have}
missing = [k for k in last if (k[0], k[1], k[2], k[3], Decimal(k[4])) not in have_keys]
print("в потоке ключей", len(last), "в базе", len(have), "не хватает", len(missing))
with transaction.atomic():
    for k in sorted(missing):
        row = last[k]
        ev = c.events.filter(lynx_number=row.event_no).first()
        fields = dict(competition=c, event=ev, event_no=k[0], round=k[1], bib=k[2], attempt=k[3], height=k[4],
                      name=row.name, team=row.team, place=row.place)
        if k[3] == 0 and k[4]:
            fields["cell"] = fs.split_height(row.mark)[1]
        else:
            value, kind = fs.horizontal_mark(row.mark)
            fields.update(mark=value, kind=kind, wind=fs.parse_wind(row.wind))
        print("ДОПИСАТЬ", k, row.name, row.mark, row.wind)
        LiveAttempt.objects.create(**fields)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
if not DRY:
    from apps.lynx.services import push
    for e in sorted({k[0] for k in missing}):
        push.notify(c.pk, {"t": "tables"}, event_no=e)
