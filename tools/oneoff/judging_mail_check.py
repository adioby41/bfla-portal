"""Проверка почты: настроен ли SMTP и что с письмом председателю РКС. Только чтение.
DRY = True: ничего не меняет."""

DRY = True

from django.conf import settings
from django.contrib.auth import get_user_model

from apps.jobs.models import OutboxEmail

EMAIL = "athleticsbsupc@gmail.com"
print("EMAIL_BACKEND:", settings.EMAIL_BACKEND)
print("EMAIL_HOST задан:", bool(settings.EMAIL_HOST), "порт", settings.EMAIL_PORT, "SSL", settings.EMAIL_USE_SSL,
      "TLS", settings.EMAIL_USE_TLS)
print("DEFAULT_FROM_EMAIL:", settings.DEFAULT_FROM_EMAIL.split("@")[-1] if "@" in settings.DEFAULT_FROM_EMAIL else settings.DEFAULT_FROM_EMAIL)
for m in OutboxEmail.objects.filter(to__contains=[EMAIL]).order_by("pk"):
    print(f"Письмо #{m.pk}: создано {m.created_at if hasattr(m, 'created_at') else ''}, отправлено {m.sent_at}, "
          f"попыток {m.attempts}, ошибка {m.error[:200]!r}, failed {m.failed}")
print("Всего писем в очереди:", OutboxEmail.objects.count(), "отправлено:",
      OutboxEmail.objects.filter(sent_at__isnull=False).count())
u = get_user_model().objects.filter(email__iexact=EMAIL).first()
print("Учётка:", bool(u), "пароль задан:", bool(u and u.has_usable_password()), "последний вход:", u and u.last_login)
