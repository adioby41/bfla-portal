"""Раздел «Правила»: переводы правил и руководств WA, EA и WMA для судей. Открыт всем, без входа."""

from django.http import Http404
from django.shortcuts import render

from .services import rules


def rules_index(request):
    q = request.GET.get("q", "").strip()[:100]
    hits = rules.search(q) if q else []
    return render(request, "judging/rules_index.html", {"groups": rules.catalog(), "q": q, "hits": hits})


def rules_doc(request, slug):
    doc = rules.load(slug)
    if doc is None:
        raise Http404("Такого документа нет")
    group = next((title for _, title, slugs in rules.GROUPS if slug in slugs), "")
    return render(request, "judging/rules_doc.html", {"doc": doc, "group": group})
