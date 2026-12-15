# Белорусы из российских протоколов (тред «Внести белорусов из российских протоколов», 15.12.2026):
# МС «Матч команд СШОР регионов РФ» 15-17.12.2023, «Кубок ГБУ ДО МГФСО» 8-10.12.2023, «На призы олимпийцев ЦСКА» 20-22.12.2024,
# «Звёзды студенческого спорта» 12-15.12.2025, «Матчевая встреча» 05-07.02.2026 (Москва, манеж).
# Записи переписаны вручную со сканов (OCR + сверка глазами), только спортсмены Республики Беларусь (у студентов — вузы РБ).
# Спортсмены только привязываются к существующим карточкам (новые не создаются), без привязки по году рождения («в России» в имени файла).
import base64, gzip, json
from collections import Counter, defaultdict
from datetime import timedelta

from django.db import transaction

from apps.athletes.models import Athlete, ArchiveCompetition, ProtocolResult
from apps.athletes.services import protocol_results as pr
from apps.athletes.services.wa_points import best_points

DRY = True

DATA = """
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
"""
recs = [json.loads(l) for l in gzip.decompress(base64.b64decode("".join(DATA.split()))).decode().splitlines() if l.strip()]
print("записей:", len(recs), dict(Counter(r["file"] for r in recs)))

NORES = ("DNS", "DNF", "NM", "DQ")
if ProtocolResult.objects.filter(result__in=NORES).count() == 0:
    recs = [r for r in recs if r["result"] not in NORES]
    print("без результата не грузим; осталось", len(recs))

# Опечатки/другое написание в протоколе -> карточка (заполняется после пробного прогона)
ALIAS = {
    # в протоколе другая дата рождения (фамилия редкая, карточка одна; у Варюхи в карточке 17.02.2008 — как у Оскирко)
    ("Артеменко", "Дарья", "2011-11-01"): 18365, ("Варюха", "Максим", "2008-07-06"): 361,
    ("Воинков", "Антон", "2011-08-09"): 27338, ("Дударенок", "Александра", "2009-04-08"): 17742,
    ("Кривоченко", "Михаил", "2011-02-15"): 14373, ("Крупейченко", "Анна", "2012-05-11"): 27173,
    ("Макуцевич", "Арсений", "2011-03-09"): 26985, ("Пинчук", "Артём", "2006-01-26"): 321,
    ("Харченко", "Софья", "2009-08-28"): 19586,
    # другое написание фамилии при той же дате
    ("Деницич", "Ксения", "2011-03-27"): 15653, ("Клочка", "Милана", "2008-07-09"): 52843,
    ("Ком-Кристал", "Шаннон", "2008-11-03"): 19170, ("Шингерей", "Анна", "2012-08-29"): 52819,
}

def norm(s):
    return (s or "").lower().replace("ё", "е").strip()

people = defaultdict(list); by_last_dob = defaultdict(list); by_first_dob = defaultdict(list); by_dob = defaultdict(list)
for a in Athlete.objects.exclude(status=Athlete.Status.GUEST).only("pk", "last_name", "first_name", "birth_date", "sex", "former_names", "status"):
    names = {norm(a.last_name)} | {norm(n) for n in (a.former_names or "").split(",") if n.strip()}
    for n in names:
        people[(n, norm(a.first_name))].append(a)
        by_last_dob[(n, a.birth_date.isoformat())].append(a)
    by_first_dob[(norm(a.first_name), a.birth_date.isoformat())].append(a)
    by_dob[a.birth_date.isoformat()].append(a)
guests = defaultdict(list)
for a in Athlete.objects.filter(status=Athlete.Status.GUEST).only("pk", "last_name", "first_name", "birth_date"):
    guests[(norm(a.last_name), norm(a.first_name))].append(a)

def show(a):
    return f"#{a.pk} {a.last_name} {a.first_name} {a.birth_date:%d.%m.%Y} {a.sex}"

cards = Athlete.objects.in_bulk(set(ALIAS.values()))
for r in recs:
    pk = ALIAS.get((r["last"], r["first"], r["dob"]))
    if pk:
        a = cards[pk]
        print("ПСЕВДОНИМ", r["last"], r["first"], r["dob"], "->", show(a))
        r["last"], r["first"], r["dob"] = a.last_name, a.first_name, a.birth_date.isoformat()

seen = {}
for r in recs:
    seen.setdefault((r["last"], r["first"], r["dob"], r["sex"]), []).append(r)
missing = 0
for (last, first, dob, sex), rows in sorted(seen.items()):
    same = [a for a in people[(norm(last), norm(first))] if a.birth_date.isoformat() == dob]
    if len(same) == 1:
        if same[0].sex != sex:
            print("ПОЛ НЕ СОВПАЛ", show(same[0]), sex)
        continue
    missing += 1
    hint = []
    if len(same) > 1:
        hint.append("несколько: " + ", ".join(show(a) for a in same))
    hint += ["другая дата: " + show(a) for a in people[(norm(last), norm(first))]]
    hint += ["другое имя: " + show(a) for a in by_last_dob[(norm(last), dob)] if norm(a.first_name) != norm(first)]
    hint += ["другая фамилия: " + show(a) for a in by_first_dob[(norm(first), dob)] if norm(a.last_name) != norm(last)]
    hint += ["гость: " + show(a) for a in guests[(norm(last), norm(first))]]
    if not hint:
        hint += ["та же дата: " + show(a) for a in by_dob[dob] if norm(a.last_name)[:3] == norm(last)[:3]]
    files = sorted({x["file"][6:30] for x in rows})
    print(f"НЕТ | {last} {first} | {dob} | {sex} | {'; '.join(files)} | {' / '.join(hint) or '-'}")
