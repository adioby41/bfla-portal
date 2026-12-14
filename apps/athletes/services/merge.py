"""Дубли спортсменов: поиск пар и объединение в один профиль.

Пары двух видов:
- «смена фамилии» — женщины с тем же именем и датой рождения, разные фамилии (брак, развод);
- «опечатка» — та же дата рождения, а фамилия или имя отличаются на 1–2 буквы;
- «разные даты» — те же фамилия, имя и пол, а даты разные: опечатка в одной цифре даты или переставлены
  день и месяц, либо тот же регион и годы рождения рядом (±2).

Объединение переносит на основной профиль заявки, результаты, документы, правки, ЛР и СБ (по виду остаётся лучший),
тренеров и основные виды, дополняет пустые поля и запоминает фамилию второго профиля как прежнюю."""

from collections import defaultdict
from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from ..models import Athlete, NotSameAthlete, PersonalBest, SeasonBest

SURNAME = "смена фамилии"
ADULT_AGE = 18
TYPO = "опечатка"
DATE = "разные даты"
ORDER = {SURNAME: 0, TYPO: 1, DATE: 2}
# Поля, которые берутся у второго профиля, если у основного пусто
FILL = ["middle_name", "last_name_lat", "first_name_lat", "citizenship_id", "school_id", "school2_id", "rank",
        "rank_date", "id_document", "coaches_text", "region2_id", "region2_contract", "region2_until", "photo"]


class MergeError(Exception):
    pass


@dataclass
class Pair:
    kind: str
    first: Athlete
    second: Athlete


def _norm(s: str) -> str:
    return s.lower().replace("ё", "е").strip()


