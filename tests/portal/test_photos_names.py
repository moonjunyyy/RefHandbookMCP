"""A photo that comes into a folder where its name is taken (portal/photonames.py, docs/photos.md §8)."""
import json
import unicodedata

import pytest

from portal import photonames, photos, photorules, stores, vault

from .test_photos import API, BLUE, GREEN, RED, client, key, made, photos as found, settled, shelf, shot, site  # noqa: F401 — fixtures
from .test_vault import as_user


def names(rule, name, taken, **of):
    return photonames.other(rule, name, lambda k: of.get(k, ""), {photonames.plain(x) for x in taken})[0]


def test_a_rule_gives_a_name_that_is_free():
    assert names("{name} ({n})", "IMG_1.jpg", ["IMG_1.jpg"]) == "IMG_1 (2).jpg"
    assert names("{name} ({n})", "IMG_1.jpg", ["IMG_1.jpg", "IMG_1 (2).jpg", "IMG_1 (3).jpg"]) == "IMG_1 (4).jpg"
    assert names("{name}_{n:2}", "IMG_1.jpg", ["IMG_1.jpg"]) == "IMG_1_02.jpg"
    assert names("{folder} {name}", "IMG_1.jpg", ["IMG_1.jpg"], folder="여행/제주") == "제주 IMG_1.jpg"
    assert names("{folder} {name}", "IMG_1.jpg", ["IMG_1.jpg", "제주 IMG_1.jpg"], folder="여행/제주") == "제주 IMG_1 (2).jpg"
    assert names("{yyyy}-{mm}-{dd} {name}", "a.b.jpg", [], yyyy="2024", mm="05", dd="01") == "2024-05-01 a.b.jpg"
    # what the photo does not have makes no name by half
    assert names("{name} {camera}", "IMG_1.jpg", ["IMG_1.jpg"]) == "IMG_1 (2).jpg"
    # and no name is one a folder cannot hold
    assert names("{camera}: {name}", "x.jpg", [], camera="../A/B\n") == "A B : x.jpg"
    long = "가" * 84 + ".jpg"
    for rule in photonames.RULES:
        if rule:
            out = names(rule, long, [long], folder="여행", camera="Pixel 9", yyyy="2024", mm="05", dd="01")
            assert len(out.encode()) <= 255 and out.endswith(".jpg") and "/" not in out and out != long, rule
    assert names("{name}", "IMG_1", ["IMG_1"]) == "IMG_1 (2)"


def test_names_are_two_by_their_letters_and_one_however_a_syllable_is_written_down():
    assert photonames.plain("img_1.jpg") != photonames.plain("IMG_1.jpg") and names("{name} ({n})", "img_1.jpg", ["img_1.jpg", "IMG_1 (2).jpg"]) == "img_1 (2).jpg"
    assert photonames.plain(unicodedata.normalize("NFD", "제주.jpg")) == photonames.plain("제주.jpg") != photonames.plain("제주1.jpg")


def test_a_rule_is_a_text_with_the_photos_variables():
    assert photonames.rule("  {name}   {camera} ") == "{name} {camera}" and photonames.rule(None) == photonames.rule("") == photonames.STAY
    for bad in ("{title}", "{picked}", "{name:z}"):
        with pytest.raises(photorules.PolicyError):
            photonames.rule(bad)
    for r in photonames.RULES:
        assert photonames.rule(r) == r
    s = shelf(["여행"], [("여행", 19723, 0, "a 1.jpg"), ("여행", 19724, 0, "b 2.jpg")])
    assert photonames.example("{name} ({n})", s) == ("b 2.jpg", "b 2 (2).jpg") and photonames.example("", s) == ("b 2.jpg", "b 2.jpg") and photonames.example("{name}", shelf([], [])) is None


