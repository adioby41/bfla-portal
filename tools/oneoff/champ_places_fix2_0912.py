"""Чемпионаты РБ, второй заход (09.12.2026): места, которые разбор не взял (стадион 2020 без фамилий в PDF,\nзалы 2015–2017 с латиницей, 2011–2014), делёж мест, ядро в зале 2010 после DQ.\nСтарое описание:
1) у строк финала в базе не было места — ставим место из протокола;
2) у одинакового результата забега и финала строка помечена «забеги» — делаем «финал»;
3) в базе была только строка забега — добавляем строку финала, забег помечаем «забеги»;
4) результата спортсмена на чемпионате в базе нет вовсе — добавляем строку (спортсмен ищется по фамилии, имени, полу).
После записи — медали чемпионатов (national_titles) и сброс кэша аналитики."""
DRY = True
from collections import Counter
from decimal import Decimal

from django.db import IntegrityError, transaction

from apps.athletes.models import Athlete, ProtocolResult
from apps.athletes.services.national_titles import category, rebuild_national_titles
from apps.competitions.models import Discipline

def value(res):
    if ":" in res:
        m, s = res.split(":")
        return Decimal(int(m) * 60) + Decimal(s)
    return Decimal(res)


def norm(s):
    return s.lower().replace("ё", "е")


def sibling(year, indoor, d):
    multi = d.code.startswith("combined")
    """Самый частый (соревнование, дата, файл, архив) у строк этого чемпионата в базе."""
    want = "Чемпионат Беларуси в помещении" if indoor else "Чемпионат Беларуси"
    c = Counter()
    for r in (ProtocolResult.objects.filter(date__year=year, competition__iregex=r"чемпионат").exclude(source__in=["WA", "EA"])
              .select_related("discipline").only("competition", "date", "source", "archive_competition_id", "discipline")):
        if category(r.competition, r.date, r.discipline) == want and (multi or "многобор" not in r.competition.lower()):
            c[(r.competition, r.source, r.archive_competition_id)] += 1
    if not c:
        return None
    comp, src, arch = c.most_common(1)[0][0]
    dates = Counter(ProtocolResult.objects.filter(competition=comp, source=src, discipline=d).values_list("date", flat=True))
    if not dates:
        dates = Counter(ProtocolResult.objects.filter(competition=comp, source=src).values_list("date", flat=True))
    return comp, src, arch, dates.most_common(1)[0][0]


# год, зал, код, пол, место, результат, фамилия, имя, дата рождения (если имени в протоколе нет)
ADD = [
    (2020, 0, "run-100", "M", 1, "10.32", None, None, "1997-02-24"),
    (2020, 0, "run-200", "M", 2, "21.63", None, None, "1997-03-19"),
    (2020, 0, "high-jump", "M", 2, "2.15", None, None, "1999-05-15"),
    (2020, 0, "high-jump", "M", 3, "2.15", None, None, "2002-01-13"),
    (2020, 0, "pole-vault", "M", 1, "5.20", None, None, "1995-04-18"),
    (2020, 0, "pole-vault", "M", 3, "5.00", None, None, "2002-08-24"),
    (2011, 0, "run-100", "M", 1, "10.40", "Линник", "Александр", None),
    (2011, 0, "run-200", "M", 2, "22.17", "Гомон", "Николай", None),
    (2011, 0, "hurdles-110", "M", 1, "13.75", "Лынша", "Максим", None),
    (2012, 0, "run-100", "F", 1, "11.61", "Балыкина", "Юлия", None),
    (2019, 0, "run-200", "F", 3, "24.42", "Парахонько", "Светлана", None),
    (2014, 0, "long-jump", "M", 1, "7.81", "Боричевский", "Константин", None),
    (2014, 0, "pole-vault", "F", 1, "4.00", "Вишневская", "Алина", None),
    (2014, 0, "pole-vault", "F", 2, "3.90", "Яколцевич", "Ирина", None),
    (2023, 0, "long-jump", "F", 1, "6.27", "Скворцова", "Виолетта", None),
    (2023, 0, "long-jump", "F", 2, "6.12", "Мирончик-Иванова", "Анастасия", None),
    (2013, 0, "high-jump", "M", 3, "2.20", "Наумович", "Артем", None),
    (2016, 1, "run-60", "M", 3, "6.88", "Сиротюк", "Илья", None),
    (2015, 1, "run-60", "M", 2, "6.90", "Пустобаев", "Сергей", None),
    (2015, 1, "run-60", "M", 3, "6.93", "Лукашевич", "Руслан", None),
    (2015, 1, "high-jump", "M", 1, "2.20", "Наумович", "Артем", None),
    (2015, 1, "high-jump", "M", 3, "2.15", "Чурило", "Андрей", None),
    (2023, 1, "pole-vault", "M", 2, "5.20", "Марфушкин", "Дмитрий", None),
    (2016, 1, "pole-vault", "M", 1, "5.10", "Гащук", "Дмитрий", None),
    (2015, 1, "pole-vault", "M", 2, "4.80", "Еремич", "Юрий", None),
    (2009, 1, "pole-vault", "M", 2, "5.00", "Свистунов", "Владимир", None),
    (2026, 1, "triple-jump", "M", 1, "16.52", "Нестеренко", "Максим", None),
    (2012, 1, "run-200-sh", "F", 3, "24.34", "Данилюк-Невмержицкая", "Елена", None),
    (2013, 1, "run-1500-sh", "F", 1, "4:18.56", "Корейво", "Наталья", None),
    (2017, 1, "high-jump", "F", 1, "1.89", "Жодик", "Мария", None),
    (2015, 1, "high-jump", "F", 2, "1.75", "Сивенко", "Мария", None),
    (2015, 1, "high-jump", "F", 2, "1.75", "Блашкевич", "Алеся", None),
    (2013, 1, "high-jump", "F", 2, "1.85", "Богданович", "Валерия", None),
    (2013, 1, "high-jump", "F", 2, "1.85", "Рослова", "Таисия", None),
    (2021, 1, "pole-vault", "F", 2, "3.70", "Гаврилик", "Анастасия", None),
    (2021, 1, "pole-vault", "F", 2, "3.70", "Мудрагель", "Кристина", None),
    (2017, 1, "pole-vault", "F", 2, "4.10", "Шпак", "Анна", None),
    (2015, 1, "pole-vault", "F", 1, "4.20", "Яколцевич", "Ирина", None),
    (2015, 1, "pole-vault", "F", 2, "4.00", "Вишневская", "Алина", None),
    (2010, 1, "pole-vault", "F", 2, "3.80", "Баяндина", "Жанна", None),
    (2010, 1, "pole-vault", "F", 2, "3.80", "Кохович", "Наталья", None),
    (2010, 1, "pole-vault", "F", 2, "3.80", "Макаревич", "Светлана", None),
    (2017, 1, "triple-jump", "F", 2, "13.69", "Скворцова", "Виолетта", None),
]


