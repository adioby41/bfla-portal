from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from apps.accounts.roles import is_organizer, user_organization
from apps.entries.models import Entry, EntryRow

from .models import Competition

MONTHS = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь",
          "ноябрь", "декабрь"]


def home(request):
    qs = Competition.objects.filter(published=True).prefetch_related("age_groups")
    level = request.GET.get("level", "")
    season = request.GET.get("season", "")
    month = request.GET.get("month", "")
    city = request.GET.get("city", "").strip()
    if level:
        qs = qs.filter(level=level)
    if season:
        qs = qs.filter(season=season)
    if month.isdigit():
        qs = qs.filter(start_date__month=int(month))
    if city:
        qs = qs.filter(city__icontains=city)

    today = timezone.localdate()
    upcoming = [c for c in qs if c.end_date >= today]
    past = sorted((c for c in qs if c.end_date < today), key=lambda c: c.start_date, reverse=True)
    context = {
        "competitions": upcoming,
        "past": past[:10],
        "levels": Competition.Level.choices,
        "seasons": Competition.Season.choices,
        "months": list(enumerate(MONTHS, start=1)),
        "filters": {"level": level, "season": season, "month": month, "city": city},
        "organization": user_organization(request.user),
    }
    return render(request, "competitions/home.html", context)


def detail(request, pk):
    competition = get_object_or_404(Competition.objects.prefetch_related("age_groups"), pk=pk, published=True)
    tab = request.GET.get("tab", "info")
    events = competition.events.select_related("discipline", "age_group")

    show_entered = competition.entries_public or competition.status() != "open" or is_organizer(request.user)
    entered = []
    if tab == "entered" and show_entered:
        entered = (
            EntryRow.objects.filter(entry__competition=competition)
            .exclude(entry__status__in=[Entry.Status.DRAFT, Entry.Status.WITHDRAWN, Entry.Status.REJECTED])
            .exclude(status__in=[EntryRow.Status.REPLACED, EntryRow.Status.REMOVED, EntryRow.Status.REJECTED])
            .select_related("athlete__region", "athlete__region2", "event__discipline", "event__age_group")
            .order_by("event__start_at", "event__discipline__sort_order", "event_id", "athlete__last_name")
        )

    organization = user_organization(request.user)
    my_entry = Entry.objects.filter(competition=competition, organization=organization).first() if organization else None
    teams = (
        competition.entries.exclude(status__in=[Entry.Status.DRAFT, Entry.Status.WITHDRAWN])
        .annotate(n=Count("rows", filter=~Q(rows__status__in=["replaced", "removed"])))
        .select_related("organization")
    )
    days: dict = {}
    for event in events:
        key = timezone.localtime(event.start_at).date() if event.start_at else None
        days.setdefault(key, []).append(event)

    context = {
        "competition": competition,
        "tab": tab,
        "days": days,
        "entered": entered,
        "show_entered": show_entered,
        "organization": organization,
        "my_entry": my_entry,
        "teams": teams,
        "is_organizer": is_organizer(request.user),
    }
    return render(request, "competitions/detail.html", context)
