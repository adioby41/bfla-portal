"""Инструкции на сайте: /help/predstavitel/, /help/sekretar/, /help/operator/ и их Word-версии.
Ссылок на них в меню нет, страницы закрыты от поисковиков (noindex): их раздают ссылкой."""

from django.http import FileResponse, Http404, HttpResponse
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


# Служебные разделы поисковикам не нужны: вход, кабинеты, заявки, пульт судей, приём Lynx, аналитика.
# Публичные страницы (соревнования, результаты, спортсмены, рекорды) открыты. Адрес админки здесь не пишем:
# он задаётся в .env и не должен попадать в открытый файл.
# Crawl-delay: не чаще запроса в 5 с (Bing и большинство роботов слушают; Google и Яндекс — нет)
ROBOTS = """User-agent: *
Crawl-delay: 5
Disallow: /login/
Disallow: /logout/
Disallow: /admin/
Disallow: /manage/
Disallow: /entries/
Disallow: /my/
Disallow: /op/
Disallow: /lynx/
Disallow: /analytics/
Disallow: /federation/
Disallow: /foreign/
Disallow: /help/
"""


def robots_txt(request):
    response = HttpResponse(ROBOTS, content_type="text/plain; charset=utf-8")
    response["Cache-Control"] = "public, max-age=86400"
    return response
