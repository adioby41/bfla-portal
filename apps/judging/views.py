"""Реестр судей: «Стать судьёй», кабинет судьи, проверка регКС, публичный реестр."""

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.models import Region
from apps.competitions.models import Competition

from .forms import AwardFileForm, BecomeForm, BusyForm, CheckForm, PastForm, WarecsForm
from .models import Judge, JudgeCategory, PastCompetition, Unavailability
from .services import access, notify, registry


def _my_judge(request):
    person = getattr(request.user, "person", None) if request.user.is_authenticated else None
    return getattr(person, "judge", None) if person else None


# Требования по дорожкам категорий на главной (макет «Главная раздела», по Положению № 14)
LANE_TEXT = {
    "sport": "Судейства в течение года: не меньше 2 спортивных соревнований и участие в судейском семинаре.",
    "first": "Судейства в течение двух лет: ежегодно не менее 6 официальных спортивных соревнований и ежегодное "
             "участие в судейском семинаре.",
    "national": "Судейства в течение трёх лет: за этот срок не менее 12 официальных соревнований республиканского "
                "уровня, в том числе не менее 6 в составе главной судейской коллегии, и ежегодное участие в "
                "судейских семинарах.",
    "higher": "Судейства в течение пяти лет: за этот срок не менее 25 официальных соревнований республиканского "
              "уровня, в том числе не менее 10 в составе главной судейской коллегии первенств, чемпионатов, "
              "розыгрышей Кубков Республики Беларусь, и ежегодное участие в судейских семинарах.",
}


# Подписи плиток реестра (макет «Публичный реестр судей»)
CATEGORY_LABEL = {"higher": "высшая национальная", "national": "национальная", "first": "первая",
                  "sport": "судья по спорту"}


def home(request):
    """Главная раздела: что здесь есть, сколько судей, что делать именно этому человеку."""
    active = list(Judge.objects.filter(status=Judge.Status.ACTIVE).select_related("region"))
    counts = {}
    for j in active:
        award = j.current_award()
        if award:
            counts[award.category.code] = counts.get(award.category.code, 0) + 1
    chair = request.user.is_authenticated and access.can_open_review(request.user)
    todo = {}
    if chair:
        mine = access.reviewable(request.user, Judge.objects.all())
        todo = {"candidates": mine.filter(status=Judge.Status.CANDIDATE).count(),
                "pending": PastCompetition.objects.filter(judge__in=mine,
                                                          status=PastCompetition.Status.PENDING).count()}
    return render(request, "judging/home.html", {
        "total": len(active), "regions": len({j.region_id for j in active}),
        "categories": [(c, counts.get(c.code, 0)) for c in JudgeCategory.objects.order_by("-order")],
        "lanes": [(c, LANE_TEXT.get(c.code, "")) for c in JudgeCategory.objects.order_by("order")],
        "my_judge": _my_judge(request), "chair": chair, "todo": todo,
    })


def registry_list(request):
    """Публичный реестр: только действующие судьи, которые разрешили показ. Без контактов."""
    qs = (Judge.objects.filter(status=Judge.Status.ACTIVE, public=True)
          .select_related("person", "region"))
    q = request.GET.get("q", "").strip()
    region = request.GET.get("region", "")
    if q:
        qs = qs.filter(person__last_norm__startswith=q.lower().replace("ё", "е"))
    if region.isdecimal():
        qs = qs.filter(region_id=int(region))
    judges = list(qs)
    for j in judges:
        j.award = j.current_award()
    cat = request.GET.get("cat", "")
    if cat:
        judges = [j for j in judges if j.award and j.award.category.code == cat]
    counts = {}
    for j in judges:
        if j.award:
            counts[j.award.category.code] = counts.get(j.award.category.code, 0) + 1
    page = Paginator(judges, 50).get_page(request.GET.get("page"))
    return render(request, "judging/registry.html", {
        "page": page, "q": q, "region": region, "cat": cat, "total": len(judges),
        "regions": Region.objects.exclude(kind=Region.Kind.COUNTRY),
        "categories": [(c, counts.get(c.code, 0)) for c in JudgeCategory.objects.order_by("-order")],
        "labels": CATEGORY_LABEL, "my_judge": _my_judge(request),
    })


