# Только чтение: проверка безопасности боевого сервера. Ничего не меняет в базе и на диске.
# Печатает настройки (без секретов), версии пакетов, способ хранения паролей и заголовки ответов сайта.
import importlib.metadata as md
import ssl
import urllib.error
import urllib.request
from collections import Counter

from django.conf import settings
from django.contrib.auth import get_user_model

DRY = True

print("== Настройки")
for name in ("DEBUG", "SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE", "ALLOWED_HOSTS", "CSRF_TRUSTED_ORIGINS",
             "SECURE_PROXY_SSL_HEADER", "SESSION_COOKIE_AGE"):
    print(name, "=", getattr(settings, name, None))
print("SECRET_KEY задан и не учебный:", settings.SECRET_KEY not in ("", "dev-insecure-key", "change-me"),
      "длина", len(settings.SECRET_KEY))
print("EMAIL_HOST задан:", bool(settings.EMAIL_HOST))
import os  # noqa: E402

admin_env = os.environ.get("DJANGO_ADMIN_URL", "")
# Сам адрес не печатаем: лог запуска видят все, у кого есть доступ к репозиторию
print("DJANGO_ADMIN_URL в окружении:", "не задан" if not admin_env else
      ("задан, но стандартный admin/" if admin_env.strip("/") == "admin" else "задан, нестандартный"))
print("ADMIN_URL в настройках (код с #78):", "есть" if hasattr(settings, "ADMIN_URL") else "нет, код без #78")
print("CSP_REPORT_ONLY:", getattr(settings, "CSP_REPORT_ONLY", "нет в коде"))

print("== Пакеты в контейнере")
for pkg in ("Django", "channels", "channels-redis", "daphne", "Twisted", "whitenoise", "Pillow", "weasyprint",
            "openpyxl", "psycopg", "redis", "pypdf", "argon2-cffi", "asgiref", "autobahn", "cryptography",
            "pyOpenSSL", "sqlparse", "fonttools", "tinycss2"):
    try:
        print(pkg, md.version(pkg))
    except md.PackageNotFoundError:
        print(pkg, "-")

print("== Пользователи")
User = get_user_model()
print("всего", User.objects.count(), "активных", User.objects.filter(is_active=True).count())
print("superuser", User.objects.filter(is_superuser=True, is_active=True).count(),
      "staff", User.objects.filter(is_staff=True, is_active=True).count())
algos = Counter((u.password.split("$", 1)[0] if "$" in u.password else ("unusable" if u.password.startswith("!") else "plain/other"))
                for u in User.objects.only("password"))
print("хеши паролей:", dict(algos))

print("== Ответы сайта снаружи")
ctx = ssl.create_default_context()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


opener = urllib.request.build_opener(NoRedirect, urllib.request.HTTPSHandler(context=ctx))
SHOW = ("Location", "Strict-Transport-Security", "Content-Security-Policy", "X-Frame-Options",
        "X-Content-Type-Options", "Referrer-Policy", "Cross-Origin-Opener-Policy", "Permissions-Policy",
        "Access-Control-Allow-Origin", "Access-Control-Allow-Credentials", "Server", "Set-Cookie")


def probe(url, method="GET", headers=None):
    req = urllib.request.Request(url, method=method, headers={"User-Agent": "bfla-selfcheck", **(headers or {})})
    try:
        r = opener.open(req, timeout=15)
        code, hdrs = r.status, r.headers
    except urllib.error.HTTPError as e:
        code, hdrs = e.code, e.headers
    except Exception as e:  # noqa: BLE001
        print(method, url, "ОШИБКА", type(e).__name__, e)
        return
    print(method, url, code)
    for h in SHOW:
        for v in hdrs.get_all(h) or []:
            if h == "Set-Cookie":
                v = v.split("=", 1)[0] + "=…; " + "; ".join(p.strip() for p in v.split(";")[1:])
            print("   ", h + ":", v[:300])


for url in ("http://portal.bfla.eu/", "https://portal.bfla.eu/", "https://portal.bfla.eu/login/",
            "https://portal.bfla.eu/admin/", "https://portal.bfla.eu/admin/login/",
            "https://portal.bfla.eu/media/documents/x.pdf", "https://portal.bfla.eu/.env",
            "https://portal.bfla.eu/.git/config", "https://portal.bfla.eu/static/../config/settings.py",
            "https://portal.bfla.eu/nonexistent-page-404/", "https://portal.bfla.eu/robots.txt",
            "http://vote.bfla.eu/", "https://vote.bfla.eu/", "https://vote.bfla.eu/api/admin",
            "https://life.dziamidzik.online/"):
    probe(url)
probe("https://portal.bfla.eu/", headers={"Origin": "https://evil.example"})
probe("https://portal.bfla.eu/login/", method="OPTIONS",
      headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
probe("https://portal.bfla.eu/", headers={"Host": "evil.example"})
