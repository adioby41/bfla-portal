"""Председатель РКС: учётная запись, роль rks_chair и письмо-приглашение (задать пароль).
DRY = True: всё откатывается, письмо не отправляется."""

DRY = True

from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.accounts.services import grants
from apps.jobs.services import outbox

EMAIL = "athleticsbsupc@gmail.com"
LAST, FIRST = "Терлюкевич", "Александр"
SITE = "https://portal.bfla.eu"


class Rollback(Exception):
    pass


User = get_user_model()
try:
    with transaction.atomic():
        user = User.objects.filter(email__iexact=EMAIL).first() or User.objects.filter(username__iexact=EMAIL).first()
        print("Учётная запись уже есть" if user else "Новая учётная запись")
        if user is None:
            user = User.objects.create_user(EMAIL, email=EMAIL, first_name=FIRST, last_name=LAST)
            user.set_unusable_password()
            user.save()
        g = grants.grant(user, "rks_chair", note="председатель РКС, по решению Димы 06.12.2026")
        print(f"Роль: {g}")
        print(f"Действующих председателей РКС: {grants.active().filter(role='rks_chair').count()}")
        if DRY:
            raise Rollback
        link = SITE + reverse("password_reset_confirm", kwargs={
            "uidb64": urlsafe_base64_encode(force_bytes(user.pk)), "token": default_token_generator.make_token(user)})
        body = (f"Здравствуйте, {FIRST}!\n\n"
                "На портале БФЛА открылся раздел «Судейство». Вам выдана роль председателя РКС: вы подтверждаете "
                "анкеты судей, проверяете их прошлые старты и приглашаете судей.\n\n"
                f"Задайте пароль по ссылке (действует 3 дня):\n{link}\n\n"
                f"Логин: {EMAIL}\nПосле входа раздел «Коллегия» в шапке сайта: {SITE}/judges/review/")
        transaction.on_commit(lambda: outbox.queue([EMAIL], "Портал БФЛА: доступ председателя РКС", body))
except Rollback:
    print("Пробный прогон: откатено, письмо не отправлено")
else:
    from apps.jobs.models import OutboxEmail
    m = OutboxEmail.objects.filter(to__contains=[EMAIL]).order_by("-pk").first()
    print(f"Письмо: {'отправлено' if m and m.sent_at else 'в очереди на повтор: ' + (m.error if m else 'нет')}")
