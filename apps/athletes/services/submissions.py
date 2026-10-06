"""Документы от команд: проверка данных и применение решения федерации."""

from datetime import date

from django.db import transaction
from django.utils import timezone

from ..models import AthleteDocument, DocumentSubmission

KIND_TO_DOCUMENT = {
    DocumentSubmission.Kind.LICENSE: AthleteDocument.Kind.LICENSE,
    DocumentSubmission.Kind.NADA: AthleteDocument.Kind.NADA,
    DocumentSubmission.Kind.CONTRACT: AthleteDocument.Kind.CONTRACT,
}


def default_valid_until(kind: str, today: date | None = None) -> date:
    """Членство и договор по умолчанию до конца текущего года, сертификат НАДА вводит тот, кто проверяет."""
    today = today or date.today()
    return date(today.year, 12, 31)


@transaction.atomic
def accept(item: DocumentSubmission, reviewer, valid_until: date, comment: str = "") -> None:
    """Принять документ: создаётся документ спортсмена, для договора включается вторая область до даты."""
    athlete = item.athlete
    AthleteDocument.objects.create(
        athlete=athlete, kind=KIND_TO_DOCUMENT[item.kind], number=item.number, issued_on=item.issued_on,
        valid_until=valid_until, file=item.file.name,
    )
    if item.kind == DocumentSubmission.Kind.CONTRACT:
        athlete.region2 = item.region2
        athlete.region2_until = valid_until
        athlete.region2_contract = item.file.name
        athlete.save(update_fields=["region2", "region2_until", "region2_contract", "updated_at"])
    _close(item, DocumentSubmission.Status.ACCEPTED, reviewer, comment, valid_until)


def reject(item: DocumentSubmission, reviewer, comment: str = "") -> None:
    _close(item, DocumentSubmission.Status.REJECTED, reviewer, comment, item.valid_until)


def _close(item, status, reviewer, comment, valid_until):
    item.status = status
    item.reviewed_by = reviewer
    item.reviewed_at = timezone.now()
    item.review_comment = comment[:255]
    item.valid_until = valid_until
    item.save()
