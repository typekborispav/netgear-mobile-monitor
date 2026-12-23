"""Ruční ověření mazání SMS na skutečném routeru – JEN se souhlasem uživatele.

Spuštění z kořene repozitáře:
  python tests\\manual\\sms_delete.py --config KOPIE find "NM test 2312"
  python tests\\manual\\sms_delete.py --config KOPIE delete "NM test 2312" [--variant a|b]
  python tests\\manual\\sms_delete.py --config KOPIE delete-at "12/23/26 12:22:55 PM"
  python tests\\manual\\sms_delete.py --config KOPIE read "NM test 2312"

`--config` je KOPIE config.json (heslo je v ní zašifrované DPAPI – dešifruje se
jen pod stejným účtem Windows). Skript běží nad dočasnou APPDATA, do kopie ani
jinam nic nezapisuje a dočasnou složku na konci smaže. Automatické testy ho
nespouští (mluví se skutečným routerem).

Nikdy nevypisuje texty ani odesílatele zpráv: jen počty a u zprávy se
zadaným textem její rxTime a id. `delete` smaže jen tu jednu zprávu, a jen
když je shoda právě jedna; pak ověří, že zmizela a ostatní zůstaly, a zda se
jejich id změnila. Varianta `a` = `netgear.delete_sms` (surový řetězec),
`b` = slovník jako v knihovně eternalegypt.
Exit 0 = smazáno a ostatní všechny zůstaly (u `find` = našlo se).
"""

import argparse
import atexit
import os
import shutil
import sys
import tempfile
import time

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEMP = tempfile.mkdtemp(prefix="nm-sms-")
os.environ["APPDATA"] = TEMP                # PŘED import config
atexit.register(shutil.rmtree, TEMP, True)
sys.path.insert(0, PROJECT)


def _args():
    ap = argparse.ArgumentParser(description="Ruční ověření mazání SMS (skutečný router).")
    ap.add_argument("--config", required=True, help="kopie config.json")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("find", help="najde zprávu s přesně tímto textem").add_argument("text")
    d = sub.add_parser("delete", help="smaže jen zprávu s přesně tímto textem")
    d.add_argument("text")
    d.add_argument("--variant", choices=("a", "b"), default="a")
    sub.add_parser("read", help="označí jako přečtenou jen zprávu s přesně tímto textem"
                   ).add_argument("text")
    t = sub.add_parser("delete-at", help="smaže jen zprávu s přesně tímto rxTime")
    t.add_argument("rxtime")
    t.add_argument("--variant", choices=("a", "b"), default="a")
    return ap.parse_args()


def _delete_b(n, msg_id):
    res = n.session.post(f"{n.BASE_URL}/Forms/config", timeout=15, data={
        "sms.deleteId": msg_id, "err_redirect": "/error.json",
        "ok_redirect": "/success.json", "token": n.sec_token})
    return res.status_code == 200 and not str(res.url or "").endswith("/error.json")


def main():
    args = _args()
    folder = os.path.join(TEMP, "NetgearMonitor")
    os.makedirs(folder)
    shutil.copyfile(args.config, os.path.join(folder, "config.json"))

    import config
    if not os.path.abspath(config.CONFIG_PATH).startswith(os.path.abspath(TEMP)):
        raise RuntimeError("config míří mimo dočasnou složku")
    config.save = lambda values: config.load()      # nic nezapisovat

    import device
    import netgear as n
    import sms
    n.apply_config()
    if not n.login_to_router():
        print(f"přihlášení selhalo: {n.last_login_error}")
        return 2
    data = n.get_model()
    model = device.identify(data)["model"]
    msgs = sms.parse(data, model)
    if msgs is None:
        print("SMS nejsou k dispozici (router je nedal)")
        return 2
    if args.cmd == "delete-at":
        hits = [m for m in msgs if m["time"] == args.rxtime]
    else:
        hits = [m for m in msgs if m["text"] == args.text]
    print(f"model: {model}; zpráv: {len(msgs)}; shod: {len(hits)}")
    for m in hits:
        print(f"  rxTime: {m['time']}  id: {m['id']}")
    if args.cmd == "find":
        return 0 if hits else 1

    if args.cmd == "read":
        if len(hits) != 1 or not hits[0]["id"]:
            print("označuji jen při právě jedné shodě s id – nic neoznačeno")
            return 1
        target = hits[0]
        before = {m["fp"]: m["read"] for m in msgs if m["fp"] != target["fp"]}
        ok = n.mark_sms_read(target["id"])
        print(f"router požadavek přijal: {'ano' if ok else 'ne'}")
        time.sleep(2)
        after = {m["fp"]: m for m in sms.parse(n.get_model(), model) or []}
        done = (after.get(target["fp"]) or {}).get("read") is True
        same = all(fp in after and after[fp]["read"] == r for fp, r in before.items())
        print(f"přečtená: {'ano' if done else 'ne'}")
        print(f"ostatní beze změny: {'ano' if same else 'ne'}")
        return 0 if done and same else 1

    if len(hits) != 1 or not hits[0]["id"]:
        print("mažu jen při právě jedné shodě s id – nic nesmazáno")
        return 1
    target = hits[0]
    before = {m["fp"]: m["id"] for m in msgs if m["fp"] != target["fp"]}
    ok = n.delete_sms(target["id"]) if args.variant == "a" else _delete_b(n, target["id"])
    print(f"router požadavek přijal: {'ano' if ok else 'ne'} (varianta {args.variant})")
    time.sleep(2)
    after = sms.parse(n.get_model(), model)
    if after is None:
        print("po smazání se SMS nepodařilo načíst")
        return 2
    now = {m["fp"]: m["id"] for m in after}
    gone = target["fp"] not in now
    kept = sum(1 for fp in before if fp in now)
    changed = any(now[fp] != mid for fp, mid in before.items() if fp in now)
    print(f"smazáno: {'ano' if gone else 'ne'}")
    print(f"ostatní zůstaly: {kept}/{len(before)}")
    print(f"id ostatních se změnila: {'ano' if changed else 'ne'}")
    return 0 if gone and kept == len(before) else 1


if __name__ == "__main__":
    sys.exit(main())
