"""0.32.0: the photos and the files are one: a folder renamed in the files' pages goes on as it was in the photos, photos are moved and
taken back; and policies that weigh, twice over, with what is weak sent on — which a block that weighs says otherwise from 0.33.0."""


def day(bed):
    mina, sora = bed.person("mina").sign_in(), bed.person("sora").sign_in()
    at = "/photos/api/v1/libraries"
    libs = {x["name"]: x for x in mina.get(at)["libraries"]}
    lib = libs["우리 사진"]
    own = f"{at}/{lib['id']}"
    some = [f["path"] for f in mina.get(own)["folders"] if f["path"] and "/" not in f["path"]]
    photos = [p for p in mina.post(f"{own}/find", {"folder": some[0], "order": "name"})["photos"]]
    if len(some) > 1 and len(photos) > 1:
        batch = mina.post(f"{own}/move", {"moves": [{"id": photos[0]["id"], "to": some[1]}]})["batch"]
        mina.post(f"{own}/undo", {"batch": batch})
        mina.post(f"{own}/move", {"moves": [{"id": photos[1]["id"], "to": some[1]}]})
    top = f"{lib['path']}/" if lib["path"] else ""
    mina.post(f"/vault/api/v1/storage/{lib['place']}/files/move", {"from": top + some[-1], "to": f"{top}{some[-1]} (정리함)"})
    near = {"kind": "near", "by": "look"}
    mina.patch(own, {"policy": {"start": "w", "blocks": [
        {"id": "w", "kind": "weigh", "rules": [near, {"kind": "dated", "same": "month", "slack": "0:7", "how": "must"}], "level": "0.5", "unsure": "x"},
        {"id": "x", "kind": "weigh", "rules": [{"kind": "near", "by": "time"}], "level": "0.3", "unsure": "f"},
        {"id": "f", "kind": "folder", "to": "{yyyy}/{mm}/{{모름}}", "then": ""}]}})
    # one that is as a library begins, never changed
    place = next(p["id"] for p in sora.get(at)["places"] if p["group"] is None)
    if not any(x["path"] == "여러 가지" for x in sora.get(at)["libraries"]):
        sora.post(f"/vault/api/v1/storage/{place}/files/mkdir", {"path": "여러 가지"})
        sora.post(at, {"place": place, "path": "여러 가지", "name": "여러 가지"})
