"""Предложения правок карточки спортсмена: собрать разницу и применить после одобрения."""

from datetime import date

from django.db import transaction
from django.utils import timezone

from ..models import Athlete, AthleteChangeRequest
from .athletes_db import link_coaches


def _label(athlete: Athlete, name: str, value) -> str:
    field = Athlete._meta.get_field(name)
    if value in (None, ""):
        return "—"
    if field.choices:
        return str(dict(field.choices).get(value, value))
    if isinstance(value, date):
        return value.strftime("%d.%m.%Y")
    return str(value)


def _raw(value):
    """Значение для JSON: объект справочника хранится по id, дата строкой."""
    if hasattr(value, "pk"):
        return value.pk
    if isinstance(value, date):
        return value.isoformat()
    return value


def diff(athlete: Athlete, cleaned: dict) -> dict:
    """Только изменённые поля: {поле: {"old", "new", "value"}}."""
    changes = {}
    for name in AthleteChangeRequest.FIELDS:
        if name not in cleaned:
            continue
        old, new = getattr(athlete, name), cleaned[name]
        if _raw(old) in ("", None) and _raw(new) in ("", None):
            continue
        if _raw(old) != _raw(new):
            changes[name] = {"label": str(Athlete._meta.get_field(name).verbose_name), "old": _label(athlete, name, old),
                             "new": _label(athlete, name, new), "value": _raw(new)}
    return changes


@transaction.atomic
def accept(request_obj: AthleteChangeRequest, reviewer, comment: str = "") -> None:
    athlete = request_obj.athlete
    for name, change in request_obj.changes.items():
        field = Athlete._meta.get_field(name)
        value = change["value"]
        if field.is_relation:
            setattr(athlete, field.attname, value)
        elif field.get_internal_type() == "DateField" and value:
            setattr(athlete, name, date.fromisoformat(value))
        else:
            setattr(athlete, name, value if value is not None else "")
    athlete.save()
    if "coaches_text" in request_obj.changes:
        link_coaches(athlete)
    _close(request_obj, AthleteChangeRequest.Status.ACCEPTED, reviewer, comment)


def reject(request_obj: AthleteChangeRequest, reviewer, comment: str = "") -> None:
    _close(request_obj, AthleteChangeRequest.Status.REJECTED, reviewer, comment)


def _close(request_obj, status, reviewer, comment):
    request_obj.status = status
    request_obj.reviewed_by = reviewer
    request_obj.reviewed_at = timezone.now()
    request_obj.review_comment = comment[:255]
    request_obj.save()
