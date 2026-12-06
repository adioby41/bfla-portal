"""Сервер портала у hoster.by через hoster API (https://serviceapi.hoster.by).

Что умеет API хостера для облака: посмотреть машину (ядра, память, статус, расход денег) и питание
(включить, выключить, перезагрузить). Сменить ядра и память через API нельзя: это делается в личном
кабинете hoster.by, по команде Димы.

Ключи HOSTER_ACCESS_KEY и HOSTER_SECRET_KEY (постоянные, привязаны к IP сервера) кладёт выкладка в .env.
Без ключей всё здесь молча выключено."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

from django.conf import settings
from django.core.cache import cache

log = logging.getLogger(__name__)

BASE = "https://serviceapi.hoster.by"
TOKEN_KEY = "hoster:token"
VM_KEY = "hoster:vm"
VM_TTL = 10 * 60          # ресурсы меняются редко: спрашиваем хостера не чаще раза в 10 минут
GB = 1024 ** 3


class HosterError(Exception):
    pass


def enabled() -> bool:
    return bool(_keys()[0] and _keys()[1])


def _keys() -> tuple[str, str]:
    return (getattr(settings, "HOSTER_ACCESS_KEY", "") or "", getattr(settings, "HOSTER_SECRET_KEY", "") or "")


def _request(method: str, path: str, headers: dict) -> dict:
    req = urllib.request.Request(BASE + path, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read())
        except ValueError:
            body = {}
        raise HosterError(f"{e.code} {body.get('codeList') or ''}".strip()) from None
    except (OSError, ValueError) as e:
        raise HosterError(str(e)) from None


def _token(fresh: bool = False) -> str:
    tok = None if fresh else cache.get(TOKEN_KEY)
    if tok:
        return tok
    ak, sk = _keys()
    payload = _request("POST", "/service/account/create/token", {"Access-Key": ak, "Secret-Key": sk}).get("payload") or {}
    tok = payload.get("accessToken")
    if not tok:
        raise HosterError("хостер не выдал токен")
    cache.set(TOKEN_KEY, tok, 50 * 60)
    return tok


def _api(method: str, path: str) -> dict:
    try:
        return _request(method, path, {"Access-Token": _token()})
    except HosterError as e:
        if not str(e).startswith("401"):
            raise
        return _request(method, path, {"Access-Token": _token(fresh=True)})   # токен истёк: берём новый


def parse_vm(vm: dict, order_id) -> dict:
    """Ответ хостера → то, что показываем: ядра, память в ГБ, статус, расход в BYN."""
    general = ((vm.get("resources") or {}).get("general") or {})
    spend = vm.get("consumption") or {}
    return {"order": int(order_id), "id": int(vm["id"]), "name": vm.get("name", ""), "status": vm.get("status", ""),
            "cpu": int(general.get("cpu") or 0), "ram_gb": round((general.get("ram") or 0) / GB, 1),
            "hour": spend.get("hour"), "month": spend.get("month")}


def find_vm() -> dict:
    """Машина портала: по имени HOSTER_VM_NAME (bfla-portal) во всех облачных заказах."""
    name = getattr(settings, "HOSTER_VM_NAME", "bfla-portal")
    orders = _api("GET", "/cloud/orders").get("payload") or []
    if isinstance(orders, dict):            # настоящий ответ хостера: {"payload": {"orders": [...]}}
        orders = orders.get("orders") or []
    for order in orders if isinstance(orders, list) else []:
        vms = (_api("GET", f"/cloud/orders/{order['id']}/vm").get("payload") or {}).get("vm") or []
        for vm in vms:
            if vm.get("name") == name:
                return parse_vm(vm, order["id"])
    raise HosterError(f"не нашёл сервер «{name}» в заказах")


def vm_info(cached: bool = True) -> dict | None:
    """Ядра, память, статус и расход сервера портала. None, если ключей нет или хостер не ответил."""
    if not enabled():
        return None
    info = cache.get(VM_KEY) if cached else None
    if info:
        return info
    try:
        info = find_vm()
    except HosterError:
        log.warning("hoster: не получили данные сервера", exc_info=True)
        return None
    cache.set(VM_KEY, info, VM_TTL)
    return info


def reboot(info: dict) -> str:
    """Мягкая перезагрузка сервера портала (как кнопка «Перезагрузить» в кабинете). Ответ хостера коротко."""
    body = _api("PATCH", f"/cloud/orders/{info['order']}/vm/{info['id']}/reboot")
    cache.delete(VM_KEY)
    return ", ".join((body.get("codeList") or {}).get("success") or []) or body.get("statusCode", "")


def recommend(info: dict) -> tuple[int, int]:
    """Сколько поставить при перегрузке: +2 ядра, памяти не меньше, чем ядер (4/4 → 6/6, 6/6 → 8/8)."""
    cpu = info["cpu"] + 2
    return cpu, max(int(info["ram_gb"] + 0.5), cpu)


def _money(x) -> str:
    return f"{x:.2f}".replace(".", ",") if isinstance(x, (int, float)) else "?"


def _gb(x) -> str:
    return f"{x:g}".replace(".", ",")


def summary(info: dict) -> str:
    status = {"on": "включён", "off": "выключен"}.get(info["status"], info["status"])
    return (f"Сервер {info['name']} у hoster.by: {status}, {info['cpu']} ядер, {_gb(info['ram_gb'])} ГБ памяти.\n"
            f"Стоит {_money(info['hour'])} BYN в час, около {_money(info['month'])} BYN в месяц.")


def advice(info: dict | None) -> str:
    """Строка-совет к тревоге о перегрузке."""
    if not info:
        return "Ядра и память меняются в кабинете hoster.by: напишите Claude «добавь ядра»."
    cpu, ram = recommend(info)
    return (f"Сейчас {info['cpu']} ядер / {_gb(info['ram_gb'])} ГБ. Рекомендую {cpu} ядер / {ram} ГБ: "
            f"напишите Claude «поставь {cpu}/{ram}», он поменяет в кабинете hoster.by после вашего «да».")