BECOME_PER_HOUR = 5      # анкет «Стать судьёй» без входа с одного адреса за час


def _client_ip(request) -> str:
    from apps.accounts.services.throttle import client_ip

    return client_ip(request)


def _confirm_link(request, user) -> str:
    from django.contrib.auth.tokens import default_token_generator
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode

    return request.build_absolute_uri(reverse("judging:confirm", args=[
        urlsafe_base64_encode(force_bytes(user.pk)), default_token_generator.make_token(user)]))


def _send_check_mail(request, email: str) -> None:
    """Письмо на адрес из анкеты. Что бы ни было с адресом, человек видит одну и ту же страницу
    «Проверьте почту»: по ответу сайта нельзя узнать, есть ли у адреса учётная запись."""
    from django.contrib.auth import get_user_model

    from apps.jobs.services import outbox

    user = get_user_model().objects.filter(email__iexact=email).first() or \
        get_user_model().objects.filter(username__iexact=email).first()
    if user is not None and not user.is_active and user.last_login is None:
        outbox.queue([email], "Подтвердите адрес: анкета судьи на портале БФЛА",
                     "Вы заполнили анкету «Стать судьёй» на портале БФЛА. Чтобы отправить её в коллегию, "
                     f"откройте ссылку:\n\n{_confirm_link(request, user)}\n\n"
                     f"Ссылка действует {registry.UNCONFIRMED_DAYS} дня. Если анкету заполняли не вы, "
                     "просто удалите письмо.")
    elif user is not None:
        outbox.queue([email], "Анкета судьи на портале БФЛА",
                     "Кто-то заполнил анкету «Стать судьёй» с этим адресом, но учётная запись на портале у вас уже "
                     "есть. Войдите и нажмите «Стать судьёй» ещё раз: "
                     f"{request.build_absolute_uri(reverse('login'))}?next={reverse('judging:become')}\n\n"
                     f"Забыли пароль: {request.build_absolute_uri(reverse('password_reset'))}")


