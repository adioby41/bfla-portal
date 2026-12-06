"""Почта заработала: пробное письмо на judges@bfla.eu и повторное приглашение председателю РКС.
DRY = True: только показывает настройки, письма не отправляются."""

DRY = True

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.jobs.services import outbox

SITE = "https://portal.bfla.eu"
EMAIL = "athleticsbsupc@gmail.com"
print("EMAIL_BACKEND:", settings.EMAIL_BACKEND, "| HOST:", settings.EMAIL_HOST, settings.EMAIL_PORT,
      "SSL", settings.EMAIL_USE_SSL, "| FROM:", settings.DEFAULT_FROM_EMAIL)
if "smtp" not in settings.EMAIL_BACKEND:
    raise SystemExit("SMTP не настроен: письма не уйдут")
u = get_user_model().objects.get(email__iexact=EMAIL)
link = SITE + reverse("password_reset_confirm", kwargs={
    "uidb64": urlsafe_base64_encode(force_bytes(u.pk)), "token": default_token_generator.make_token(u)})
body = ("Здравствуйте, Александр!\n\n"
        "На портале БФЛА открылся раздел «Судейство». Вам выдана роль председателя РКС: вы подтверждаете "
        "анкеты судей, проверяете их прошлые старты и приглашаете судей.\n\n"
        f"Задайте пароль по ссылке (действует 3 дня):\n{link}\n\n"
        f"Логин: {EMAIL}\nПосле входа: «Коллегия» в шапке раздела {SITE}/judges/\n\n"
        "Если пароль уже задан, просто войдите: ссылка тогда не нужна.")
if DRY:
    print("Пробный прогон: письма не отправлены")
else:
    for to, subj, text in [
        (["judges@bfla.eu", "dziamidzik.d@gmail.com"], "Портал БФЛА: проверка почты", "Пробное письмо: почта портала работает."),
        ([EMAIL], "Портал БФЛА: доступ председателя РКС", body),
    ]:
        m = outbox.queue(to, subj, text)
        print(to, "отправлено" if m.sent_at else f"НЕ отправлено: {m.error}")
