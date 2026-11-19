"""Инструкции на сайте: /help/predstavitel/, /help/sekretar/, /help/operator/ и их Word-версии.
Ссылок на них в меню нет, страницы закрыты от поисковиков (noindex): их раздают ссылкой."""

from django.http import FileResponse, Http404
from django.shortcuts import render

from .services import guides


def guide(request, slug):
    found = guides.load(slug)
    if found is None:
        raise Http404("Такой инструкции нет")
    title, body = found
    return render(request, "help/guide.html", {"title": title, "body": body, "slug": slug,
                                               "has_docx": guides.docx_path(slug) is not None})


def guide_docx(request, slug):
    path = guides.docx_path(slug)
    if path is None:
        raise Http404("Такой инструкции нет")
    return FileResponse(open(path, "rb"), as_attachment=True, filename=path.name,
                        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
