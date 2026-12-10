# Сверка результатов, часть 2 (09.12.2026): подробности по находкам первой части. Только чтение.
import re
from collections import Counter, defaultdict

from django.db.models import Count

from apps.athletes.models import ArchiveCompetition, ProtocolResult
from apps.protocols.models import HeatEntry

DRY = True


def head(t):
    print("\n" + "=" * 90 + "\n" + t + "\n" + "=" * 90)


def row(r):
    return (f"#{r.pk} {r.athlete.last_name} {r.athlete.first_name} ({r.athlete.birth_date:%d.%m.%Y}, {r.athlete.sex}, "
            f"№{r.athlete_id}) {r.discipline.code} {r.result} w={r.wind} {r.date:%d.%m.%Y} раунд «{r.round}» м{r.place} "
            f"«{r.event_label[:50]}» {r.implement} [{r.source[:60]}]")


# 1. пол в названии вида протокола против пола спортсмена: группы по файлу и виду
head("1. ПОЛ: в названии вида одно, у спортсменов другое (группы по файлу+виду)")
FEM = re.compile(r"женщ|девуш|девоч|юниорк|women", re.I)
MALE = re.compile(r"мужч|юнош|мальч|юниор(?!к)|\bmen\b", re.I)
grp = defaultdict(Counter)
for src, label, sex in (ProtocolResult.objects.exclude(source__in=("WA", "EA")).exclude(event_label="")
                        .values_list("source", "event_label", "athlete__sex").iterator(chunk_size=20000)):
    f, m = bool(FEM.search(label)), bool(MALE.search(label))
    if f != m:
        grp[(src, label, "F" if f else "M")][sex] += 1
bad = [(k, c) for k, c in grp.items() if c[("M" if k[2] == "F" else "F")] >= 2]
bad.sort(key=lambda x: -x[1][("M" if x[0][2] == "F" else "F")])
print("групп с ≥2 спортсменами другого пола:", len(bad),
      " строк:", sum(c[("M" if k[2] == "F" else "F")] for k, c in bad))
for (src, label, s), c in bad[:80]:
    print(f"   вид для {s}: М={c['M']:3} Ж={c['F']:3}  «{label[:60]}»  [{src[:70]}]")

# 2. несколько разных результатов у спортсмена в виде в один день без раунда: по файлам
head("2. ДВОЙНЫЕ СТРОКИ (спортсмен+вид+дата+раунд, разные результаты): по файлам")
dup = (ProtocolResult.objects.values("athlete", "discipline", "date", "round").annotate(n=Count("pk")).filter(n__gt=1))
keys = Counter()
same_src = Counter()
for d in dup.iterator():
    srcs = list(ProtocolResult.objects.filter(athlete=d["athlete"], discipline=d["discipline"], date=d["date"],
                                              round=d["round"]).values_list("source", flat=True))
    for s in set(srcs):
        keys[s] += 1
    if len(set(srcs)) == 1:
        same_src[srcs[0]] += 1
print("всего групп:", dup.count())
print("файлов:", len(keys))
for s, n in keys.most_common(60):
    print(f"   {n:4} (в одном файле {same_src.get(s, 0):4})  [{s[:90]}]")

# 3. Брест ЦОР 20.11.2026: ядро целиком
head("3. Брест ЦОР 20.11.2026, ядро — все строки")
for r in (ProtocolResult.objects.filter(date="2026-11-20", discipline__code="shot-put", source__icontains="Первенство Ц")
          .select_related("athlete", "discipline").order_by("source", "event_label", "place")):
    print("  ", row(r))

# 4. Карбышев: участники без результата и статуса в утверждённых видах
head("4. КАРБЫШЕВ: участники без результата и без статуса")
for he in (HeatEntry.objects.filter(heat__event__competition_id=6, result_value=None, status="")
           .select_related("athlete", "heat__event__discipline", "heat__event__age_group")):
    e = he.heat.event
    print(f"   вид {e.pk} {e.discipline.name} {e.get_sex_display()} {e.age_group}: {he.athlete} (№{he.athlete_id}, "
          f"{he.athlete.status}) круг {he.heat.round} забег {he.heat.number} попытки={he.attempts} прим={he.note!r}")

