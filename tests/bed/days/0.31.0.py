"""0.31.0: a day on one page: how much one may hold, what is left of it put off at once; a policy that names folders, what is
said of folders, and places in books — all of which goes with a folder when the files' pages rename it, from 0.32.0 on."""


def day(bed):
    mina, sora = bed.person("mina").sign_in(), bed.person("sora").sign_in()
    mina.put("/apps/today/api/store/calendar.week.limit", 6)
    todos = "/calendar/api/v1/tasks"
    left = [t for t in mina.get(todos)["tasks"] if not t["done"] and not t.get("parent") and not t.get("rrule")]
    mina.post(f"{todos}/several", {"changes": [{"id": t["id"], "day": "2026-12-30"} for t in left]})
    folders(mina, sora)


def folders(mina, sora):
    at = "/photos/api/v1/libraries"
    libs = {x["name"]: x["id"] for x in mina.get(at)["libraries"]}
    own = f"{at}/{libs['우리 사진']}"
    some = [f["path"] for f in mina.get(own)["folders"] if f["path"]]
    policy = {"start": "a", "blocks": [
        {"id": "a", "kind": "ask", "if": {"of": [{"field": "name", "op": "re", "value": r"^(?P<제목>.+?) (?P<권>\d+)권"}]}, "yes": "m", "no": "w"},
        {"id": "m", "kind": "make", "how": "sum", "name": "묶음", "sum": "({권} - 1) // 10 * 10 + 1", "then": "q"},
        {"id": "q", "kind": "ask", "if": {"of": [{"field": "there", "op": "is", "value": some[0] + "/{제목}"}, {"field": "folder", "op": "in", "value": some[0]}]}, "yes": "f", "no": "w"},
        {"id": "f", "kind": "folder", "to": some[0] + "/{제목}/{묶음:3}권부터"},
        {"id": "w", "kind": "weigh", "rules": [{"kind": "named", "text": "{제목}", "how": "much"}, {"kind": "near", "by": "look"}], "level": "0", "unsure": ""}]}
    mina.patch(own, {"policy": policy})
    shelf = f"{at}/{next(x['id'] for x in sora.get(at)['libraries'] if x['name'] == '책장')}"
    book = next(f for f in sora.get(shelf)["folders"] if f["n"] > 2)
    page = sora.post(f"{shelf}/find", {"folder": book["path"], "order": "name"})["photos"][1]
    sora.put(f"{shelf}/reading", {"folder": book["path"], "page": page["name"], "at": 1, "of": book["n"]})
