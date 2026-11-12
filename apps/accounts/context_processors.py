from django.conf import settings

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
            "metrika_id": settings.YANDEX_METRIKA_ID if settings.YANDEX_METRIKA_ID.isdigit() else ""}
