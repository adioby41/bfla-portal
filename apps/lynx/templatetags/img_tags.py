"""Размеры картинки для <img>: браузер заранее оставляет место, и страница не дёргается при загрузке."""
from django import template
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def img_size(image):
    """width="…" height="…" для ImageField; если файла нет или он битый, ничего (страница не падает)."""
    try:
        if image and image.width and image.height:
            return format_html('width="{}" height="{}"', image.width, image.height)
    except Exception:  # noqa: BLE001
        pass
    return ""
