"""Чемпионаты РБ: недостающие места 1–3 и 8 по итоговым протоколам (сверка 09.12.2026).
1) у строк финала в базе не было места — ставим место из протокола;
2) у одинакового результата забега и финала строка помечена «забеги» — делаем «финал»;
3) в базе была только строка забега — добавляем строку финала, забег помечаем «забеги»;
4) результата спортсмена на чемпионате в базе нет вовсе — добавляем строку (спортсмен ищется по фамилии, имени, полу).
После записи — медали чемпионатов (national_titles) и сброс кэша аналитики."""
DRY = True
from collections import Counter
from decimal import Decimal

from django.db import transaction

from apps.athletes.models import Athlete, ProtocolResult
from apps.athletes.services.national_titles import category, rebuild_national_titles
from apps.competitions.models import Discipline

PLACE = {1886843: 3, 1886847: 8, 1886876: 3, 2030482: 1, 2110191: 1, 2110192: 1, 2110197: 8,
         2024469: 1, 2024471: 3, 2024476: 8, 1907079: 3, 1874586: 2}
TO_FINAL = [1947256, 2157482, 2234726, 1895109, 1906497]
# (id строки забега, результат финала, место)
FINAL_FROM_HEAT = [(1886873, "22.92", 8), (1947361, "24.42", 3), (1947368, "25.76", 8)]
# год, зал, код, пол, место, результат, фамилия, имя
ADD = [
    (2024, 0, "run-5000", "M", 2, "14:22.76", "Терешонок", "Владислав"),
    (2024, 0, "run-10000", "M", 2, "30:36.41", "Терешонок", "Владислав"),
    (2021, 0, "hurdles-110", "M", 2, "14.42", "Ходатович", "Иван"),
    (2014, 0, "high-jump", "M", 3, "2.16", "Зайцев", "Артем"),
    (2012, 0, "pole-vault", "M", 1, "5.10", "Гащук", "Дмитрий"),
    (2012, 0, "pole-vault", "M", 3, "4.80", "Мельниченко", "Василий"),
    (2013, 0, "long-jump", "M", 1, "7.68", "Боричевский", "Константин"),
    (2013, 0, "shot-put", "M", 1, "20.12", "Лыжин", "Павел"),
    (2018, 0, "combined-10", "M", 3, "6483", "Паражинский", "Павел"),
    (2012, 1, "run-60", "M", 3, "6.94", "Сиротюк", "Илья"),
    (2026, 1, "run-60", "M", 1, "6.65", "Глузд", "Данила"),
    (2009, 1, "run-200-sh", "M", 2, "22.46", "Гомон", "Николай"),
    (2010, 1, "run-1500-sh", "M", 3, "3:54.06", "Подольский", "Александр"),
    (2016, 1, "hurdles-60", "M", 3, "8.27", "Зданевич", "Арсений"),
    (2013, 1, "high-jump", "M", 8, "2.12", "Скобейко", "Андрей"),
    (2017, 1, "high-jump", "M", 2, "2.20", "Недосеков", "Максим"),
    (2017, 1, "high-jump", "M", 3, "2.20", "Скобейко", "Андрей"),
    (2012, 1, "pole-vault", "M", 2, "5.00", "Гащук", "Дмитрий"),
    (2015, 1, "long-jump", "M", 1, "7.91", "Боричевский", "Константин"),
    (2017, 1, "long-jump", "M", 1, "7.78", "Боричевский", "Константин"),
    (2011, 0, "run-1500", "F", 2, "4:17.67", "Борисевич", "Дарья"),
    (2011, 0, "run-1500", "F", 8, "4:40.35", "Нагар", "Анастасия"),
    (2019, 0, "run-10000", "F", 3, "33:41.76", "Сомова", "Ирина"),
    (2019, 0, "run-10000", "F", 8, "37:15.77", "Лапицкая", "Ирина"),
    (2018, 0, "hurdles-100", "F", 1, "12.86", "Герман", "Эльвира"),
    (2012, 0, "high-jump", "F", 1, "1.86", "Максимова", "Яна"),
    (2012, 0, "high-jump", "F", 3, "1.80", "Нестерчук", "Мария"),
    (2012, 0, "pole-vault", "F", 2, "3.80", "Шахленкова", "Татьяна"),
    (2012, 0, "combined-7", "F", 1, "5940", "Нецветаева", "Екатерина"),
    (2014, 0, "combined-7", "F", 1, "6121", "Нецветаева", "Екатерина"),
    (2015, 0, "combined-7", "F", 1, "5962", "Нецветаева", "Екатерина"),
    (2016, 0, "combined-7", "F", 1, "6006", "Нецветаева", "Екатерина"),
    (2018, 0, "combined-7", "F", 1, "5304", "Нецветаева", "Екатерина"),
    (2019, 0, "combined-7", "F", 3, "4664", "Зубкевич", "Екатерина"),
    (2022, 0, "combined-7", "F", 3, "4742", "Нецветаева", "Екатерина"),
    (2023, 0, "combined-7", "F", 2, "5483", "Нецветаева", "Екатерина"),
    (2026, 0, "combined-7", "F", 1, "4801", "Сачишина", "Анастасия"),
    (2012, 1, "run-60", "F", 1, "7.25", "Балыкина", "Юлия"),
    (2012, 1, "run-60", "F", 8, "7.27", "Нестеренко", "Юлия"),
    (2013, 1, "run-60", "F", 2, "7.40", "Гончар", "Екатерина"),
    (2013, 1, "run-60", "F", 8, "7.66", "Бойко", "Марина"),
    (2016, 1, "run-60", "F", 2, "7.48", "Гончар", "Екатерина"),
    (2011, 1, "run-200-sh", "F", 3, "24.77", "Лепешко", "Анна"),
    (2011, 1, "run-200-sh", "F", 8, "25.96", "Волоткович", "Мария"),
    (2012, 1, "run-200-sh", "F", 8, "24.80", "Быскова", "Виктория"),
    (2010, 1, "run-800-sh", "F", 3, "2:07.36", "Ведерникова", "Кристина"),
    (2010, 1, "run-1500-sh", "F", 2, "4:24.20", "Дулиба", "Александра"),
    (2009, 1, "run-3000-sh", "F", 1, "9:26.01", "Подалинская", "Анастасия"),
    (2010, 1, "run-3000-sh", "F", 2, "9:16.89", "Куделич", "Светлана"),
    (2010, 1, "run-3000-sh", "F", 8, "9:33.31", "Дулиба", "Александра"),
    (2022, 1, "hurdles-60", "F", 1, "7.95", "Герман", "Эльвира"),
    (2013, 1, "high-jump", "F", 1, "1.90", "Максимова", "Яна"),
    (2016, 1, "high-jump", "F", 2, "1.85", "Городская", "Анна"),
    (2016, 1, "high-jump", "F", 8, "1.75", "Симанович", "Елизавета"),
    (2012, 1, "pole-vault", "F", 1, "4.00", "Яколцевич", "Ирина"),
    (2013, 1, "pole-vault", "F", 1, "4.00", "Шахленкова", "Татьяна"),
    (2017, 1, "pole-vault", "F", 3, "4.00", "Вишневская", "Алина"),
    (2017, 1, "long-jump", "F", 3, "5.97", "Метельская", "Анастасия"),
    (2013, 1, "triple-jump", "F", 3, "13.33", "Васьковская", "Ирина"),
]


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


