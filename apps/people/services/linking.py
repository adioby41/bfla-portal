"""Связывание спортсменов, тренеров (а дальше судей) в одну карточку человека.

Точное совпадение ФИО и даты рождения связывается само. Похожие пары уходят в очередь «Правки».
Каждое действие пишется в журнал, ручное объединение и связь можно отменить.
"""

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.athletes.models import Athlete, Coach

from ..models import Person, PersonLog, PersonMatch
from .matching import INITIALS, SAME, Who, compare, key

ROLES = {"athlete": Athlete, "coach": Coach}


def role_of(obj) -> str:
    return "athlete" if isinstance(obj, Athlete) else "coach"


def who(obj) -> Who:
    return Who(obj.last_name, obj.first_name, obj.middle_name, obj.birth_date)


def live(qs=None):
    """Записи, которые не влиты в другую."""
    return (qs if qs is not None else Person.objects).filter(merged_into__isnull=True)


def find_exact(w: Who, exclude: int | None = None) -> Person | None:
    k = key(w)
    if not k:
        return None
    qs = live().filter(last_norm=k[0], birth_date=w.birth).order_by("pk")
    if exclude:
        qs = qs.exclude(pk=exclude)
    for p in qs:
        if key(who(p)) == k:
            return p
    return None


def _set_person(obj, person: Person) -> None:
    type(obj).objects.filter(pk=obj.pk).update(person=person)
    obj.person = person


def _fill_blanks(person: Person, obj) -> None:
    """Карточка берёт недостающие данные у новой роли: отчество, дату рождения, пол."""
    changed = []
    for field in ("first_name", "middle_name", "birth_date"):
        mine, theirs = getattr(person, field), getattr(obj, field, None)
        if theirs and (not mine or (isinstance(mine, str) and len(mine) == 1 and len(theirs) > 1)):
            setattr(person, field, theirs)
            changed.append(field)
    if not person.sex and getattr(obj, "sex", ""):
        person.sex = obj.sex
        changed.append("sex")
    if changed:
        person.save(update_fields=changed)


def ensure_person(obj, by=None) -> Person:
    """У записи спортсмена или тренера должна быть карточка человека. Возвращает её."""
    if obj.person_id:
        return obj.person
    with transaction.atomic():
        w = who(obj)
        person = find_exact(w)
        auto = True
        if person:
            note = "точное совпадение ФИО и даты рождения"
        else:
            person = Person.objects.create(last_name=obj.last_name, first_name=obj.first_name,
                                           middle_name=obj.middle_name, birth_date=obj.birth_date,
                                           sex=getattr(obj, "sex", ""))
            note = "новая карточка"
        _set_person(obj, person)
        _fill_blanks(person, obj)
        PersonLog.objects.create(person=person, action=PersonLog.Action.LINKED, role=role_of(obj),
                                 object_id=obj.pk, auto=auto, by=by, note=note)
        queue_similar(person)
    return person


def queue_similar(person: Person) -> int:
    """Кладёт в «Правки» похожие на карточку записи. Возвращает число новых пар."""
    w = who(person)
    cond = Q(last_norm=person.last_norm)
    if person.birth_date:
        cond |= Q(birth_date=person.birth_date)
    added = 0
    for other in live().filter(cond).exclude(pk=person.pk)[:200]:
        reason = compare(w, who(other))
        # «Только инициалы» в «Правки» не кладём: на рабочей базе это 2 000 пар «тренер И.О. — любой спортсмен
        # с той же фамилией», почти все разные люди (проверка 05.12.2026)
        if not reason or reason in (SAME, INITIALS):
            continue
        a, b = PersonMatch.pair(person.pk, other.pk)
        _, created = PersonMatch.objects.get_or_create(first_id=a, second_id=b, defaults={"reason": reason})
        added += created
    return added


def roles(person: Person) -> dict[str, list]:
    return {"athlete": list(person.athletes.all()), "coach": list(person.coaches.all())}


