"""Ссылка «задать пароль» для председателя РКС: почта с сервера не уходит (SMTP не настроен),
поэтому ссылку передаём вручную. Базу не меняет.
DRY = True: ссылка печатается в обоих режимах."""

DRY = True

from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

EMAIL = "athleticsbsupc@gmail.com"
u = get_user_model().objects.get(email__iexact=EMAIL)
print("LINK https://portal.bfla.eu" + reverse("password_reset_confirm", kwargs={
    "uidb64": urlsafe_base64_encode(force_bytes(u.pk)), "token": default_token_generator.make_token(u)}))
print("Логин:", u.username)
