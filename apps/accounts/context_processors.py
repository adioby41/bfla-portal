from .roles import is_federation_admin, is_organizer, user_organization


def roles(request):
    """Роли текущего пользователя для шапки и кнопок."""
    fed = is_federation_admin(request.user)
    pending = pending_docs = 0
    if fed:
        from apps.athletes.models import AthleteChangeRequest, DocumentSubmission

        pending = AthleteChangeRequest.objects.filter(status=AthleteChangeRequest.Status.PENDING).count()
        pending_docs = DocumentSubmission.objects.filter(status=DocumentSubmission.Status.PENDING).count()
    return {"is_organizer": is_organizer(request.user), "is_federation_admin": fed, "pending_changes": pending,
            "pending_docs": pending_docs, "pending_total": pending + pending_docs,
            "my_organization": user_organization(request.user)}
