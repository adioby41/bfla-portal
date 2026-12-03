# Проверка страницы 429 после выкладки: только чтение, 30 лёгких GET.
DRY = True
import urllib.error
import urllib.request
res = []
for _ in range(30):
    req = urllib.request.Request("http://limiter:8080/", headers={"X-Forwarded-For": "203.0.113.91"})
    try:
        urllib.request.urlopen(req, timeout=10).read(); res.append("ok")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        res.append(e.code)
        if e.code == 429:
            print("429 Retry-After", e.headers.get("Retry-After"), "page ok:", "Сайт сейчас перегружен" in body and "location.replace" in body)
            break
print(res)
