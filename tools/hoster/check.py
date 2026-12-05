"""Проверка ключей hoster API с сервера портала: только чтение.

Ключи берутся из переменных HOSTER_ACCESS_KEY и HOSTER_SECRET_KEY.
Получает токен, читает список облачных заказов и машин (ядра, память, статус).
Никаких действий над сервером (start/stop/reboot) не делает. Токены не печатает.
"""
import json
import os
import urllib.error
import urllib.request

BASE = "https://serviceapi.hoster.by"


def call(method, path, headers):
    req = urllib.request.Request(BASE + path, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            body = json.load(e)
        except Exception:
            body = {}
        return e.code, body


def short(body):
    return {k: body.get(k) for k in ("httpCode", "statusCode", "codeList")}


ak = os.environ.get("HOSTER_ACCESS_KEY", "").strip()
sk = os.environ.get("HOSTER_SECRET_KEY", "").strip()
print("Ключи заданы:", bool(ak), bool(sk))
code, body = call("POST", "/service/account/create/token", {"Access-Key": ak, "Secret-Key": sk})
print("Токен:", code, short(body))
tok = (body.get("payload") or {}).get("accessToken")
if not tok:
    raise SystemExit("Токен не получен")
h = {"Access-Token": tok}
code, body = call("GET", "/token/info/access", h)
print("Права токена:", code, json.dumps(body.get("payload"), ensure_ascii=False)[:800])
code, body = call("GET", "/cloud/orders", h)
print("Облачные заказы:", code, short(body))
payload = body.get("payload") or {}
orders = payload.get("orders", payload) if isinstance(payload, dict) else payload
print(json.dumps(orders, ensure_ascii=False)[:1500])
ids = []
if isinstance(orders, list):
    ids = [o.get("id") for o in orders if isinstance(o, dict)]
elif isinstance(orders, dict):
    ids = [v.get("id", k) if isinstance(v, dict) else k for k, v in orders.items()]
for oid in ids[:5]:
    code, body = call("GET", f"/cloud/orders/{oid}/vm", h)
    print(f"Машины заказа {oid}:", code, short(body))
    print(json.dumps(body.get("payload"), ensure_ascii=False)[:2000])
