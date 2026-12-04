"""Включение второго фактора для админки: QR-код для приложения и проверка первого кода."""

import qrcode
import qrcode.image.svg
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django_otp.plugins.otp_totp.models import TOTPDevice

DEVICE_NAME = "Приложение"


def qr_svg(text: str) -> str:
    """QR-код строкой SVG: без картинок на диске и сторонних сервисов (секрет не уходит наружу)."""
    image = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=2)
    return image.to_string(encoding="unicode")


def _token(request) -> str:
    return (request.POST.get("token") or "").strip().replace(" ", "")


@never_cache
@login_required
def setup(request):
    """Страница сотрудника с доступом к админке: включить или выключить второй фактор."""
    user = request.user
    if not user.is_staff:
        raise PermissionDenied
    confirmed = TOTPDevice.objects.filter(user=user, confirmed=True).first()

    if confirmed:
        if request.method == "POST" and request.POST.get("action") == "disable":
            if confirmed.verify_token(_token(request)):
                TOTPDevice.objects.filter(user=user).delete()
                messages.success(request, "Второй фактор выключен.")
                return redirect("twofa")
            messages.error(request, "Код не подошёл. Выключить можно только с верным кодом из приложения.")
        return render(request, "accounts/twofa.html", {"enabled": True})

    device = TOTPDevice.objects.filter(user=user, confirmed=False).first()
    if device is None:
        device = TOTPDevice.objects.create(user=user, name=DEVICE_NAME, confirmed=False)
    if request.method == "POST" and request.POST.get("action") == "enable":
        if device.verify_token(_token(request)):
            device.confirmed = True
            device.save(update_fields=["confirmed"])
            from django_otp import login as otp_login

            otp_login(request, device)  # в этой сессии код уже введён
            messages.success(request, "Второй фактор включён. Теперь вход в админку только с кодом из приложения.")
            return redirect("twofa")
        messages.error(request, "Код не подошёл. Проверьте время на телефоне и введите свежий код.")
    secret = device.config_url.split("secret=", 1)[1].split("&", 1)[0]
    return render(request, "accounts/twofa.html", {
        "enabled": False, "qr": qr_svg(device.config_url),
        "secret": " ".join(secret[i:i + 4] for i in range(0, len(secret), 4)),
    })
