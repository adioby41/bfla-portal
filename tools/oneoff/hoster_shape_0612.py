"""Только чтение: форма ответов hoster API (ключи и типы, без значений кроме id/имени/ресурсов машины)."""

DRY = True

from apps.analytics import hoster


def shape(x, depth=0):
    if depth > 3:
        return "…"
    if isinstance(x, dict):
        return {k: shape(v, depth + 1) for k, v in list(x.items())[:15]}
    if isinstance(x, list):
        return [shape(x[0], depth + 1), f"len={len(x)}"] if x else []
    return type(x).__name__


orders = hoster._api("GET", "/cloud/orders")
print("ORDERS shape", shape(orders))
pl = orders.get("payload")
lst = pl.get("orders") if isinstance(pl, dict) else pl
for o in lst or []:
    oid = o.get("id")
    print("ORDER", oid, "type", o.get("type") or o.get("serviceType"))
    vm = hoster._api("GET", f"/cloud/orders/{oid}/vm")
    print(" VM shape", shape(vm))
    vpl = vm.get("payload")
    vms = vpl.get("vm") if isinstance(vpl, dict) else vpl
    if isinstance(vms, dict):
        vms = [vms]
    for v in vms or []:
        g = (v.get("resources") or {}).get("general") or {}
        print("  VM", v.get("id"), repr(v.get("name")), v.get("status"), "cpu", g.get("cpu"), "ram", g.get("ram"))
