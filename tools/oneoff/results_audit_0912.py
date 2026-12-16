# Сверка полноты и аномалий результатов (09.12.2026), только чтение: ничего не пишет в базу.
# 1) соревнования портала: виды без забегов/результатов, неутверждённые, не перенесённые в карточки;
# 2) архив протоколов: пустые соревнования, расхождение счётчиков, строки без архива, дубли соревнований;
# 3) аномалии ProtocolResult: лучше рекорда РБ, нереально слабые, пол, возраст, даты, ветер, снаряды, дубли.
import re
import statistics
from collections import Counter, defaultdict
from datetime import date

from django.db.models import Count, Q

from apps.analytics.services import anomalies, national_records
from apps.athletes.models import ArchiveCompetition, ProtocolResult
from apps.competitions.models import Competition, Discipline
from apps.protocols.models import Heat, HeatEntry

DRY = True
TODAY = date.today()
SHOW = 25


def head(t):
    print("\n" + "=" * 100 + "\n" + t + "\n" + "=" * 100)


# ---------------------------------------------------------------- 1. соревнования портала
head("1. СОРЕВНОВАНИЯ ПОРТАЛА")
for c in Competition.objects.order_by("start_date"):
    evs = list(c.events.select_related("discipline", "age_group").order_by("start_at", "pk"))
    past = c.start_date <= TODAY
    print(f"\n#{c.pk} {c.name} {c.start_date:%d.%m.%Y}–{c.end_date:%d.%m.%Y} тест={c.is_test} опубл={c.published} "
          f"режим={c.entries_mode} видов={len(evs)} {'ПРОШЛО/ИДЁТ' if past else 'впереди'}")
    if not past:
        continue
    port = Counter(ProtocolResult.objects.filter(source__startswith=f"portal:{c.pk}:").values_list("source", flat=True))
    tot = Counter()
    for e in evs:
        he = HeatEntry.objects.filter(heat__event=e)
        n = he.count()
        n_heats = Heat.objects.filter(event=e).count()
        n_res = he.exclude(result_value=None).count()
        n_st = he.exclude(status="").count()
        n_empty = he.filter(result_value=None, status="").count()
        n_guest = he.filter(athlete__status="guest").count()
        n_port = port.get(f"portal:{c.pk}:{e.pk}", 0)
        tot.update(events=1, entries=n, res=n_res, st=n_st, empty=n_empty, official=bool(e.results_official_at),
                   ported=n_port)
        flags = []
        if n_heats == 0:
            flags.append("НЕТ ЗАБЕГОВ")
        elif n == 0:
            flags.append("ЗАБЕГИ ПУСТЫЕ")
        if n and n_res + n_st == 0:
            flags.append("НЕТ РЕЗУЛЬТАТОВ")
        elif n_empty:
            flags.append(f"без результата и статуса: {n_empty}")
        if not e.results_official_at:
            flags.append("НЕ УТВЕРЖДЁН")
        if e.discipline.group not in ("relay", "combined") and e.results_official_at and n_res and n_port == 0:
            flags.append("НЕ ПЕРЕНЕСЁН В КАРТОЧКИ")
        # пол и возраст участников против вида
        wrong_sex = he.exclude(athlete__sex=e.sex).exclude(athlete__status="guest").count() \
            if e.sex in ("M", "F") and e.discipline.group != "relay" else 0
        if wrong_sex:
            flags.append(f"ПОЛ НЕ СОВПАДАЕТ: {wrong_sex}")
        ag = e.age_group
        if ag and (ag.birth_year_from or ag.birth_year_to) and e.discipline.group != "relay":
            bad = 0
            for y in he.values_list("athlete__birth_date__year", flat=True):
                if (ag.birth_year_from and y < ag.birth_year_from) or (ag.birth_year_to and y > ag.birth_year_to):
                    bad += 1
            if bad:
                flags.append(f"год рождения вне группы: {bad}")
        # ветер у вида без ветра
        if e.discipline.group in ("throw", "jump_v") and he.exclude(wind=None).exists():
            flags.append("ВЕТЕР У ВИДА БЕЗ ВЕТРА")
        print(f"   вид {e.pk:5} {e.discipline.name[:28]:28} {e.get_sex_display()[:7]:7} {str(ag)[:14]:14} "
              f"забегов={n_heats:2} уч={n:3} рез={n_res:3} стат={n_st:2} гостей={n_guest:2} в карточках={n_port:3} "
              f"{'утв' if e.results_official_at else '   '} {'; '.join(flags)}")
    print(f"   ИТОГО: {dict(tot)}")

