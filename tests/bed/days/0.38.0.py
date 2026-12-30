"""0.38.0: the main page asked to have six columns, with an arrangement made by hand at the five it had; and a photo folder's policy
changed on its page, which lays every flow out itself."""


def day(bed):
    mina = bed.person("mina").sign_in()
    prefs = "/apps/site/api/store/prefs"
    had = mina.get(prefs)
    mina.put(prefs, {**had, "look": {**had.get("look", {}), "columns": 6}, "homeCustomized": True,
                     "home": [{"app": "calendar", "widget": "upcoming", "size": "2x2", "at": {"10": [1, 1]}}, {"app": "todo", "widget": "launcher", "at": {"10": [5, 1]}}]})
    at = "/photos/api/v1/libraries"
    lib = next(x["id"] for x in mina.get(at)["libraries"] if x["name"] == "우리 사진")
    policy = mina.get(f"{at}/{lib}/policy")["policy"]
    policy["blocks"].append({"id": "pdf", "kind": "ask", "if": {"any": False, "of": [{"field": "name", "op": "ends", "value": ".pdf"}]}, "yes": "", "no": policy["start"]})
    mina.patch(f"{at}/{lib}", {"policy": policy | {"start": "pdf"}})
