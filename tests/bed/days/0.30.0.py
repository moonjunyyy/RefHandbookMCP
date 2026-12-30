"""0.30.0: variables in the photo policy: caught in one block and put into those below it, compared, made; braces that are letters."""


def day(bed):
    mina, sora = bed.person("mina").sign_in(), bed.person("sora").sign_in()
    at = "/photos/api/v1/libraries"
    shelf = f"{at}/{next(x['id'] for x in sora.get(at)['libraries'] if x['name'] == '책장')}"
    caught = {"of": [{"field": "name", "op": "re", "value": r"^(?P<제목>.+?)\s*(\d+)권"}, {"field": "name", "op": "hasnt", "value": "{{원본}}"}]}
    policy = {"start": "a", "blocks": [
        {"id": "a", "kind": "ask", "if": caught, "yes": "ten", "no": "rest"},
        {"id": "ten", "kind": "make", "name": "묶음", "how": "sum", "sum": "({2} - 1) // 10 * 10 + 1", "then": "first"},
        {"id": "first", "kind": "ask", "if": {"of": [{"field": "value", "what": "묶음", "op": "same", "value": "1"}]}, "yes": "one", "no": "many"},
        {"id": "one", "kind": "folder", "to": "만화/{제목}"},
        {"id": "many", "kind": "folder", "to": "만화/{제목}/{묶음:3}"},
        {"id": "rest", "kind": "folder", "to": "그 밖/{yyyy}"},
        {"id": "loose", "kind": "make", "name": "안_쓰는_것", "how": "replace", "text": "{제목}", "find": r"\s+", "with": "", "then": "rest"}]}  # nothing leads to it
    sora.patch(shelf, {"policy": policy})
    sora.post(f"{shelf}/try", {"policy": sora.get(f"{shelf}/policy")["policy"]})
    team = f"{at}/{next(x['id'] for x in mina.get(at)['libraries'] if x['name'] == '답사')}"
    mina.patch(team, {"policy": mina.get(f"{team}/policy")["policy"]})  # opened and kept as it reads now