# ---------------------------------------------------------------- 2. архив
head("2. АРХИВ ПРОТОКОЛОВ")
real = dict(ProtocolResult.objects.exclude(archive_competition=None).values("archive_competition")
            .annotate(n=Count("pk")).values_list("archive_competition", "n"))
print("соревнований в архиве:", ArchiveCompetition.objects.count(), " строк ProtocolResult:", ProtocolResult.objects.count())
empty = [a for a in ArchiveCompetition.objects.all() if not real.get(a.pk)]
print(f"\nАрхивные соревнования без единого результата: {len(empty)}")
for a in empty[:60]:
    print(f"   #{a.pk} {a.start_date:%d.%m.%Y} {a.name[:70]} | {a.sources[:120]!r}")
mism = [(a, real.get(a.pk, 0)) for a in ArchiveCompetition.objects.all() if real.get(a.pk) and a.results != real[a.pk]]
print(f"\nСчётчик «результатов» не совпадает с фактом: {len(mism)}")
for a, n in mism[:SHOW]:
    print(f"   #{a.pk} {a.name[:60]} {a.start_date:%d.%m.%Y}: записано {a.results}, на деле {n}")
small = sorted([(n, a) for a in ArchiveCompetition.objects.all() if 0 < (n := real.get(a.pk, 0)) < 15],
               key=lambda x: x[0])
print(f"\nАрхивные соревнования с очень малым числом строк (<15, возможно протокол загружен не полностью): {len(small)}")
for n, a in small[:60]:
    print(f"   #{a.pk} {a.start_date:%d.%m.%Y} {a.name[:70]}: {n} | {a.sources[:100]!r}")

orphan = (ProtocolResult.objects.filter(archive_competition=None).exclude(source__in=("WA", "EA"))
          .exclude(source__startswith="portal:").values("source").annotate(n=Count("pk"),
          d=Count("date", distinct=True)).order_by("-n"))
print(f"\nФайлы протоколов, строки которых не привязаны к архивному соревнованию: {orphan.count()}")
for o in orphan[:40]:
    print(f"   {o['n']:5} строк  {o['source'][:120]!r}")

# в sources указан файл, но строк с таким source нет
by_src = set(ProtocolResult.objects.values_list("source", flat=True).distinct())
miss = []
for a in ArchiveCompetition.objects.exclude(sources=""):
    for s in re.split(r"[\n;]+", a.sources):
        s = s.strip()
        if s and s not in by_src:
            miss.append((a, s))
print(f"\nФайлы в «файлах протоколов» архива, по которым нет ни одной строки: {len(miss)}")
for a, s in miss[:40]:
    print(f"   #{a.pk} {a.name[:50]}: {s[:110]!r}")

dups = (ArchiveCompetition.objects.values("name", "start_date").annotate(n=Count("pk")).filter(n__gt=1))
print(f"\nДубли архивных соревнований (одно имя и дата): {dups.count()}")
for d in dups[:SHOW]:
    ids = list(ArchiveCompetition.objects.filter(name=d["name"], start_date=d["start_date"]).values_list("pk", flat=True))
    print(f"   {d['start_date']:%d.%m.%Y} {d['name'][:70]} ids={ids} строк={[real.get(i, 0) for i in ids]}")

