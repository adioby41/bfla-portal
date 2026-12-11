"""Настройки портала БФЛА. Всё, что зависит от окружения, берётся из env."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(int(default))).strip().lower() in {"1", "true", "yes", "on"}


DEBUG = env_bool("DJANGO_DEBUG", False)
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY or SECRET_KEY in ("dev-insecure-key", "change-me"):
    import sys

    # Боевой сервер без своего ключа не запускается: известным ключом можно подделать сессию.
    # Для разработки (DEBUG) и тестов подставляется учебный ключ.
    if not DEBUG and "pytest" not in sys.modules:
        from django.core.exceptions import ImproperlyConfigured

        raise ImproperlyConfigured("Задайте DJANGO_SECRET_KEY в .env")
    SECRET_KEY = "dev-insecure-key"
ALLOWED_HOSTS = [h for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h]
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o]

# За обратным прокси (Caddy) Django узнаёт про HTTPS из заголовка.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", not DEBUG)
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
# Сессия только в cookie: недоступна скриптам страницы, не уходит с запросами с чужих сайтов
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 14 * 24 * 3600
# Заголовки безопасности (CSP и Permissions-Policy ставит apps.accounts.middleware.SecurityHeadersMiddleware).
# HSTS ставит и Caddy; здесь на случай запуска без него. По http (локально) браузер HSTS не запоминает.
SECURE_HSTS_SECONDS = 0 if DEBUG else 31536000
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
# Адрес админки. На сервере задайте в .env свой, неочевидный (например DJANGO_ADMIN_URL=upr-7f3k2/),
# тогда /admin/ отвечает 404 и боты, перебирающие пароли, её не находят.
ADMIN_URL = os.environ.get("DJANGO_ADMIN_URL", "admin/").strip("/") + "/"
# CSP только наблюдает (Report-Only), а не блокирует: выключатель на случай поломки страниц
CSP_REPORT_ONLY = env_bool("DJANGO_CSP_REPORT_ONLY", False)

INSTALLED_APPS = [
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "channels",
    "apps.accounts",
    "apps.athletes",
    "apps.competitions",
    "apps.entries",
    "apps.protocols",
    "apps.scoring",
    "apps.lynx",
    "apps.live",
    "apps.analytics",
    "apps.people",
    "apps.jobs",
    "apps.judging",
]

MIDDLEWARE = [
    # Первым: время ответа для страницы «Скорость» (/analytics/speed/) считается вместе со всеми остальными слоями
    "apps.analytics.middleware.SpeedMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "apps.accounts.middleware.RequestHygieneMiddleware",
    "apps.accounts.middleware.SecurityHeadersMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.accounts.middleware.TwoFactorMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.accounts.context_processors.roles",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# PostgreSQL, если задан POSTGRES_HOST (Docker), иначе SQLite для локального запуска.
if os.environ.get("POSTGRES_HOST"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("POSTGRES_DB", "bfla"),
            "USER": os.environ.get("POSTGRES_USER", "bfla"),
            "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
            "HOST": os.environ["POSTGRES_HOST"],
            "PORT": os.environ.get("POSTGRES_PORT", "5432"),
            # Пул подключений в каждом процессе сайта: не открывать новое подключение к базе на каждый запрос.
            # 3 процесса daphne × до 10 = до 30 подключений из 100 (max_connections Postgres)
            # jit=off: JIT-компиляция в Postgres 16 включена по умолчанию и срабатывает на запросах с большой оценкой
            # стоимости (реестр спортсменов, поиск): компиляция занимала 0,5 с при 0,2 с самого запроса.
            # Для коротких запросов сайта она только мешает.
            "OPTIONS": {"pool": {"min_size": 2, "max_size": int(os.environ.get("DB_POOL_MAX", "10")), "timeout": 10},
                        "options": "-c jit=off"},
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

REDIS_URL = os.environ.get("REDIS_URL")
# Общий кэш для всех процессов сайта (аналитика, ограничение частоты заявок); без Redis — в памяти процесса
if REDIS_URL:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL,
                          "KEY_PREFIX": "bfla"}}
if REDIS_URL:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {"hosts": [REDIS_URL]},
        }
    }
else:
    CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}

# Пароли хранятся только хешем. Argon2 основной; старые хеши PBKDF2 переводятся на Argon2 при следующем входе.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.ScryptPasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "ru"
TIME_ZONE = "Europe/Minsk"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        if not DEBUG
        else "django.contrib.staticfiles.storage.StaticFilesStorage"
    },
}
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
# Тестовый приёмник Lynx пишет сюда всё, что пришло на порты (apps/lynx/services/capture.py)
# Почта: без EMAIL_HOST письма только пишутся в журнал контейнера и никуда не уходят.
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", False)
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", not EMAIL_USE_SSL)
EMAIL_TIMEOUT = 10
EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend" if EMAIL_HOST else "django.core.mail.backends.console.EmailBackend"
)
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", EMAIL_HOST_USER or "portal@localhost")

# Версия в подвале сайта (см. config/version.py)
from config.version import read_version  # noqa: E402

SITE_VERSION = read_version(BASE_DIR)

# Яндекс Метрика портала (счётчик portal.bfla.eu). В DEBUG (локально) не подключается, если не задан явно в .env.
# Уведомления администратору в Telegram (apps/analytics/health.py): тревога при ошибках и медленной работе, итог дня.
# Без токена выключены. Номер чата можно не задавать: берётся у того, кто последним написал боту.
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
SITE_HOST = os.environ.get("SITE_HOST", "portal.bfla.eu").strip()   # адрес сайта для вебхука Telegram
# hoster API (apps/analytics/hoster.py): ядра, память, расход и перезагрузка сервера из бота. Ключи постоянные,
# работают только с IP сервера. Без ключей выключено.
HOSTER_ACCESS_KEY = os.environ.get("HOSTER_ACCESS_KEY", "").strip()
HOSTER_SECRET_KEY = os.environ.get("HOSTER_SECRET_KEY", "").strip()
HOSTER_VM_NAME = os.environ.get("HOSTER_VM_NAME", "bfla-portal").strip()
YANDEX_METRIKA_ID = os.environ.get("YANDEX_METRIKA_ID", "" if DEBUG else "114215885").strip()

LYNX_LOG_DIR = Path(os.environ.get("LYNX_LOG_DIR", BASE_DIR / "lynx_logs"))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Статика с хешем в имени (ManifestStaticFilesStorage) кешируется браузером на год
WHITENOISE_MAX_AGE = 31536000

LOGIN_URL = "login"
# Второй фактор обязателен для председателей РКС и регКС, членов РКС и администраторов: без него эти роли
# не действуют. Включается после того, как все они настроят код (страница /2fa/).
TWO_FACTOR_ENFORCE = env_bool("TWO_FACTOR_ENFORCE", False)
LOGIN_REDIRECT_URL = "entries:my"
LOGOUT_REDIRECT_URL = "competitions:home"
