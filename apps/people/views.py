"""Экран федерации «Люди портала»: очередь похожих пар, журнал связей, отмена."""

from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.roles import is_federation_admin

from .models import Person, PersonLog, PersonMatch
from .services import linking
from .services.matching import INITIALS, NO_DATE, NO_MIDDLE

# «Мало данных»: пары, где у одной записи чего-то не хватает. Остальное «Похоже».
FEW_DATA = (NO_DATE, NO_MIDDLE, INITIALS)


def _federation(request):
    if not is_federation_admin(request.user):
        raise PermissionDenied("Только для администратора федерации")


def _describe(person: Person) -> list[str]:
    out = []
    for a in person.athletes.select_related("region"):
        out.append(f"Спортсмен · {a.birth_date:%d.%m.%Y} · {a.region}")
    for c in person.coaches.select_related("region"):
        out.append("Тренер" + (f" · {c.birth_date:%d.%m.%Y}" if c.birth_date else " · без даты рождения")
                   + (f" · {c.region}" if c.region else ""))
    return out or ["без ролей"]


@login_required
def people(request):
    _federation(request)
    kind = request.GET.get("kind", "")
    queue = PersonMatch.objects.filter(status=PersonMatch.Status.OPEN).select_related("first", "second")
    if kind == "few":
        queue = queue.filter(reason__in=FEW_DATA)
    elif kind == "similar":
        queue = queue.exclude(reason__in=FEW_DATA)
    pairs = list(queue.order_by("created_at")[:50])
    for m in pairs:
        m.first_roles, m.second_roles = _describe(m.first), _describe(m.second)
        m.few = m.reason in FEW_DATA
    linked = Person.objects.filter(merged_into__isnull=True).annotate(
        n=Count("athletes", distinct=True) + Count("coaches", distinct=True)).filter(n__gt=1).count()
    month_ago = timezone.now() - timedelta(days=30)
    log = list(PersonLog.objects.filter(action__in=[PersonLog.Action.MERGED, PersonLog.Action.UNMERGED,
                                                    PersonLog.Action.UNLINKED])
               .select_related("person", "other", "by")[:30])
    undone = {(e.person_id, e.other_id) for e in log if e.action == PersonLog.Action.UNMERGED}
    for e in log:
        e.can_undo = (e.action == PersonLog.Action.MERGED and e.other and e.other.merged_into_id == e.person_id
                      and (e.person_id, e.other_id) not in undone)
    return render(request, "people/people.html", {
        "pairs": pairs, "kind": kind, "log": log,
        "stats": {
            "linked": linked,
            "open": PersonMatch.objects.filter(status=PersonMatch.Status.OPEN).count(),
            "undone": PersonLog.objects.filter(action__in=[PersonLog.Action.UNMERGED, PersonLog.Action.UNLINKED],
                                               at__gte=month_ago).count(),
        },
    })


@login_required
@require_POST
def decide(request, pk):
    _federation(request)
    m = get_object_or_404(PersonMatch, pk=pk, status=PersonMatch.Status.OPEN)
    same = request.POST.get("action") == "same"
    names = f"{m.first.full_name} и {m.second.full_name}"
    linking.decide(m, same=same, by=request.user)
    messages.success(request, f"{names}: {'связаны в одну карточку' if same else 'отмечено, что это разные люди'}.")
    return redirect(reverse("people:people") + (f"?kind={request.POST['kind']}" if request.POST.get("kind") else ""))


@login_required
@require_POST
def undo(request, pk):
    _federation(request)
    other = get_object_or_404(Person, pk=pk, merged_into__isnull=False)
    linking.unmerge(other, by=request.user)
    messages.success(request, f"Объединение отменено: {other.full_name} снова отдельная карточка.")
    return redirect("people:people")