# годы и месяцы: где «дыры» в загрузке
head("2б. ПОКРЫТИЕ АРХИВА ПО МЕСЯЦАМ (строк ProtocolResult, без WA/EA)")
per_m = Counter()
for d in ProtocolResult.objects.exclude(source__in=("WA", "EA")).values_list("date", flat=True).iterator(chunk_size=20000):
    per_m[(d.year, d.month)] += 1
for y in sorted({k[0] for k in per_m}):
    if y < 2015:
        continue
    print(f"   {y}: " + " ".join(f"{m:02}:{per_m.get((y, m), 0):5}" for m in range(1, 13)))

# ---------------------------------------------------------------- 3. аномалии
head("3. АНОМАЛИИ РЕЗУЛЬТАТОВ (ProtocolResult)")
disc = {d.pk: d for d in Discipline.objects.all()}
records = national_records()
NO_WIND = {"throw", "jump_v", "combined", "relay", "walk", "steeple"}
FEM = re.compile(r"жен|девуш|девоч|women|female|\bж\b", re.I)
MALE = re.compile(r"муж|юнош|мальч|\bmen\b|male|\bм\b", re.I)
vals = defaultdict(list)
issues = defaultdict(list)
rows = (ProtocolResult.objects.values_list("pk", "athlete_id", "discipline_id", "result", "value", "wind", "date",
                                           "event_label", "implement", "source", "athlete__sex",
                                           "athlete__birth_date", "place", "round", "athlete__last_name",
                                           "athlete__first_name", "competition"))
STATUS = re.compile(r"^(DNS|DNF|DQ|NM|NH|DSQ|н/я|сошёл|сошел|б/р|DNQ|-|—|X|снят|н/с|н/ф|дискв.*|NR|r|R)$", re.I)
all_rows = []
for r in rows.iterator(chunk_size=20000):
    all_rows.append(r)
    pk, a, d_id, res, v, w, dt, label, impl, src, sex, bd, place, rnd, ln, fn, comp = r
    d = disc[d_id]
    tag = f"#{pk} {ln} {fn} ({bd:%Y}) {d.code} {res} {('w' + str(w)) if w is not None else ''} {dt:%d.%m.%Y} {comp[:45]} [{src[:40]}]"
    if v is None:
        if res and not STATUS.match(res.strip()):
            issues["результат не разобран в число"].append(tag)
    else:
        vals[(d_id, sex)].append(float(v))
        if v <= 0:
            issues["значение ≤ 0"].append(tag)
    if dt > TODAY:
        issues["дата в будущем"].append(tag)
    if dt.year < 1960:
        issues["дата раньше 1960"].append(tag)
    age = dt.year - bd.year
    if age < 6:
        issues["возраст на дату меньше 6 лет (дата рождения или дата старта?)"].append(tag)
    if age > 85:
        issues["возраст на дату больше 85"].append(tag)
    if d.sex in ("M", "F") and d.sex != sex:
        issues["пол вида ≠ пол спортсмена"].append(tag)
    elif label and d.group != "relay" and src not in ("WA", "EA"):
        if sex == "M" and FEM.search(label) and not MALE.search(label):
            issues["в названии вида протокола женщины, спортсмен мужчина"].append(tag + f" «{label[:40]}»")
        if sex == "F" and MALE.search(label) and not FEM.search(label):
            issues["в названии вида протокола мужчины, спортсмен женщина"].append(tag + f" «{label[:40]}»")
    if w is not None:
        if abs(w) > 9.9:
            issues["ветер больше 9,9 по модулю"].append(tag)
        if d.group in NO_WIND or d.code.endswith("-sh") or (d.group == "run" and (d.distance_m or 0) > 200):
            issues["ветер у вида без ветра"].append(tag)
    if d.group == "throw" and not impl:
        issues["метание без веса снаряда"].append(tag)
    if place == 0:
        issues["место 0"].append(tag)