@transaction.atomic
def merge_persons(keep: Person, other: Person, by=None) -> Person:
    """Ручное объединение: все роли other переходят к keep, other помечается влитой (не удаляется)."""
    if keep.pk == other.pk:
        return keep
    for role, items in roles(other).items():
        for obj in items:
            _set_person(obj, keep)
            PersonLog.objects.create(person=keep, action=PersonLog.Action.MERGED, role=role, object_id=obj.pk,
                                     other=other, by=by, note=f"перенесено из карточки {other}")
            _fill_blanks(keep, obj)
    if other.user_id and not keep.user_id:
        keep.user_id, other.user_id = other.user_id, None
        other.save(update_fields=["user"])
        keep.save(update_fields=["user"])
        PersonLog.objects.create(person=keep, action=PersonLog.Action.MERGED, role="user",
                                 object_id=keep.user_id, other=other, by=by, note="учётная запись")
    other.merged_into = keep
    other.save(update_fields=["merged_into"])
    a, b = PersonMatch.pair(keep.pk, other.pk)
    PersonMatch.objects.filter(first_id=a, second_id=b).update(
        status=PersonMatch.Status.SAME, decided_by=by, decided_at=timezone.now())
    # Похожие пары влитой записи переходят на keep
    for m in PersonMatch.objects.filter(Q(first=other) | Q(second=other), status=PersonMatch.Status.OPEN):
        m.delete()
    queue_similar(keep)
    return keep


@transaction.atomic
def unmerge(other: Person, by=None) -> Person:
    """Отмена объединения: роли, перенесённые из other, возвращаются в other."""
    keep = other.merged_into
    if not keep:
        return other
    last_undo = keep.log.filter(action=PersonLog.Action.UNMERGED, other=other).first()
    moved = keep.log.filter(action=PersonLog.Action.MERGED, other=other)
    if last_undo:
        moved = moved.filter(pk__gt=last_undo.pk)
    for entry in moved:
        if entry.role == "user":
            if keep.user_id == entry.object_id:
                keep.user_id = None
                keep.save(update_fields=["user"])
                other.user_id = entry.object_id
            continue
        obj = ROLES[entry.role].objects.filter(pk=entry.object_id, person=keep).first()
        if obj:
            _set_person(obj, other)
    other.merged_into = None
    other.save(update_fields=["merged_into", "user"])
    PersonLog.objects.create(person=keep, action=PersonLog.Action.UNMERGED, other=other, by=by,
                             note=f"объединение с {other} отменено")
    a, b = PersonMatch.pair(keep.pk, other.pk)
    PersonMatch.objects.update_or_create(first_id=a, second_id=b, defaults={
        "status": PersonMatch.Status.DIFFERENT, "decided_by": by, "decided_at": timezone.now(),
        "reason": "объединение отменено"})
    return other


@transaction.atomic
def unlink(obj, by=None) -> Person:
    """Роль ошибочно привязана к чужой карточке: выносим её в новую карточку."""
    old = obj.person
    person = Person.objects.create(last_name=obj.last_name, first_name=obj.first_name, middle_name=obj.middle_name,
                                   birth_date=obj.birth_date, sex=getattr(obj, "sex", ""))
    _set_person(obj, person)
    if old:
        PersonLog.objects.create(person=old, action=PersonLog.Action.UNLINKED, role=role_of(obj), object_id=obj.pk,
                                 other=person, by=by, note=f"{obj} вынесен в отдельную карточку")
        a, b = PersonMatch.pair(old.pk, person.pk)
        PersonMatch.objects.get_or_create(first_id=a, second_id=b, defaults={
            "status": PersonMatch.Status.DIFFERENT, "decided_by": by, "decided_at": timezone.now(),
            "reason": "связь отменена"})
    PersonLog.objects.create(person=person, action=PersonLog.Action.LINKED, role=role_of(obj), object_id=obj.pk,
                             by=by, note="отдельная карточка после отмены связи")
    return person


def decide(match: PersonMatch, same: bool, by=None) -> None:
    """Решение по паре из «Правок»."""
    if same:
        keep, other = sorted([match.first, match.second], key=lambda p: (not p.birth_date, p.pk))
        merge_persons(keep, other, by=by)
    else:
        match.status = PersonMatch.Status.DIFFERENT
        match.decided_by = by
        match.decided_at = timezone.now()
        match.save(update_fields=["status", "decided_by", "decided_at"])


def absorb(keep_obj, other_obj) -> None:
    """Перед удалением дубля спортсмена или тренера: его карточка вливается в карточку оставшейся записи."""
    if other_obj.person_id and keep_obj.person_id and other_obj.person_id != keep_obj.person_id:
        merge_persons(keep_obj.person, other_obj.person)


def drop_if_orphan(person_id: int | None) -> None:
    """Карточка без ролей, учётной записи и влитых записей не нужна."""
    if not person_id:
        return
    p = Person.objects.filter(pk=person_id).first()
    if not p or p.user_id or p.merged_into_id or p.athletes.exists() or p.coaches.exists() \
            or p.merged_from.exists():
        return
    p.delete()