def become(request):
    if _my_judge(request):
        return redirect("judging:me")
    logged_in = request.user.is_authenticated
    person = getattr(request.user, "person", None) if logged_in else None
    initial = {}
    if person:
        initial = {"last": person.last_name, "first": person.first_name, "middle": person.middle_name,
                   "birth": person.birth_date, "sex": person.sex}
    form = BecomeForm(request.POST or None, request.FILES or None, initial=initial, logged_in=logged_in)
    if request.method == "POST" and not logged_in:
        if request.POST.get("website"):              # скрытое поле: его заполняют только боты
            return render(request, "judging/become_sent.html", {"email": request.POST.get("email", "")})
        key = f"judge-become:{_client_ip(request)}"
        if (cache.get(key) or 0) >= BECOME_PER_HOUR:
            form.is_valid()
            form.add_error(None, "Слишком много анкет с этого адреса. Попробуйте через час.")
            return render(request, "judging/become.html", {"form": form, "logged_in": logged_in,
                                                           "categories": JudgeCategory.objects.all()})
        if form.is_valid():
            cache.set(key, (cache.get(key) or 0) + 1, 3600)
            email = form.cleaned_data["email"].strip().lower()
            from django.contrib.auth import get_user_model
            User = get_user_model()
            if not (User.objects.filter(username__iexact=email).exists()
                    or User.objects.filter(email__iexact=email).exists()):
                d = form.cleaned_data
                try:
                    registry.register(
                        user=None, email=email, password=d.get("password"), last=d["last"].strip(),
                        first=d["first"].strip(), middle=d["middle"].strip(), birth=d["birth"], sex=d["sex"],
                        region=d["region"], workplace=d["workplace"], phone=d["phone"],
                        specializations=d["specializations"], public=d["public"], category=d["category"],
                        category_date=d["category_date"], document=d["document"],
                        category_file=d.get("category_file"), warecs_at=d.get("warecs_at"),
                        warecs_file=d.get("warecs_file"), confirmed=False)
                except registry.RegistrationError:
                    pass                                 # адрес занят: письмо ниже скажет, что делать
            _send_check_mail(request, email)
            return render(request, "judging/become_sent.html", {"email": email})
    elif request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            judge = registry.register(
                user=request.user, email=request.user.email,
                password=d.get("password"), last=d["last"].strip(), first=d["first"].strip(),
                middle=d["middle"].strip(), birth=d["birth"], sex=d["sex"], region=d["region"],
                workplace=d["workplace"], phone=d["phone"], specializations=d["specializations"], public=d["public"],
                category=d["category"], category_date=d["category_date"], document=d["document"],
                category_file=d.get("category_file"), warecs_at=d.get("warecs_at"), warecs_file=d.get("warecs_file"))
        except registry.RegistrationError as exc:
            form.add_error(None, str(exc))
        else:
            notify.new_candidate(judge, request.build_absolute_uri(reverse("judging:review")))
            messages.success(request, f"Анкета отправлена. Её рассмотрит председатель коллегии: {judge.region}.")
            return redirect("judging:me")
    return render(request, "judging/become.html", {"form": form, "logged_in": logged_in,
                                                   "categories": JudgeCategory.objects.all()})


def confirm(request, uidb64, token):
    """Ссылка из письма: учётная запись включается, человек входит, анкета уходит в коллегию."""
    from django.contrib.auth import get_user_model
    from django.contrib.auth.tokens import default_token_generator
    from django.utils.http import urlsafe_base64_decode

    try:
        user = get_user_model().objects.get(pk=int(urlsafe_base64_decode(uidb64).decode()))
    except (ValueError, TypeError, OverflowError, get_user_model().DoesNotExist):
        user = None
    judge = registry.unconfirmed(Judge.objects.filter(person__user=user)).first() if user else None
    if judge is None or not default_token_generator.check_token(user, token):
        return render(request, "judging/become_sent.html", {"bad_link": True}, status=400)
    user.is_active = True
    user.save(update_fields=["is_active"])
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    notify.new_candidate(judge, request.build_absolute_uri(reverse("judging:review")))
    messages.success(request, f"Почта подтверждена. Анкету рассмотрит председатель коллегии: {judge.region}.")
    return redirect("judging:me")


