"""0.37.0: money written on the budget's own page: a line and a plan into notes a person keeps in a form of their own, a new month begun
from the last; and the budget among their apps."""


def day(bed):
    mina = bed.person("mina").sign_in()
    prefs = "/apps/site/api/store/prefs"
    had = mina.get(prefs)
    mina.put(prefs, {**had, "apps": [*had["apps"], "budget"]})
    at = "/budget/api/v1"
    it = {"vault": mina.get("/vault/api/v1/vaults")["vaults"][0]["id"], "folder": "살림", "today": "2026-12-30"}
    mina.post(f"{at}/rows", {**it, "rows": [{"day": "2026-12-12", "category": "식비", "what": "점심", "amount": "11000", "side": "out"}]})
    mina.put(f"{at}/plan", {**it, "at": "2026-12", "span": "month", "category": "식비", "amount": "400000", "side": "out"})
    mina.post(f"{at}/month", {**it, "at": "2027-01"})