with transaction.atomic():
    n = Counter()
    for pk, place in PLACE.items():
        r = ProtocolResult.objects.filter(pk=pk).first()
        if r and r.place is None:
            print(f"место {place}: {r.athlete} {r.discipline.code} {r.date} {r.result} ({r.round})")
            r.place = place
            r.save(update_fields=["place"])
            n["место"] += 1
    for pk in TO_FINAL:
        r = ProtocolResult.objects.filter(pk=pk).first()
        if r and r.round != "финал":
            print(f"финал: {r.athlete} {r.discipline.code} {r.date} {r.result} место {r.place} ({r.round} → финал)")
            r.round = "финал"
            r.save(update_fields=["round"])
            n["забег→финал"] += 1
    for pk, res, place in FINAL_FROM_HEAT:
        r = ProtocolResult.objects.filter(pk=pk).first()
        if not r:
            continue
        if not ProtocolResult.objects.filter(athlete=r.athlete, discipline=r.discipline, date=r.date, result=res).exists():
            ProtocolResult.objects.create(athlete=r.athlete, discipline=r.discipline, result=res, value=value(res), date=r.date,
                                          competition=r.competition, event_label=r.event_label, round="финал", place=place,
                                          source=r.source, archive_competition_id=r.archive_competition_id)
            print(f"финал добавлен: {r.athlete} {r.discipline.code} {r.date} {res} место {place}; забег {r.result}")
            n["финал из забега"] += 1
        if r.round == "":
            r.round = "забеги"
            r.save(update_fields=["round"])
    codes = {d.code: d for d in Discipline.objects.all()}
    for year, indoor, code, sex, place, res, last, first in ADD:
        d = codes.get(code)
        sib = sibling(year, indoor, d)
        cands = [a for a in Athlete.objects.filter(sex=sex, last_name__iregex=r"^" + norm(last).replace("е", "[её]") + r"$")
                 if norm(a.first_name) == norm(first)]
        if not d or not sib or len(cands) != 1:
            print(f"НЕ ДОБАВЛЕНО ({'вид' if not d else 'нет чемпионата' if not sib else f'спортсменов: {len(cands)}'}): "
                  f"{year} {'зал' if indoor else 'ст'} {code} {sex} {place} {last} {first} {res}")
            n["не добавлено"] += 1
            continue
        comp, src, arch, day = sib
        a = cands[0]
        from datetime import timedelta

        ex = (ProtocolResult.objects.filter(athlete=a, discipline=d, result=res, competition=comp).first()
              or ProtocolResult.objects.filter(athlete=a, discipline=d, result=res, source__in=["WA", "EA"],
                                               date__range=(day - timedelta(days=7), day + timedelta(days=7))).first()
              or ProtocolResult.objects.filter(athlete=a, discipline=d, result=res, date=day).first())
        if ex:
            print(f"уже есть: {a} {code} {year} {res} | id={ex.pk} место={ex.place} раунд={ex.round!r} {ex.date} "
                  f"{ex.competition[:60]!r} {ex.source[:40]} {ex.implement!r} {ex.event_label[:25]!r}")
            continue
        ProtocolResult.objects.create(athlete=a, discipline=d, result=res, value=value(res), date=day, competition=comp,
                                      event_label="[сверка ЧРБ 09.12]", round="", place=place, source=src,
                                      archive_competition_id=arch)
        print(f"добавлено: {a} (id {a.pk}) {code} {day} {res} место {place} | {comp[:50]}")
        n["добавлено"] += 1
    print(dict(n))
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН — откат")
if not DRY:
    print("медалей чемпионатов:", rebuild_national_titles())
    from apps.analytics.services import bump_version

    bump_version()