@login_required
def me(request):
    judge = _my_judge(request)
    if judge is None:
        return redirect("judging:become")
    past_form = PastForm(prefix="past")
    busy_form = BusyForm(prefix="busy")
    warecs_form = WarecsForm(prefix="w", initial={"warecs_at": judge.warecs_at})
    if request.method == "POST":
        if request.POST.get("action") == "award_file":
            f = AwardFileForm(request.POST, request.FILES)
            award = judge.awards.filter(pk=request.POST.get("award")).first()
            if award and f.is_valid():
                award.file = f.cleaned_data["file"]
                award.save(update_fields=["file"])
                messages.success(request, "Подтверждение категории загружено.")
            else:
                messages.error(request, "; ".join(e for errs in f.errors.values() for e in errs) or "Не получилось")
            return redirect("judging:me")
        elif request.POST.get("action") == "warecs":
            warecs_form = WarecsForm(request.POST, request.FILES, prefix="w")
            if warecs_form.is_valid():
                judge.warecs_at = warecs_form.cleaned_data["warecs_at"]
                fields = ["warecs_at"]
                if warecs_form.cleaned_data.get("warecs_file"):
                    judge.warecs_file = warecs_form.cleaned_data["warecs_file"]
                    fields.append("warecs_file")
                judge.save(update_fields=fields)
                messages.success(request, "Отметка о курсе WARECS сохранена.")
                return redirect("judging:me")
        elif request.POST.get("action") == "past":
            past_form = PastForm(request.POST, request.FILES, prefix="past")
            if past_form.is_valid():
                item = past_form.save(commit=False)
                item.judge = judge
                item.save()
                messages.success(request, "Старт отправлен на проверку коллегии.")
                return redirect("judging:me")
        elif request.POST.get("action") == "busy":
            busy_form = BusyForm(request.POST, prefix="busy")
            if busy_form.is_valid():
                item = busy_form.save(commit=False)
                item.judge = judge
                item.save()
                return redirect("judging:me")
        elif request.POST.get("action") == "busy_delete":
            Unavailability.objects.filter(judge=judge, pk=request.POST.get("pk")).delete()
            return redirect("judging:me")
        elif request.POST.get("action") == "public":
            judge.public = request.POST.get("public") == "1"
            judge.save(update_fields=["public"])
            return redirect("judging:me")
    return render(request, "judging/me.html", {
        "judge": judge, "award": judge.current_award(), "awards": judge.awards.select_related("category"),
        "history": judge.history.select_related("position", "competition"),
        "notes": judge.notes.filter(removed_at__isnull=True), "busy": judge.busy.all(),
        "past_form": past_form, "busy_form": busy_form, "warecs_form": warecs_form, "can_upload": True,
        "awaiting": judge.assignments.filter(status="approved").select_related("cj__competition", "position"),
        "upcoming": judge.assignments.filter(status="confirmed", cj__competition__end_date__gte=timezone.localdate())
        .select_related("cj__competition", "position"),
    })


@login_required
def competition_search(request):
    """Поиск старта в календаре портала для истории (HTMX)."""
    q = request.GET.get("q", "").strip()
    items = []
    if len(q) >= 3:
        items = list(Competition.objects.filter(Q(name__icontains=q) | Q(city__icontains=q))
                     .order_by("-start_date")[:10])
    return render(request, "judging/_competition_search.html", {"items": items, "q": q})


def card(request, pk):
    judge = get_object_or_404(Judge.objects.select_related("person", "region"), pk=pk)
    private = access.can_see_private(request.user, judge)
    if not private and not (judge.public and judge.status == Judge.Status.ACTIVE):
        raise PermissionDenied
    if request.method == "POST" and request.POST.get("action") == "remove_note":
        from .models import JudgeNote
        from .services import staffing
        note = get_object_or_404(JudgeNote, pk=request.POST.get("note"), judge=judge, removed_at__isnull=True)
        if not access.can_remove_note(request.user, note):
            raise PermissionDenied
        try:
            staffing.remove_note(note, request.user, request.POST.get("reason", ""))
            messages.success(request, "Пометка снята.")
        except staffing.StaffingError as exc:
            messages.error(request, str(exc))
        return redirect("judging:card", pk)
    return render(request, "judging/card.html", {
        "judge": judge, "private": private, "award": judge.current_award(),
        "awards": judge.awards.select_related("category") if private else [],
        "notes": [n for n in judge.notes.select_related("competition")] if private else [],
        "removable": {n.pk for n in judge.notes.filter(removed_at__isnull=True)
                      if access.can_remove_note(request.user, n)} if private else set(),
        "history": judge.history.select_related("position") if private else [],
        "can_review": access.can_review(request.user, judge),
    })


