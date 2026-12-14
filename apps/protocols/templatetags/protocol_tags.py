"""Фильтры результатов для страниц сайта."""

from django import template
from django.utils.html import format_html

from apps.protocols.services.result_doc import THOUSANDTHS, hundredths_text

register = template.Library()


@register.filter
def hundredths(value):
    """Время с тысячными как в протоколе: «7.873» → «7.88 (.873)», тысячные серым. Остальное без изменений."""
    text = "" if value is None else str(value)
    m = THOUSANDTHS.match(text)
    if not m:
        return text
    return format_html('{} <span class="muted small">(.{})</span>', hundredths_text(text).split(" (")[0], m["frac"])


@register.inclusion_tag("protocols/_dq_datalist.html")
def dq_datalist():
    """Подсказки для поля «пункт правил»: причины DQ по Техническим правилам WA 2026."""
    from apps.protocols.services.dq_reasons import choices

    return {"reasons": choices()}