def test_photos_whose_names_are_taken_are_moved_with_new_ones_and_taken_back(client, key, site):  # noqa: F811
    h, me = as_user(key), site / "data" / "alice" / "사진"
    for i, folder in enumerate(("가", "나", "다")):
        shot(me / folder / "IMG_1.jpg", (RED, GREEN, BLUE)[i], seed=40 + i)
    shot(me / "라" / "img_1.JPG", RED, seed=50)
    shot(me / "마" / "IMG_1.jpg", RED, "2024:05:01 09:00:00", "Pixel 9", seed=51)
    lib = made(client, h)
    lid = lib["id"]
    ids = {p["folder"]: p["id"] for p in found(client, h, lid)["photos"] if p["name"].lower() == "img_1.jpg"}
    was = {f: (me / f / ("img_1.JPG" if f == "라" else "IMG_1.jpg")).read_bytes() for f in "가나다라마"}
    move = lambda some, to, **more: client.post(f"{API}/{lid}/move", headers=h, json={"moves": [{"id": ids[f], "to": to, **more} for f in some]}).json()  # noqa: E731
    r = move("나다라", "가", own=True)
    assert (r["moved"], r["left"], r["named"]) == (3, [], [{"name": "IMG_1.jpg", "new": "IMG_1 (2).jpg"}, {"name": "IMG_1.jpg", "new": "IMG_1 (3).jpg"}]) and "went" not in r
    assert {p.name: p.read_bytes() for p in (me / "가").iterdir()} == {"IMG_1.jpg": was["가"], "IMG_1 (2).jpg": was["나"], "IMG_1 (3).jpg": was["다"], "img_1.JPG": was["라"]}  # other letters, another name
    settled(client, h, lid)
    assert {p["id"]: p["name"] for p in found(client, h, lid)["photos"] if p["folder"] == "가"} == {ids["가"]: "IMG_1.jpg", ids["나"]: "IMG_1 (2).jpg", ids["다"]: "IMG_1 (3).jpg", ids["라"]: "img_1.JPG"}
    client.post(f"{API}/{lid}/look-again", headers=h, json={"all": True})
    settled(client, h, lid)
    piles = client.get(f"{API}/{lid}", headers=h).json()["piles"]
    assert piles["judge"] == piles["judged"]  # of those put there by hand it is not asked, under the names they have
    # back under the names they had; where one is taken meanwhile, beside it
    shot(me / "나" / "IMG_1.jpg", BLUE, seed=60)
    back = client.post(f"{API}/{lid}/undo", headers=h, json={"batch": r["batch"]}).json()
    assert (back["moved"], back["left"], back["named"]) == (3, [], [{"name": "IMG_1.jpg", "new": "IMG_1 (2).jpg"}])
    assert (me / "나" / "IMG_1 (2).jpg").read_bytes() == was["나"] and (me / "다" / "IMG_1.jpg").read_bytes() == was["다"] and (me / "라" / "img_1.JPG").read_bytes() == was["라"]

    # by the person's own rule, and by none
    assert client.patch(f"{API}/{lid}", headers=h, json={"taken": "{camera} {yyyy}{mm}{dd}"}).json()["taken"] == "{camera} {yyyy}{mm}{dd}"
    assert move("마", "가")["named"] == [{"name": "IMG_1.jpg", "new": "Pixel 9 20240501.jpg"}]
    client.patch(f"{API}/{lid}", headers=h, json={"taken": ""})
    r = move("다", "가")
    assert r["moved"] == 0 and "이미 있는" in r["left"][0]["why"] and (me / "다" / "IMG_1.jpg").is_file()
    assert client.patch(f"{API}/{lid}", headers=h, json={"taken": "{title}"}).status_code == 400


def test_the_page_shows_what_each_rule_makes_of_a_photo_there_is(client, key, site):  # noqa: F811
    h = as_user(key)
    lid = made(client, h)["id"]
    settled(client, h, lid)
    d = client.get(f"{API}/{lid}/names", headers=h).json()
    assert d["rule"] == photonames.FIRST and [x["rule"] for x in d["rules"]] == list(photonames.RULES) and all(x["label"] and x["example"]["name"] == d["example"]["name"] for x in d["rules"])
    assert d["own"][0][0] == "n" and "picked" not in {k for k, _ in d["own"]}
    one = client.post(f"{API}/{lid}/names", headers=h, json={"rule": "x {name}"}).json()
    assert one["example"]["new"] == f"x {one['example']['name']}"
    assert client.post(f"{API}/{lid}/names", headers=h, json={"rule": "{none}"}).json()["wrong"]


def test_the_store_goes_to_it_and_back(tmp_path):
    path = tmp_path / "vault.db"
    flow = {"start": "q", "blocks": [{"id": "q", "kind": "ask", "if": {"any": False, "of": [{"field": "name", "op": "has", "value": "IMG", "case": True}]}, "yes": "", "no": ""}]}
    db = stores.connect(path, vault.FORM, isolation_level=None)
    for k, p in {"apart": flow, "alike": photorules.uncased(flow)}.items():
        db.execute("INSERT INTO libraries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (k, "alice", k, "x", k, "[]", "[]", json.dumps(p), json.dumps({"n": 1}), "alice", 1.5, "[]", "{folder} {name}"))
    assert photos.apart(db) == [("libraries.policy", 1)]
    photos.unapart(db)
    kept = {k: (json.loads(p), json.loads(x)) for k, p, x in db.execute("SELECT id, policy, trial FROM libraries")}
    assert kept == {"apart": (photorules.uncased(flow), {}), "alike": (photorules.uncased(flow), {"n": 1})}
    db.close()
