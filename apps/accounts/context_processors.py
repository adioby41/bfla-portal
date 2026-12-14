from django.conf import settings

from .roles import is_federation_admin, is_organizer, user_organization


def roles(request):
    """Роли текущего пользователя для шапки и кнопок."""
    fed = is_federation_admin(request.user)
    two_factor_missing = False
    if request.user.is_authenticated and not request.path.startswith("/2fa/"):
        from .services import two_factor
        # Пока требование выключено (решение Димы 05.12.2026), никому не напоминаем
        two_factor_missing = (two_factor.enforced() and two_factor.needs(request.user)
                              and not two_factor.is_on(request.user))
    pending = pending_docs = pending_new = 0
    if fed:
        from apps.athletes.models import AthleteChangeRequest, DocumentSubmission, NewAthleteRequest

        pending = AthleteChangeRequest.objects.filter(status=AthleteChangeRequest.Status.PENDING).count()
        pending_docs = DocumentSubmission.objects.filter(status=DocumentSubmission.Status.PENDING).count()
        pending_new = NewAthleteRequest.objects.filter(status=NewAthleteRequest.Status.PENDING).count()
    from apps.judging.services.access import can_open_review
    from .services import grants
    chair = request.user.is_authenticated and can_open_review(request.user)
    staff = chair or (request.user.is_authenticated and grants.active(request.user).filter(
        role__in=("rks_member", "chief_judge", "chief_secretary")).exists())
    return {"is_judging_chair": chair, "is_judging_staff": staff,
            "two_factor_missing": two_factor_missing, "online_now": online_now(), "is_organizer": is_organizer(request.user), "is_federation_admin": fed, "pending_changes": pending,
            "pending_docs": pending_docs, "pending_new": pending_new,
            "pending_total": pending + pending_docs + pending_new,
            "my_organization": user_organization(request.user), "site_version": settings.SITE_VERSION,
            "metrika_id": settings.YANDEX_METRIKA_ID if settings.YANDEX_METRIKA_ID.isdigit() else "",
            "metrika_webvisor": webvisor_allowed(request)}


# Страницы, где Вебвизор Метрики не пишет ничего: формы входа, анкеты иностранцев, пульт судей.
# Вебвизор записывает ввод в поля и содержимое страницы, а это уходит в Яндекс.
NO_WEBVISOR_PREFIXES = ("/login/", "/logout/", "/op/", "/foreign/", "/my/")
NO_WEBVISOR_URL_NAMES = {"login", "foreign_apply", "op_login"}


def webvisor_allowed(request) -> bool:
    """Вебвизор только для гостя на публичной странице. После входа (кабинет, заявки, документы) выключен."""
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        return False
    path = request.path
    if path.startswith(NO_WEBVISOR_PREFIXES) or path.startswith("/" + settings.ADMIN_URL):
        return False
    match = getattr(request, "resolver_match", None)
    return not (match and match.url_name in NO_WEBVISOR_URL_NAMES)


def online_now() -> list:
    """Соревнования, у которых сейчас идёт онлайн: опубликованы, сегодня в их датах, и секретарь включил
    приём Lynx или опубликовал старт, и идёт окно по расписанию дня. По ним в шапке появляется кнопка «Онлайн»."""
    from django.db.models import Q
    from django.utils import timezone

    from apps.competitions.models import Competition

    from apps.competitions.services.online_window import online_open

    now = timezone.now()
    today = timezone.localdate(now)
    comps = (Competition.objects.filter(published=True, is_test=False, start_date__lte=today, end_date__gte=today)
             .filter(Q(lynx_live=True) | Q(start_published_at__isnull=False)).order_by("start_date", "pk")[:3])
    # по расписанию дня: за 30 минут до первого вида и до 5 минут после последнего
    return [c for c in comps if online_open(c, now)]
