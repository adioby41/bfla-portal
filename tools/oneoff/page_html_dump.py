# Только чтение: печатает HTML страниц сайта (для проверки вёрстки без доступа к сайту снаружи).
import base64
from django.test import Client

DRY = True

for url in ["/competitions/6/?tab=info", "/competitions/"]:
    r = Client(HTTP_HOST="portal.bfla.eu").get(url, secure=True)
    print("PAGE", url, r.status_code)
    print("B64", base64.b64encode(r.content).decode())