# 5. метания без веса снаряда: по источникам и годам
head("5. МЕТАНИЯ БЕЗ ВЕСА СНАРЯДА: по годам и по файлам")
qs = ProtocolResult.objects.filter(discipline__group="throw", implement="")
print("по годам:", sorted(Counter(qs.values_list("date__year", flat=True)).items()))
print("portal:", qs.filter(source__startswith="portal:").count(), " WA/EA:", qs.filter(source__in=("WA", "EA")).count())
for s in qs.exclude(source__in=("WA", "EA")).values("source").annotate(n=Count("pk")).order_by("-n")[:30]:
    print(f"   {s['n']:4} [{s['source'][:90]}]")
print("для сравнения, всего метаний:", ProtocolResult.objects.filter(discipline__group="throw").count())

# 6. счётчик архива больше факта на 5+: строки пропали?
head("6. АРХИВ: в счётчике больше строк, чем на деле (на 5+)")
real = dict(ProtocolResult.objects.exclude(archive_competition=None).values("archive_competition")
            .annotate(n=Count("pk")).values_list("archive_competition", "n"))
for a in ArchiveCompetition.objects.order_by("-start_date"):
    n = real.get(a.pk, 0)
    if a.results - n >= 5:
        print(f"   #{a.pk} {a.start_date:%d.%m.%Y} {a.name[:70]}: счётчик {a.results}, строк {n}, разница {a.results - n}"
              f" edited={a.edited}")

# 7. дубль архива ОДМ Могилёв 2018
head("7. ДУБЛЬ АРХИВА #1135 / #1364")
for pk in (1135, 1364):
    a = ArchiveCompetition.objects.filter(pk=pk).first()
    if not a:
        continue
    qs = ProtocolResult.objects.filter(archive_competition=a)
    print(f"   #{pk} {a.name} {a.start_date}–{a.end_date} {a.level} {a.city} sources={a.sources!r} строк={qs.count()}")
    print("      файлы:", dict(Counter(qs.values_list("source", flat=True))))
s1 = set(ProtocolResult.objects.filter(archive_competition_id=1135).values_list("athlete", "discipline", "result"))
s2 = set(ProtocolResult.objects.filter(archive_competition_id=1364).values_list("athlete", "discipline", "result"))
print("   общих строк (спортсмен, вид, результат):", len(s1 & s2))

# 8. точечные подозрения
head("8. ТОЧЕЧНЫЕ")
print("-- ходьба 2 км быстрее 7:00 (1 км?): по файлам")
for s in (ProtocolResult.objects.filter(discipline__code__in=("walk-2km", "walk-2000"), value__lt=420)
          .values("source", "event_label").annotate(n=Count("pk"))):
    print(f"   {s['n']:3} «{s['event_label'][:50]}» [{s['source'][:80]}]")
print("   все виды ходьбы в базе:", list(ProtocolResult.objects.filter(discipline__group="walk")
                                         .values_list("discipline__code", flat=True).distinct()))
print("-- 200 м манеж с ветром:")
for s in (ProtocolResult.objects.filter(discipline__code="run-200-sh").exclude(wind=None)
          .values("source", "date").annotate(n=Count("pk"))):
    print("  ", s)
print("   в том же файле 200 м стадион:",
      ProtocolResult.objects.filter(source__startswith="2024__июнь__BLR_Championships_Outdoor", discipline__code="run-200").count())
for pk in (2158217, 2146566, 2146440, 1947761, 1434525):
    r = ProtocolResult.objects.select_related("athlete", "discipline").filter(pk=pk).first()
    if r:
        print("  ", row(r))
        same = ProtocolResult.objects.filter(source=r.source, event_label=r.event_label).count()
        print(f"      строк того же вида в файле: {same}; других результатов спортсмена: "
              f"{ProtocolResult.objects.filter(athlete=r.athlete).count()}, годы "
              f"{sorted(set(ProtocolResult.objects.filter(athlete=r.athlete).values_list('date__year', flat=True)))}")
print("-- 3000 с/п в манеже всего:", ProtocolResult.objects.filter(discipline__code="steeple-3000-sh").count())
for r in ProtocolResult.objects.filter(discipline__code="steeple-3000-sh").select_related("athlete", "discipline")[:15]:
    print("  ", row(r))
print("\nГОТОВО (только чтение)")
