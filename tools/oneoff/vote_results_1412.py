"""Только чтение: сводные итоги голосования vote.bfla.eu (без списка голосовавших и IP) по просьбе Димы, 14.12.2026."""
import base64, json, os, urllib.request
DRY = True
pw = os.environ.get("VOTE_ADMIN_PASSWORD", "")
req = urllib.request.Request("http://vote-api:8091/api/admin?format=json", headers={"Authorization": "Basic " + base64.b64encode(("admin:" + pw).encode()).decode()})
r = json.load(urllib.request.urlopen(req, timeout=20))
print("ПОЛЬЗОВАТЕЛЕЙ", r["users"], "ГОЛОСОВАЛИ", r["voters"], "IP_С_5+_АККАУНТАМИ", len(r["busy_ips"]), "МАКС_АККАУНТОВ_С_IP", max([b["accounts"] for b in r["busy_ips"]] or [0]))
for n in r["nominations"]:
    print("НОМ|" + n["title"] + "|" + str(n["total"]) + "|" + "; ".join(f'{x["name"]} {x["votes"]} ({x["percent"]}%)' for x in n["nominees"]))