def find_athlete(sex, last, first, dob):
    if dob:
        return list(Athlete.objects.filter(sex=sex, birth_date=dob))
    return [a for a in Athlete.objects.filter(sex=sex, last_name__iregex=r"^" + norm(last).replace("е", "[её]") + r"$")
            if norm(a.first_name) == norm(first)]


with transaction.atomic():
    n = Counter()
    codes = {d.code: d for d in Discipline.objects.all()}
    for year, indoor, code, sex, place, res, last, first, dob in ADD:
        d = codes[code]
        sib = sibling(year, indoor, d)
        cands = find_athlete(sex, last, first, dob)
        if not cands and last:   # двойная фамилия / опечатка: по началу фамилии и имени, только кто выступал в этом виде
            stem = norm(last).split("-")[0][:6].replace("е", "[её]")
            cands = [a for a in Athlete.objects.filter(sex=sex, last_name__iregex=r"^" + stem)
                     if norm(a.first_name)[:3] == norm(first)[:3]
                     and ProtocolResult.objects.filter(athlete=a, discipline=d).exists()]
        if len(cands) > 1:       # дубли карточек / одна дата рождения: тот, у кого больше результатов в этом виде
            cnt = sorted(((ProtocolResult.objects.filter(athlete=a, discipline=d).count(),
                           ProtocolResult.objects.filter(athlete=a).count(), a) for a in cands),
                         key=lambda t: (t[0], t[1]), reverse=True)
            print("  кандидаты:", "; ".join(f"{a} id{a.pk} {a.birth_date} вид {c1} всего {c2}" for c1, c2, a in cnt))
            if cnt[0][0] > 0 and cnt[0][0] > cnt[1][0]:
                cands = [cnt[0][2]]
        who = f"{year} {'зал' if indoor else 'ст'} {code} {sex} {place} {last or dob} {first or ''} {res}"
        if not sib or len(cands) != 1:
            print(f"НЕ НАЙДЕН ({'нет чемпионата' if not sib else f'спортсменов: {len(cands)}'}): {who}")
            n["не найден"] += 1
            continue
        comp, src, arch, day = sib
        a = cands[0]
        ex = (ProtocolResult.objects.filter(athlete=a, discipline=d, competition=comp, date__year=year, value=value(res))
              .order_by("-round").first())
        if ex:
            changed = []
            if ex.place != place:
                changed.append(f"место {ex.place}→{place}")
                ex.place = place
            if ex.round not in ("", "финал"):
                changed.append(f"раунд {ex.round}→финал")
                ex.round = "финал"
            if changed:
                try:
                    with transaction.atomic():
                        ex.save(update_fields=["place", "round"])
                    print(f"исправлено: {a} {who} | {', '.join(changed)}")
                    n["исправлено"] += 1
                except IntegrityError:
                    print(f"дубль раунда, пропущено: {a} {who}")
            else:
                print(f"уже так: {a} {who}")
            continue
        try:
            with transaction.atomic():
                ProtocolResult.objects.create(athlete=a, discipline=d, result=res, value=value(res), date=day,
                                              competition=comp, event_label="[сверка ЧРБ 09.12]", round="финал",
                                              place=place, source=src, archive_competition_id=arch)
            print(f"добавлено: {a} (id {a.pk}) {who} | {comp[:45]} {day}")
            n["добавлено"] += 1
        except IntegrityError:
            print(f"дубль, пропущено: {a} {who}")
    # Ядро, зал 2010: Михневич и Лыжин дисквалифицированы — остальные на места выше (Дима, 09.12)
    d = codes["shot-put"]
    sib = sibling(2010, True, d)
    if sib:
        rows = list(ProtocolResult.objects.filter(discipline=d, athlete__sex="M", competition=sib[0], date__year=2010,
                                                  place__isnull=False).order_by("place"))
        dq = ProtocolResult.objects.filter(discipline=d, athlete__sex="M", competition=sib[0], date__year=2010, result="DQ").count()
        if dq >= 2 and rows and rows[0].place == 3:
            for r in rows:
                print(f"ядро 2010: {r.athlete} {r.result} место {r.place}→{r.place - 2}")
                r.place -= 2
                r.save(update_fields=["place"])
                n["ядро 2010"] += 1
        else:
            print("ядро 2010: не трогаю", dq, [(r.place, r.result) for r in rows[:3]])
    print(dict(n))
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН — откат")
if not DRY:
    print("медалей чемпионатов:", rebuild_national_titles())
    from apps.analytics.services import bump_version

    bump_version()
