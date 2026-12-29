"""0.29.0: many folders set at once, and a policy whose texts have braces in them, which were letters then like any other."""


def day(bed):
    mina, sora = bed.person("mina").sign_in(), bed.person("sora").sign_in()
    at = "/photos/api/v1/libraries"
    libs = {x["name"]: x["id"] for x in mina.get(at)["libraries"]}
    own, team = (f"{at}/{libs[x]}" for x in ("우리 사진", "답사"))
    some = [f["path"] for f in mina.get(own)["folders"] if f["path"]]
    mina.patch(own, {"leave": some[:3]})
    braces(mina, team)
    shelf = f"{at}/{next(x['id'] for x in sora.get(at)['libraries'] if x['name'] == '책장')}"
    sora.patch(shelf, {"books": ["만화", "스캔"]})


def braces(mina, team):
    policy = {"start": "a", "blocks": [
        {"id": "a", "kind": "ask", "if": {"any": True, "of": [{"field": "name", "op": "has", "value": "{원본}"}, {"field": "name", "op": "like", "value": "{*}.jpg"}]}, "yes": "put", "no": "b"},
        {"id": "b", "kind": "ask", "if": {"of": [{"field": "name", "op": "re", "value": r"^(?P<기기>[a-z]+)_{기기}_(\d{4})"}]}, "yes": "by", "no": "w"},
        {"id": "put", "kind": "folder", "to": "원본/{yyyy}", "then": "w"},
        {"id": "by", "kind": "folder", "to": "기기/{기기}/{2}"},
        {"id": "w", "kind": "weigh", "rules": [{"kind": "dated", "same": "day", "slack": "0:1", "how": "must"}, {"kind": "near", "by": "look", "if": {"of": [{"field": "name", "op": "starts", "value": "{"}]}}], "level": "0.3", "unsure": ""}]}
    mina.patch(team, {"policy": policy})
    mina.post(f"{team}/try", {"policy": mina.get(f"{team}/policy")["policy"]})
