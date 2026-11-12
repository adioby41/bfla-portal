from django.conf import settings

from django.db.models import Q
from django.utils import timezone

from .roles import is_federation_admin, is_organizer, user_organization


def roles(request):
    """Роли текущего пользователя для шапки и кнопок."""
    fed = is_federation_admin(request.user)
    pending = pending_docs = pending_new = 0
    if fed:
        from apps.athletes.models import AthleteChangeRequest, DocumentSubmission, NewAthleteRequest

        pending = AthleteChangeRequest.objects.filter(status=AthleteChangeRequest.Status.PENDING).count()
        pending_docs = DocumentSubmission.objects.filter(status=DocumentSubmission.Status.PENDING).count()
        pending_new = NewAthleteRequest.objects.filter(status=NewAthleteRequest.Status.PENDING).count()
    return {"is_organizer": is_organizer(request.user), "is_federation_admin": fed, "pending_changes": pending,
            "pending_docs": pending_docs, "pending_new": pending_new,
            "pending_total": pending + pending_docs + pending_new,
            "my_organization": user_organization(request.user), "site_version": settings.SITE_VERSION,
            "metrika_id": settings.YANDEX_METRIKA_ID if settings.YANDEX_METRIKA_ID.isdigit() else "",
            "live_competitions": live_competitions()}


def live_competitions():
    """Соревнования, где сейчас идёт онлайн: пункт «Онлайн» с красной точкой в шапке сайта."""
    from apps.competitions.models import Competition

    today = timezone.localdate()
    query = Q(lynx_live=True) | Q(start_published_at__isnull=False, start_date__lte=today, end_date__gte=today)
    return list(Competition.objects.filter(query, published=True).order_by("start_date", "pk").only(
        "pk", "name", "lynx_live", "start_published_at", "start_date", "end_date")[:5])
