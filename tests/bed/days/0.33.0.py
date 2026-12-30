"""0.33.0: photos that were put away are sorted again: some said to be where they belong, one of them taken back; the same file twice,
of which one goes and comes back; several folders made photo folders at once; a policy that weighs and then goes on inside the folder
it picked, which no release before it knows."""

from pathlib import Path


def day(bed):
    mina, sora = bed.person("mina").sign_in(), bed.person("sora").sign_in()
    at = "/photos/api/v1/libraries"
    lib = next(x for x in mina.get(at)["libraries"] if x["name"] == "우리 사진")
    own, top = f"{at}/{lib['id']}", Path("/data/mina") / lib["path"]
    some = mina.post(f"{own}/find", {"n": 6})["photos"]
    mina.post(f"{own}/right", {"photos": [x["id"] for x in some[:4]]})
    mina.post(f"{own}/right", {"photos": [some[3]["id"]], "right": False})

    whole = next(x for x in sorted(top.rglob("*.jpg")) if ".trash" not in x.parts)
    (top / "또 하나").mkdir(exist_ok=True)
    (top / "또 하나" / "같은 사진.jpg").write_bytes(whole.read_bytes())
    mina.post(f"{own}/look-again")
    bed.until(lambda: mina.get(f"{own}/same")["photos"], "우리 사진: the same file twice", 180)
    batch = mina.post(f"{own}/same", {"of": "photos", "by": "old"})["batch"]
    mina.post(f"{own}/undo", {"batch": batch})
    mina.post(f"{own}/same", {"of": "photos", "by": "short"})

    near = {"kind": "near", "by": "look"}
    mina.patch(own, {"policy": {"start": "w", "blocks": [
        {"id": "w", "kind": "weigh", "rules": [near], "level": "0.5", "among": "{folder}", "then": "i", "unsure": "m"},
        {"id": "i", "kind": "folder", "to": "{picked}/{yyyy}-{mm}", "then": ""},
        {"id": "m", "kind": "folder", "to": "{folder}/{yyyy}-{mm}", "then": ""}]}})
    place = next(p["id"] for p in sora.get(at)["places"] if p["group"] is None)
    if not any(x["name"] == "봄" for x in sora.get(at)["libraries"]):
        for name in ("봄", "여름"):
            sora.post(f"/vault/api/v1/storage/{place}/files/mkdir", {"path": f"철마다/{name}"})
        sora.post(at, {"place": place, "paths": ["철마다/봄", "철마다/여름"]})