@login_required
def review(request):
    if not access.can_open_review(request.user):
        raise PermissionDenied("Только для председателей коллегий")
    judges = access.reviewable(request.user, Judge.objects.select_related("person", "region"))
    candidates = list(judges.filter(status=Judge.Status.CANDIDATE).prefetch_related("awards__category"))
    pending = list(PastCompetition.objects.filter(judge__in=judges, status=PastCompetition.Status.PENDING)
                   .select_related("judge__person", "position", "competition"))
    for p in pending:
        p.form = CheckForm(prefix=f"p{p.pk}", initial={"level": p.level, "kind": p.kind, "official": p.official})
    return render(request, "judging/review.html", {
        "candidates": candidates, "pending": pending,
        "active": judges.filter(status=Judge.Status.ACTIVE).count(),
        "regions": sorted(Region.objects.filter(pk__in=access.chair_region_ids(request.user)).values_list(
            "name", flat=True)),
        "republic": access.is_republic(request.user),
        "all_regions": Region.objects.exclude(kind=Region.Kind.COUNTRY),
    })


@login_required
@require_POST
def decide(request, pk):
    judge = get_object_or_404(Judge, pk=pk)
    if not access.can_review(request.user, judge):
        raise PermissionDenied
    if request.POST.get("action") == "confirm":
        registry.confirm(judge, request.user)
        notify.decided(judge, request.build_absolute_uri(reverse("judging:me")))
        messages.success(request, f"{judge}: подтверждён судьёй.")
    else:
        reason = request.POST.get("reason", "").strip()
        if not reason:
            messages.error(request, "Укажите причину отклонения: судья её увидит.")
            return redirect("judging:review")
        registry.reject(judge, request.user, reason)
        notify.decided(judge, request.build_absolute_uri(reverse("judging:become")))
        messages.success(request, f"{judge}: анкета отклонена.")
    return redirect("judging:review")


@login_required
@require_POST
def check(request, pk):
    item = get_object_or_404(PastCompetition.objects.select_related("judge"), pk=pk)
    if not access.can_review(request.user, item.judge):
        raise PermissionDenied
    form = CheckForm(request.POST, prefix=f"p{pk}")
    if not form.is_valid():
        messages.error(request, "Проверьте уровень и тип.")
        return redirect("judging:review")
    d = form.cleaned_data
    ok = request.POST.get("action") == "confirm"
    if not ok and not d["comment"]:
        messages.error(request, "Напишите, почему старт возвращён.")
        return redirect("judging:review")
    registry.check_past(item, request.user, ok=ok, comment=d["comment"], level=d["level"], kind=d["kind"],
                        official=d["official"])
    if not ok:
        notify.past_returned(item, request.build_absolute_uri(reverse("judging:me")))
    messages.success(request, f"{item}: {'подтверждено' if ok else 'возвращено судье'}.")
    return redirect("judging:review")


@login_required
@require_POST
def invite(request):
    """Приглашение по email (ТЗ 7.2, путь 1): учётная запись без пароля и ссылка задать пароль."""
    from django.contrib.auth import get_user_model
    from django.contrib.auth.tokens import default_token_generator
    from django.core.validators import validate_email
    from django.core.exceptions import ValidationError
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode

    if not access.can_open_review(request.user):
        raise PermissionDenied
    email = request.POST.get("email", "").strip().lower()
    region_ids = access.chair_region_ids(request.user)
    region = Region.objects.filter(pk=request.POST.get("region") or 0).first() if access.is_republic(request.user) \
        else Region.objects.filter(pk__in=region_ids).first()
    try:
        validate_email(email)
    except ValidationError:
        messages.error(request, "Проверьте email.")
        return redirect("judging:review")
    User = get_user_model()
    user = User.objects.filter(email__iexact=email).first() or User.objects.filter(username__iexact=email).first()
    if user is None:
        user = User.objects.create_user(email, email=email)
        user.set_unusable_password()
        user.save()
    link = request.build_absolute_uri(reverse("password_reset_confirm", kwargs={
        "uidb64": urlsafe_base64_encode(force_bytes(user.pk)), "token": default_token_generator.make_token(user)}))
    notify.invite(email, region or "", link)
    messages.success(request, f"Приглашение отправлено на {email}.")
    return redirect("judging:review")
