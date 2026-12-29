"""0.26.0: a policy put together as a flow with a regular expression in it, and what stands in a post at a size of its own."""


def day(bed):
    mina = bed.person("mina").sign_in()
    flow(mina)
    sized(mina)


def flow(mina):
    at = "/photos/api/v1/libraries"
    lib = next(x["id"] for x in mina.get(at)["libraries"] if x["name"] == "우리 사진")
    policy = {"start": "shot", "blocks": [
        {"id": "shot", "kind": "ask", "if": {"of": [{"field": "name", "op": "re", "value": r"^Screenshot_(?P<해>\d{4})"}]}, "yes": "screen", "no": "weigh"},
        {"id": "screen", "kind": "folder", "to": "화면/{해}"},
        {"id": "weigh", "kind": "weigh", "rules": [{"kind": "near", "by": "look"}, {"kind": "dated", "same": "day", "slack": "0:1", "how": "must"}], "unsure": "month"},
        {"id": "month", "kind": "folder", "to": "모음/{yyyy}"}]}
    mina.patch(f"{at}/{lib}", {"policy": policy})
    mina.post(f"{at}/{lib}/try", {"policy": mina.get(f"{at}/{lib}/policy")["policy"]})


def sized(mina):
    at = "/blog/api/v1/posts"
    post = f"{at}/{next(p['id'] for p in mina.get(at)['posts'] if p['title'].startswith('첫 글'))}"
    mina.put(post, {"body": "다시, 넓게\n\n![판|wide](plane.html)\n\n![판|600x400](plane.html)\n", "version": mina.get(post)["version"]})
    mina.post(f"{post}/publish")
