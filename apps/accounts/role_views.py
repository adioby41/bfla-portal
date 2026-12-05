"""Экран «Роли и доступ»: одна таблица ролей портала, выдача и снятие роли."""

from datetime import timedelta

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Organization, Region, RoleGrant
from .services import grants
from .services import role_rules as rules


def _granter(request) -> set[str]:
    roles = grants.active_roles(request.user)
    if not (request.user.is_superuser or roles & {rules.ADMIN, rules.RKS_CHAIR}):
        raise PermissionDenied("Роли выдают администратор и председатель РКС")
    return roles | ({rules.ADMIN} if request.user.is_superuser else set())


def find_user(text: str):
    text = text.strip()
    if not text:
        return None
    User = get_user_model()
    found = list(User.objects.filter(Q(username__iexact=text) | Q(email__iexact=text))[:2])
    if len(found) == 1:
        return found[0]
    parts = text.split()
    if len(parts) >= 2:
        found = list(User.objects.filter(last_name__iexact=parts[0], first_name__iexact=parts[1])[:2])
        if len(found) == 1:
            return found[0]
    return None


class GrantForm(forms.Form):
    who = forms.CharField(label="Человек", help_text="Логин, e-mail или «Фамилия Имя» учётной записи")
    role = forms.ChoiceField(label="Роль")
    region = forms.ModelChoiceField(Region.objects.exclude(kind=Region.Kind.COUNTRY), label="Регион", required=False)
    organization = forms.ModelChoiceField(Organization.objects.order_by("name"), label="Организация",
                                          required=False)
    competition = forms.ModelChoiceField(None, label="Соревнование", required=False)
    valid_to = forms.DateField(label="По", required=False, widget=forms.DateInput(attrs={"type": "date"}))

    def __init__(self, *args, allowed=(), **kwargs):
        super().__init__(*args, **kwargs)
        from apps.competitions.models import Competition
        self.fields["role"].choices = [(v, label) for v, label in RoleGrant.Role.choices if v in allowed]
        since = timezone.localdate() - timedelta(days=30)
        self.fields["competition"].queryset = Competition.objects.filter(start_date__gte=since).order_by("start_date")

    def clean_who(self):
        u = find_user(self.cleaned_data["who"])
        if u is None:
            raise forms.ValidationError("Учётная запись не найдена или найдено несколько: уточните логин или e-mail")
        return u


@login_required
def roles(request):
    actor = _granter(request)
    # Три прежние роли портала пока меняются в профиле пользователя: Profile.role остаётся до конца этапа 1
    allowed = [v for v, _ in RoleGrant.Role.choices if rules.can_grant(actor, v) and v not in rules.LEGACY]
    form = GrantForm(request.POST or None, allowed=allowed)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        field = rules.scope_field(d["role"])
        scope = {k: d[k] for k in ("region", "organization", "competition") if k == field}
        try:
            g = grants.grant(d["who"], d["role"], by=request.user, valid_to=d["valid_to"],
                             note="выдана на экране «Роли и доступ»", **scope)
        except grants.GrantError as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(request, f"Роль выдана: {g}.")
            return redirect("roles")
    role = request.GET.get("role", "")
    rows = grants.active().select_related("user", "region", "organization", "competition")
    if role:
        rows = rows.filter(role=role)
    rows = list(rows.order_by("user__last_name", "user__username", "role")[:500])
    return render(request, "accounts/roles.html", {
        "form": form, "rows": rows, "role": role, "roles": RoleGrant.Role.choices,
        "scope_of": {v: rules.scope_field(v) or "" for v, _ in RoleGrant.Role.choices},
        "needs_2fa": rules.NEEDS_2FA,
    })


@login_required
@require_POST
def revoke(request, pk):
    actor = _granter(request)
    g = get_object_or_404(RoleGrant, pk=pk, revoked_at__isnull=True)
    if not rules.can_grant(actor, g.role):
        raise PermissionDenied("Эту роль вы снять не можете")
    if g.role in rules.LEGACY:
        messages.error(request, "Эта роль портала меняется в профиле пользователя (админка), пока идёт перенос.")
        return redirect("roles")
    grants.revoke(g, by=request.user, note="снята на экране «Роли и доступ»")
    messages.success(request, f"Роль снята: {g}.")
    return redirect("roles")