print(f"\nспортсменов: {len(seen)}, не найдено однозначно: {missing}")

# что уже есть в базе по этим стартам (старые загрузки)
for f, d1, d2 in (("matchevaya", "2026-02-04", "2026-02-08"), ("mgfso", "2023-12-07", "2023-12-11"), ("sshor", "2023-12-14", "2023-12-18"),
                  ("cska", "2024-12-19", "2024-12-23"), ("zss", "2025-12-11", "2025-12-16")):
    for x in ProtocolResult.objects.filter(source__icontains=f).select_related("athlete", "discipline", "archive_competition"):
        print("УЖЕ В БАЗЕ", x.pk, x.source, x.competition[:40], x.date, x.athlete.last_name, x.athlete.first_name, x.discipline.code, x.result, x.round, x.place, "архив", x.archive_competition_id)
ids_all = {a.pk for k in seen for a in people[(norm(k[0]), norm(k[1]))] if a.birth_date.isoformat() == k[2]}
for x in ProtocolResult.objects.filter(athlete_id__in=ids_all).filter(
        date__in=[r["date"] for r in recs]).exclude(source__in={r["file"] for r in recs}).select_related("athlete", "discipline"):
    print("ТОТ ЖЕ ДЕНЬ, ДРУГОЙ ИСТОЧНИК", x.pk, x.source[:60], x.date, x.athlete.last_name, x.discipline.code, x.result)

OLD_MATCH = "2026__январь__matchevaya-vstrecha-07.02.2026-itogovyii.pdf"
NAMES = {
    "Всероссийские соревнования «Матч команд СШОР регионов Российской Федерации» (юноши и девушки до 14 и 16 лет)": "other",
    "Всероссийские соревнования «Кубок ГБУ ДО МГФСО» (юноши и девушки до 16 лет)": "other",
    "Международные соревнования по лёгкой атлетике «На призы олимпийцев ЦСКА» (юноши и девушки до 16 и 18 лет)": "intl",
    "Всероссийские открытые соревнования среди студентов по лёгкой атлетике в помещении «Звёзды студенческого спорта»": "other",
    "Международные соревнования «Матчевая встреча» Россия – Беларусь (юноши и девушки до 16 лет)": "intl",
}

with transaction.atomic():
    old = ProtocolResult.objects.filter(source=OLD_MATCH)
    old_arch = set(old.values_list("archive_competition_id", flat=True)) - {None}
    print("\nстарые строки матча 2026 (неполная загрузка, будут заменены):", old.count(), "архив:", old_arch)
    old.delete()
    for pk in old_arch:
        if not ProtocolResult.objects.filter(archive_competition_id=pk).exists():
            print("  удалена пустая запись справочника", pk, ArchiveCompetition.objects.filter(pk=pk).values_list("name", flat=True).first())
            ArchiveCompetition.objects.filter(pk=pk).delete()
    before = ProtocolResult.objects.count()
    stats = pr.load(recs, dry_run=False)
    print("загрузка:", dict(stats))
    files = sorted({r["file"] for r in recs})
    qs = ProtocolResult.objects.filter(source__in=files)
    print("добавлено строк:", ProtocolResult.objects.count() - before)
    for f in files:
        print("  ", qs.filter(source=f).count(), "из", sum(1 for r in recs if r["file"] == f), f)
    loaded = {(r.athlete_id, r.discipline.code, r.result) for r in qs.select_related("discipline")}
    for r in recs:
        same = [a for a in people[(norm(r["last"]), norm(r["first"]))] if a.birth_date.isoformat() == r["dob"]]
        if len(same) == 1 and not any(k[0] == same[0].pk and k[2] == r["result"] for k in loaded):
            print("НЕ ВЗЯТО", show(same[0]), r["code"], r["result"], r["round"], r["date"], r["file"][6:30])
    ids = set(qs.values_list("athlete_id", flat=True))
    print("ЛР/СБ:", dict(pr.rebuild_bests(athlete_ids=ids)))
    for name, level in NAMES.items():
        rows = list(qs.filter(competition=name).select_related("discipline", "athlete"))
        if not rows:
            continue
        d1, d2 = min(r.date for r in rows), max(r.date for r in rows)
        clash = ArchiveCompetition.objects.filter(name=name, start_date__lte=d2 + timedelta(days=1), end_date__gte=d1 - timedelta(days=1))
        if clash.exists():
            raise SystemExit(f"уже есть в справочнике: {list(clash)}")
        pts = sorted((p for p in (best_points(r, r.athlete) for r in rows if r.value is not None) if p), reverse=True)[:10]
        comp = ArchiveCompetition.objects.create(
            name=name, start_date=d1, end_date=d2, level=level, indoor=True, city="Москва",
            sources="\n".join(sorted({r.source for r in rows})), results=len(rows), athletes=len({r.athlete_id for r in rows}),
            strength=round(sum(pts) / len(pts)) if pts else None)
        qs.filter(competition=name).update(archive_competition=comp)
        print("СПРАВОЧНИК", comp.pk, comp.name[:60], comp.start_date, comp.end_date, comp.level, "результатов", comp.results, "спортсменов", comp.athletes, "сила", comp.strength)
    for x in qs.select_related("athlete", "discipline").order_by("date", "discipline__code", "place"):
        print("СТРОКА", x.date, x.athlete_id, x.athlete.last_name, x.athlete.first_name, x.discipline.code, x.result, x.round or "-", x.place, x.implement or "")
    if DRY:
        transaction.set_rollback(True)
        print("\nПРОБНЫЙ ПРОГОН: откат")
    else:
        from apps.analytics.mart import build
        print("витрина аналитики:", build())
        print("\nЗАПИСАНО")
