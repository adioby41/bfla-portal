"""Попытка взлома своими силами: обходим все адреса сайта от имени гостя, представителя чужой команды и
организатора, который не ведёт это соревнование. Ни один закрытый адрес не должен открыться или что-то
изменить, и ни один не должен падать с ошибкой 500."""

import pytest
from django.contrib.auth import get_user_model
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from apps.accounts.models import Organization, Profile
from apps.entries.models import Entry, EntryRow
from apps.protocols.models import HeatEntry
from apps.protocols.services.start_lists import build_start
from tests.test_start_lists import comp  # noqa: F401

# Открыты всем по задумке: публичные страницы, онлайн, вход, инструкции, форма иностранца
PUBLIC_GET = {
    "competitions:home", "competitions:detail", "athletes:registry", "athletes:detail", "athletes:schools",
    "athletes:school", "athletes:coaches", "athletes:coach", "athletes:records", "athletes:veterans", "lynx:online",
    "lynx:online_event", "login", "robots", "help", "help_docx", "live:op_login", "entries:foreign_apply",
    "competitions:callroom_pdf", "competitions:event", "media", "judging:home", "judging:registry", "judging:become",
    "judging:rules", "judging:rules_doc",
    "password_reset", "password_reset_done", "password_reset_confirm", "password_reset_complete",
}
# Не трогаем: выход и админка Django (у неё своя проверка is_staff, её проверяет test_admin_*).
# Вход по коду (2fa) открыт любому вошедшему, но только про свою учётную запись (test_two_factor)
# Кабинет судьи, доска набора и поиск старта для своей книжки тоже только про себя (test_judges_registry,
# test_judging_staffing)
SKIP = {"logout", "live:op_logout", "two_factor", "two_factor_verify", "judging:me", "judging:search", "judging:board"}


def _patterns(resolver=None, prefix=""):
    resolver = resolver or get_resolver()
    for p in resolver.url_patterns:
        if isinstance(p, URLResolver):
            if p.namespace == "admin":
                continue
            ns = f"{prefix}{p.namespace}:" if p.namespace else prefix
            yield from _patterns(p, ns)
        elif isinstance(p, URLPattern) and p.name:
            yield prefix + p.name, p


def _kwargs(pattern, ids):
    names = pattern.pattern.regex.groupindex.keys()
    return {n: ids.get(n, 1) for n in names}


@pytest.fixture
def scene(comp):
    User = get_user_model()
    build_start(comp, seed=1)
    owner = User.objects.create_user("sec-owner", password="x-test-123")
    Profile.objects.create(user=owner, role=Profile.Role.ORGANIZER)
    comp.secretaries.add(owner)
    comp.published = True
    comp.save()
    brest = Entry.objects.get(competition=comp, organization__name="Брестская область")
    row = EntryRow.objects.filter(entry=brest).first()
    item = HeatEntry.objects.filter(entry_row=row).first()
    event = row.event
    ids = {"pk": comp.pk, "competition_id": comp.pk, "event_id": event.pk, "heat_id": item.heat_id,
           "item_id": item.pk, "row_id": row.pk, "athlete_id": row.athlete_id, "run_id": 1, "op_id": 1,
           "group_id": event.age_group_id, "dest": "1", "sort": "name", "slug": "predstavitel",
           "token": "x" * 40, "path": "documents/secret.pdf"}
    rep = User.objects.create_user("rep-minsk", password="x-test-123")
    Profile.objects.create(user=rep, organization=Organization.objects.get(name="г.Минск"))
    stranger = User.objects.create_user("org-other", password="x-test-123")
    Profile.objects.create(user=stranger, role=Profile.Role.ORGANIZER)
    return {"ids": ids, "brest": brest, "rep": rep, "stranger": stranger}


def _url(name, pattern, ids, brest):
    kw = _kwargs(pattern, ids)
    # адреса заявки: подставляем чужую (брестскую) заявку
    if name.startswith("entries:") and "pk" in kw and name not in ("entries:start",):
        kw["pk"] = brest.pk
    return reverse(name, kwargs=kw)


# Свои страницы: кабинет, свои спортсмены, создание своей заявки. Чужого в них нет, это проверяют другие тесты.
OWN = {
    "rep": {"entries:my", "athletes:my", "athletes:add", "athletes:add_template", "athletes:upload", "entries:start"},
    "org": {"entries:my", "competitions:manage", "lynx:monitor", "lynx:test_key", "entries:start"},
}


def _scan(client, scene, who):
    problems = []
    for name, pattern in _patterns():
        if name in SKIP or name in OWN.get(who, ()):
            continue
        url = _url(name, pattern, scene["ids"], scene["brest"])
        for method in ("get", "post"):
            r = getattr(client, method)(url)
            code = r.status_code
            if code >= 500:
                problems.append((method, name, code))
            elif name in PUBLIC_GET:
                continue  # POST на публичную страницу отдаёт ту же страницу и ничего не меняет
            elif code == 200 or (code in (301, 302, 303) and "login" not in r.get("Location", "")):
                problems.append((method, name, code, r.get("Location", "")))
    return problems


@pytest.mark.django_db
def test_guest_cannot_open_or_change_anything(client, scene):
    assert _scan(client, scene, "guest") == []


@pytest.mark.django_db
def test_foreign_representative_cannot_open_or_change_anything(client, scene):
    client.force_login(scene["rep"])
    assert _scan(client, scene, "rep") == []


@pytest.mark.django_db
def test_other_organizer_cannot_manage_foreign_competition(client, scene):
    client.force_login(scene["stranger"])
    assert _scan(client, scene, "org") == []
