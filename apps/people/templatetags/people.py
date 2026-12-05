from django import template

register = template.Library()


@register.inclusion_tag("people/_also.html")
def also_on_portal(obj):
    """Другие роли того же человека: спортсмен, тренер (а дальше судья)."""
    person = getattr(obj, "person", None)
    items = []
    if person:
        from apps.athletes.models import Athlete
        for a in person.athletes.exclude(status=Athlete.Status.GUEST):
            if a != obj:
                items.append(("Спортсмен", "athletes:detail", a.pk, a.full_name))
        for c in person.coaches.all():
            if c != obj:
                items.append(("Тренер", "athletes:coach", c.pk, str(c)))
    return {"items": items}
