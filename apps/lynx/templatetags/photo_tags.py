"""Подписи на фото (наложение): фамилия заглавными, имя как есть."""

from django import template

register = template.Library()


@register.filter
def last_name(value: str) -> str:
    parts = (value or "").split(maxsplit=1)
    return parts[0] if parts else ""


@register.filter
def first_names(value: str) -> str:
    parts = (value or "").split(maxsplit=1)
    return parts[1] if len(parts) > 1 else ""
