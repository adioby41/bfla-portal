"""Постраничный вывод с номерами страниц: 1 … 4 5 [6] 7 8 … 20."""

from django.core.paginator import Paginator


def paginate(request, queryset, size: int):
    page = Paginator(queryset, size).get_page(request.GET.get("page"))
    page.numbers = list(page.paginator.get_elided_page_range(page.number, on_each_side=2, on_ends=1))
    return page
