"""Судейская коллегия на публичной странице соревнования (ТЗ 5.5), если ГС или коллегия это включили."""

from django import template

register = template.Library()


@register.inclusion_tag("judging/_college.html")
def judging_college(competition):
    from apps.judging.models import Assignment
    cj = getattr(competition, "judging", None)
    if cj is None or not cj.show_college or cj.cancelled:
        return {"rows": []}
    rows = (cj.assignments.filter(status__in=(Assignment.Status.CONFIRMED, Assignment.Status.WORKED), reserve=False)
            .select_related("judge__person", "position").order_by("position__order", "judge__person__last_name"))
    return {"rows": list(rows)}