# лучше рекорда РБ и нереально слабые
meds = {k: statistics.median(v) for k, v in vals.items() if len(v) >= 30}
for r in all_rows:
    pk, a, d_id, res, v, w, dt, label, impl, src, sex, bd, *_ , ln, fn, comp = r
    if v is None:
        continue
    d = disc[d_id]
    tag = f"#{pk} {ln} {fn} ({bd:%Y}) {d.code} {res} {('w' + str(w)) if w is not None else ''} {dt:%d.%m.%Y} {comp[:45]} [{src[:40]}]"
    nr = records.get((d.code.removesuffix("-sh"), sex))
    wind_ok = w is None or w <= 2
    light = d.group in ("throw", "hurdles") and impl
    if nr and wind_ok and not light and d.group not in ("relay", "combined"):
        better = v < nr if d.lower_is_better else v > nr
        if better and src not in ("WA", "EA"):
            issues["лучше рекорда РБ (не WA/EA)"].append(tag + f" рекорд {nr}")
    med = meds.get((d_id, sex))
    if med:
        if d.lower_is_better and float(v) > med * 3:
            issues["время больше 3 медиан вида (ошибка разбора?)"].append(tag + f" медиана {med:.2f}")
        if d.lower_is_better and float(v) < med * 0.6:
            issues["время меньше 0,6 медианы вида"].append(tag + f" медиана {med:.2f}")
        if not d.lower_is_better and float(v) > med * 2.5 and d.unit == "distance":
            issues["метры больше 2,5 медиан вида"].append(tag + f" медиана {med:.2f}")
        if not d.lower_is_better and float(v) < med * 0.25:
            issues["меньше 0,25 медианы вида"].append(tag + f" медиана {med:.2f}")

# один и тот же результат из разных файлов: (спортсмен, вид, дата, результат) в 2+ файлах — двойная загрузка?
srcmap = defaultdict(set)
for r in all_rows:
    if r[9] not in ("WA", "EA"):
        srcmap[(r[1], r[2], r[6], r[3])].add(r[9])
pairs = Counter(tuple(sorted(s)) for s in srcmap.values() if len(s) > 1)
print(f"\nОдин и тот же результат из разных файлов (возможна двойная загрузка): {sum(pairs.values())} строк, "
      f"пар файлов {len(pairs)}")
for srcs, n in pairs.most_common(30):
    print(f"   {n:4}  {' | '.join(s[:70] for s in srcs)}")

# дубли: один спортсмен, вид, дата, раунд — несколько разных результатов
grp = defaultdict(list)
for r in all_rows:
    grp[(r[1], r[2], r[6], r[13])].append(r)
for k, items in grp.items():
    if len(items) > 1:
        r = items[0]
        d = disc[r[2]]
        issues["несколько результатов: спортсмен+вид+дата+раунд"].append(
            f"{r[14]} {r[15]} {d.code} {r[6]:%d.%m.%Y} раунд «{r[13]}»: " + ", ".join(f"#{x[0]} {x[3]}/{x[8] or '-'}" for x in items))

for k in sorted(issues, key=lambda k: -len(issues[k])):
    print(f"\n--- {k}: {len(issues[k])}")
    for t in issues[k][:SHOW]:
        print("   ", t)

head("3б. ВКЛАДКА «АНОМАЛИИ» АНАЛИТИКИ (не отмеченные «всё верно»)")
an = anomalies(limit=100)
print("массовых групп:", len(an["mass"]), " точечных:", an["single_total"])
for g in an["mass"][:30]:
    print(f"   {g['date']:%d.%m.%Y} {g['discipline'].code} «{g['label'][:40]}» {g['competition'][:50]} [{g['source'][:50]}] "
          f"{len(g['rows'])} чел.")
for x in an["single"][:30]:
    r = x["r"]
    print(f"   #{r.pk} {r.athlete} {r.discipline.code} {r.result} {r.date:%d.%m.%Y} {r.competition[:40]} — {x['why']}")
print("\nГОТОВО (только чтение)")