def distance(a: str, b: str, limit: int = 2) -> int:
    """Расстояние Левенштейна (с ранним выходом, если больше limit)."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        if min(cur) > limit:
            return limit + 1
        prev = cur
    return prev[-1]


def pair_kind(a: Athlete, b: Athlete) -> str | None:
    """Вид пары или None, если это не похоже на одного человека."""
    if a.birth_date != b.birth_date:
        return None
    la, lb, fa, fb = _norm(a.last_name), _norm(b.last_name), _norm(a.first_name), _norm(b.first_name)
    if la == lb and fa == fb:
        return TYPO
    if fa == fb and la != lb:
        if min(len(la), len(lb)) >= 4 and distance(la, lb) <= 2:
            return TYPO
        # фамилию меняют после брака: только взрослые (18+ в этом году), иначе это просто тёзки с одной датой
        if a.sex == "F" and b.sex == "F" and timezone.localdate().year - a.birth_date.year >= ADULT_AGE:
            return SURNAME
        return None
    if la == lb and min(len(fa), len(fb)) >= 4 and distance(fa, fb) <= 2:
        return TYPO
    return None


def _date_typo(a, b) -> bool:
    """Даты отличаются одной цифрой (дд.мм.гггг) или переставлены день и месяц."""
    da, db = a.strftime("%d%m%Y"), b.strftime("%d%m%Y")
    swapped = a.year == b.year and a.day == b.month and a.month == b.day
    return swapped or sum(x != y for x, y in zip(da, db)) == 1


def date_pair(a: Athlete, b: Athlete) -> bool:
    """Один человек под двумя датами рождения (см. «разные даты»)."""
    if a.birth_date == b.birth_date or a.sex != b.sex:
        return False
    if _norm(a.last_name) != _norm(b.last_name) or _norm(a.first_name) != _norm(b.first_name):
        return False
    if _date_typo(a.birth_date, b.birth_date):
        return True
    return a.region_id == b.region_id and abs(a.birth_date.year - b.birth_date.year) <= 2


def candidate_pairs(kind: str | None = None, limit: int = 300) -> list[Pair]:
    """Пары-кандидаты по всей базе (без гостей онлайна и без отмеченных «разные люди»)."""
    athletes = list(Athlete.objects.exclude(status=Athlete.Status.GUEST).select_related("region"))
    skip = set(NotSameAthlete.objects.values_list("first_id", "second_id"))
    by_date = defaultdict(list)
    for a in athletes:
        by_date[a.birth_date].append(a)
    pairs = []
    for group in by_date.values():
        if len(group) < 2:
            continue
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                if NotSameAthlete.pair(a.pk, b.pk) in skip:
                    continue
                k = pair_kind(a, b)
                if k and (kind is None or k == kind):
                    first, second = (a, b) if a.pk < b.pk else (b, a)
                    pairs.append(Pair(k, first, second))
    if kind in (None, DATE):
        by_name = defaultdict(list)
        for a in athletes:
            by_name[(_norm(a.last_name), _norm(a.first_name), a.sex)].append(a)
        for group in by_name.values():
            for i, a in enumerate(group):
                for b in group[i + 1:]:
                    if NotSameAthlete.pair(a.pk, b.pk) not in skip and date_pair(a, b):
                        first, second = (a, b) if a.pk < b.pk else (b, a)
                        pairs.append(Pair(DATE, first, second))
    pairs.sort(key=lambda p: (ORDER[p.kind], _norm(p.first.last_name)))
    return pairs[:limit]


def _better(model, x, y):
    """Лучший из двух результатов по одному виду (время — меньше, остальное — больше)."""
    if x.value is None:
        return y
    if y.value is None:
        return x
    lower = x.discipline.lower_is_better
    return x if (x.value <= y.value if lower else x.value >= y.value) else y


def _add_former(keep: Athlete, surname: str) -> None:
    names = [n.strip() for n in keep.former_names.split(",") if n.strip()]
    if surname and _norm(surname) != _norm(keep.last_name) and _norm(surname) not in {_norm(n) for n in names}:
        names.append(surname)
    keep.former_names = ", ".join(names)[:255]


def _unique_sets(model, field: str) -> list[tuple[str, ...]]:
    """Наборы полей модели, уникальные вместе со ссылкой на спортсмена (unique_together и безусловные UniqueConstraint)."""
    from django.db.models import UniqueConstraint

    sets = [tuple(s) for s in model._meta.unique_together]
    sets += [tuple(c.fields) for c in model._meta.constraints
             if isinstance(c, UniqueConstraint) and c.fields and c.condition is None]
    return [s for s in sets if field in s]


def _drop_unique_clashes(model, field: str, keep: Athlete, other: Athlete) -> None:
    """Строки второго профиля, которые после переноса совпали бы со строкой основного (учреждение в биографии,
    сборная за год, сезон в аналитике), не переносятся: остаётся строка основного, годы учреждения расширяются."""
    for fields in _unique_sets(model, field):
        rest = [f for f in fields if f != field]
        mine = {tuple(r[f] for f in rest): r["pk"]
                for r in model._base_manager.filter(**{field: keep}).values("pk", *rest)}
        for row in model._base_manager.filter(**{field: other}):
            key = tuple(getattr(row, model._meta.get_field(f).attname) for f in rest)
            if key not in mine:
                continue
            if hasattr(row, "first_year") and hasattr(row, "last_year"):
                kept = model._base_manager.get(pk=mine[key])
                kept.first_year = min(filter(None, (kept.first_year, row.first_year)), default=None)
                kept.last_year = max(filter(None, (kept.last_year, row.last_year)), default=None)
                kept.save(update_fields=["first_year", "last_year"])
            row.delete()


@transaction.atomic
def merge(keep: Athlete, other: Athlete, *, current_last_name: str | None = None, typo: bool = False) -> Athlete:
    """Объединить other в keep. current_last_name — фамилия, которая остаётся (по умолчанию фамилия keep).
    typo — второй профиль заведён с опечаткой: его фамилия не запоминается как прежняя."""
    from apps.entries.models import EntryRow
    from apps.protocols.models import HeatEntry

    if keep.pk == other.pk:
        raise MergeError("Это один и тот же профиль.")
    if keep.is_guest or other.is_guest:
        raise MergeError("Участника онлайна без карточки переносят во вкладке «Из онлайна».")
    clash = EntryRow.objects.filter(athlete=keep, event_id__in=EntryRow.objects.filter(athlete=other)
                                    .values("event_id")).exists()
    if clash:
        raise MergeError("Оба профиля заявлены в одном и том же виде одного соревнования: это разные люди.")

    # ЛР и СБ: по виду (и сезону) остаётся лучший
    for model, keys in ((PersonalBest, ("discipline_id",)), (SeasonBest, ("discipline_id", "season"))):
        mine = {tuple(getattr(r, k) for k in keys): r for r in model.objects.filter(athlete=keep).select_related("discipline")}
        for r in model.objects.filter(athlete=other).select_related("discipline"):
            key = tuple(getattr(r, k) for k in keys)
            if key not in mine:
                model.objects.filter(pk=r.pk).update(athlete=keep)
            elif _better(model, r, mine[key]) is r:
                mine[key].delete()
                model.objects.filter(pk=r.pk).update(athlete=keep)
            else:
                r.delete()

    # Результаты из протоколов: одинаковые у обоих профилей (один и тот же старт) не дублируем
    from ..models import ProtocolResult

    mine = set(ProtocolResult.objects.filter(athlete=keep).values_list("discipline_id", "date", "result", "round"))
    for r in ProtocolResult.objects.filter(athlete=other):
        if (r.discipline_id, r.date, r.result, r.round) in mine:
            r.delete()

    # Все остальные ссылки на спортсмена (заявки, результаты, документы, правки, заявки на нового...)
    for rel in Athlete._meta.related_objects:
        if rel.many_to_many or rel.related_model in (PersonalBest, SeasonBest, NotSameAthlete):
            continue
        _drop_unique_clashes(rel.related_model, rel.field.name, keep, other)
        rel.related_model._base_manager.filter(**{rel.field.name: other}).update(**{rel.field.name: keep})
    assert not EntryRow.objects.filter(athlete=other).exists() and not HeatEntry.objects.filter(athlete=other).exists()

    keep.coaches.add(*other.coaches.all())
    keep.main_disciplines.add(*other.main_disciplines.all())
    for field in FILL:
        if not getattr(keep, field) and getattr(other, field):
            setattr(keep, field, getattr(other, field))
    for name in [n for n in other.former_names.split(",") if n.strip()]:
        _add_former(keep, name.strip())
    old_last = keep.last_name
    if current_last_name and _norm(current_last_name) != _norm(keep.last_name):
        keep.last_name = current_last_name
        if not typo:
            _add_former(keep, old_last)
    if not typo:
        _add_former(keep, other.last_name)
    keep.save()
    from apps.people.services.linking import absorb
    absorb(keep, other)
    other.delete()
    return keep


def mark_different(a: Athlete, b: Athlete, user=None) -> None:
    first, second = NotSameAthlete.pair(a.pk, b.pk)
    NotSameAthlete.objects.get_or_create(first_id=first, second_id=second, defaults={"decided_by": user})
