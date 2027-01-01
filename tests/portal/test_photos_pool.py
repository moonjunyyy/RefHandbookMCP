"""The sorting as a round that goes on (docs/photos.md §3): what is said of all the photos that wait, in the order in which a person can do
something about it; what they decide, which counts at once and reaches the disk when they say so; and what is asked about once nothing
is plainly out of place."""
import threading
from contextlib import closing

from portal import photorules, photos, photowork, stores, vault

from .test_photos import API, BLUE, GREEN, RED, STORE, ask, client, key, made, settled, shot, site, to, weigh  # noqa: F401 — fixtures
from .test_photos_again import astray, piles
from .test_vault import as_user

YELLOW, PINK = (230, 210, 40), (230, 60, 190)
MONTH = weigh("w", {"kind": "near", "by": "look"}, {"kind": "dated", "same": "month", "how": "must"})


def pool(client, h, lid, **asked):  # noqa: F811
    settled(client, h, lid)
    return client.get(f"{API}/{lid}/suggest", headers=h, params=asked).json()


def kinds(d):
    return [(g["kind"], g["folder"], sorted(p["name"] for p in g["photos"])) for g in d["groups"]]


def test_of_all_that_wait_those_with_a_folder_come_first_then_those_of_a_kind_then_the_rest(client, key, site):  # noqa: F811
    """Older ones of which nothing can be said do not stand before the others; and why there is no folder is said."""
    h, me = as_user(key), site / "data" / "alice" / "사진"
    for i in range(4):
        shot(me / f"kind{i}.jpg", YELLOW, f"2023:01:0{i + 1} 10:00:00", seed=60 + i)  # a month with no folder, and alike
    shot(me / "late.jpg", RED, "2023:03:01 10:00:00", seed=70)  # its look says a folder, the rule that must hold does not
    lid = made(client, h)["id"]
    client.patch(f"{API}/{lid}", headers=h, json={"policy": {"start": "w", "blocks": [MONTH]}})
    d = pool(client, h, lid)
    assert kinds(d)[:3] == [("folder", "20240501_제주", ["IMG_106.jpg"]), ("folder", "20240712_산", ["IMG_900.jpg"]), ("kin", None, [f"kind{i}.jpg" for i in range(4)])] or kinds(d)[:3] == [
        ("folder", "20240712_산", ["IMG_900.jpg"]), ("folder", "20240501_제주", ["IMG_106.jpg"]), ("kin", None, [f"kind{i}.jpg" for i in range(4)])]
    weak = next(g for g in d["groups"] if g["kind"] == "weak")
    assert (weak["folder"], weak["loose"], [p["name"] for p in weak["photos"]]) == ("20240501_제주", True, ["late.jpg"])
    assert d["groups"][-1]["kind"] == "none" and [p["name"] for p in d["groups"][-1]["photos"]] == ["broken.jpg"]
    assert d["total"] == 8 and sum(d["counts"].values()) == 8 and d["counts"]["kin"] == 4
    kin = d["groups"][2]
    assert kin["hint"] == "20230101_" and len(kin["ids"]) == kin["n"] == 4 and all(x["loose"] for x in kin["near"])


def test_what_is_decided_speaks_for_the_others_at_once_and_reaches_the_disk_when_it_is_said(client, key, site):  # noqa: F811
    h, me = as_user(key), site / "data" / "alice" / "사진"
    for i in range(5):
        shot(me / f"new{i}.jpg", YELLOW, f"2023:01:0{i + 1} 10:00:00", seed=60 + i)
    shot(me / "새 해변" / "new0.jpg", PINK, seed=80)  # a name that will be taken
    lid = made(client, h)["id"]
    client.patch(f"{API}/{lid}", headers=h, json={"policy": {"start": "w", "blocks": [weigh("w", {"kind": "near", "by": "look", "within": "0.9"})]}})
    d = pool(client, h, lid)
    ids = {p["name"]: p["id"] for g in d["groups"] for p in g["photos"]}
    decide = lambda **x: client.post(f"{API}/{lid}/decide", headers=h, json=x).json()  # noqa: E731
    assert decide(moves=[{"id": ids["new0.jpg"], "to": "노란 것", "own": True}, {"id": ids["new1.jpg"], "to": "노란 것", "own": True}]) == {"n": 2, "put": 2}
    assert (me / "new0.jpg").is_file() and not (me / "노란 것").exists()
    d = pool(client, h, lid)
    g = next(g for g in d["groups"] if g["folder"] == "노란 것")
    assert g["kind"] == "folder" and sorted(p["name"] for p in g["photos"]) == ["new2.jpg", "new3.jpg", "new4.jpg"]  # the two speak for the folder that is not there yet
    lib = client.get(f"{API}/{lid}", headers=h).json()
    assert (lib["put"], lib["waiting"]) == (2, 6) and {f["path"]: f["n"] for f in lib["folders"]}[""] == 8  # the files, and the folders' page, are as they were
    assert client.get(API, headers=h).json()["libraries"][0]["put"] == 2
    # undecided again; and all that is sure at once is a decision too
    assert decide(photos=[ids["new1.jpg"]]) == {"n": 1, "put": 1}
    decide(moves=[{"id": ids["new2.jpg"], "to": "새 해변"}, {"id": ids["new1.jpg"], "to": "노란 것"}, {"id": ids["new3.jpg"], "to": "새 해변"}])
    was = client.get(f"{API}/{lid}/decided", headers=h).json()
    assert was["total"] == 4 and {(g["from"], g["folder"], g["new"], g["n"]) for g in was["groups"]} == {("", "노란 것", True, 2), ("", "새 해변", False, 2)}
    # one is renamed meanwhile on the files' page, and the folder another goes to: both are followed
    place = lib["place"]
    client.post(f"{STORE}/{place}/files/move", headers=h, json={"from": "사진/new2.jpg", "to": "사진/new0 b.jpg"})
    client.post(f"{STORE}/{place}/files/move", headers=h, json={"from": "사진/새 해변", "to": "사진/해변"})
    shot(me / "해변" / "new3.jpg", PINK, seed=81)
    r = client.post(f"{API}/{lid}/apply", headers=h, json={}).json()
    assert (r["moved"], r["left"], r["more"], r["named"]) == (4, [], 0, [{"name": "new3.jpg", "new": "new3 (2).jpg"}])
    assert sorted(p.name for p in (me / "노란 것").iterdir()) == ["new0.jpg", "new1.jpg"] and sorted(p.name for p in (me / "해변").iterdir()) == ["new0 b.jpg", "new0.jpg", "new3 (2).jpg", "new3.jpg"]
    assert settled(client, h, lid)["put"] == 0 and client.get(f"{API}/{lid}/decided", headers=h).json() == {"total": 0, "groups": []}
    # taken back, it is as it was before the press: decided, and the files where they were
    back = client.post(f"{API}/{lid}/undo", headers=h, json={"batch": r["batch"], "decided": True}).json()
    assert back["moved"] == 4 and (me / "new0.jpg").is_file() and settled(client, h, lid)["put"] == 4
    assert decide(all=True) == {"n": 4, "put": 0} and pool(client, h, lid)["total"] == 8


def test_more_photos_than_are_asked_about_as_a_page_opens_are_asked_about_by_the_worker(client, key, site, monkeypatch):  # noqa: F811
    h, me = as_user(key), site / "data" / "alice" / "사진"
    for i in range(12):
        shot(me / f"w{i:02}.jpg", (RED, GREEN, YELLOW)[i % 3], f"2024:0{(5, 7, 1)[i % 3]}:01 1{i % 10}:00:00", seed=100 + i)
    lid = made(client, h)["id"]
    said = lambda d: sorted((g["kind"], g["folder"], sorted(p["name"] for p in g["photos"])) for g in d["groups"] if g["kind"] != "none")  # noqa: E731
    direct = said(pool(client, h, lid))
    monkeypatch.setattr(photorules, "DIRECT", 3)
    client.post(f"{API}/{lid}/look-again", headers=h)
    settled(client, h, lid)
    first = pool(client, h, lid)
    assert said(first) == direct and first["total"] == 15
    # and again once the person decided on one: it is an example to those that wait
    one = next(p["id"] for g in first["groups"] for p in g["photos"] if p["name"] == "w02.jpg")
    client.post(f"{API}/{lid}/decide", headers=h, json={"moves": [{"id": one, "to": "노란 것"}]})
    d = pool(client, h, lid)
    assert sorted(p["name"] for g in d["groups"] if g["folder"] == "노란 것" for p in g["photos"]) == ["w05.jpg", "w08.jpg", "w11.jpg"]


def test_once_nothing_is_plainly_out_of_place_the_doubtful_ones_are_next_and_an_answer_ends_it(client, key, site):  # noqa: F811
    h, me = as_user(key), site / "data" / "alice" / "사진"
    for i in range(2):  # they look like the other folder's, and their day is this one's
        shot(me / "20240712_산" / f"between{i}.jpg", RED, f"2024:07:12 10:0{i}:00", seed=90 + i)
    lid = made(client, h)["id"]
    client.patch(f"{API}/{lid}", headers=h, json={"policy": {"start": "w", "blocks": [weigh("w", {"kind": "near", "by": "look", "how": "much"}, {"kind": "dated", "same": "month", "how": "little"})]}})
    client.post(f"{API}/{lid}/look-again", headers=h, json={"all": True})
    now = piles(client, h, lid)
    less = astray(client, h, lid, level="less")
    assert (now["astray"], now["less"]) == (0, 2) and less["level"] == "less" and not less["answers"]
    g = less["groups"][0]
    assert (g["from"], g["folder"]) == ("20240712_산", "20240501_제주") and not any(p["sure"] for p in g["photos"]) and all(p["here"] < p["to"][0]["score"] for p in g["photos"])
    some = [p["id"] for p in g["photos"]]
    client.post(f"{API}/{lid}/right", headers=h, json={"photos": some[:1]})
    client.post(f"{API}/{lid}/decide", headers=h, json={"moves": [{"id": some[1], "to": g["folder"]}]})
    left = astray(client, h, lid, level="less")
    assert {p["id"] for g in left["groups"] for p in g["photos"]}.isdisjoint(some) and left["answers"] == [0, 1]
    client.post(f"{API}/{lid}/look-again", headers=h, json={"all": True})
    settled(client, h, lid)
    assert {p["id"] for level in ("plain", "less") for g in astray(client, h, lid, level=level)["groups"] for p in g["photos"]}.isdisjoint(some)  # an answer is not asked for twice


def test_the_store_has_what_was_decided_and_goes_back_without_it(tmp_path):
    path = tmp_path / "vault.db"
    with closing(stores.connect(path, vault.FORM, isolation_level=None)) as db:
        kept = photos.Kept(db, threading.RLock())
        kept.put("x", "alice", {"사진/a.jpg": ("사진/가", True)})
        assert kept.puts("x") == {"사진/a.jpg": ("사진/가", True)}
        assert vault.FORM.steps[-1].changes[0].loses(db) == [("photo_put", 1)]


def many(client, h, site, monkeypatch, **made_):  # noqa: F811
    """More that wait than are asked about as a page opens, and the worker has said of all of them what the policy they were made with says."""
    me = site / "data" / "alice" / "사진"
    for i in range(12):
        shot(me / f"w{i:02}.jpg", (RED, GREEN, YELLOW)[i % 3], f"2024:0{(5, 7, 1)[i % 3]}:01 1{i % 10}:00:00", seed=100 + i)
    lid = made(client, h)["id"]
    monkeypatch.setattr(photorules, "DIRECT", 3)
    client.post(f"{API}/{lid}/look-again", headers=h)
    d = pool(client, h, lid)
    assert {"20240501_제주", "20240712_산"} <= {g["folder"] for g in d["groups"]} and d["counts"]["later"] == 0
    return lid


BY_NAME = {"start": "q", "blocks": [ask("q", [("name", "starts", "w")], "f"), to("f", "이름대로")]}


def test_what_another_policy_said_of_new_photos_is_not_shown_nor_gone_by(client, key, site, monkeypatch):  # noqa: F811
    h, lid = as_user(key), many(client, as_user(key), site, monkeypatch)
    monkeypatch.setattr(photos.Hands, "ask", lambda *_a, **_k: None)  # the worker is at something else, for hours
    assert client.patch(f"{API}/{lid}", headers=h, json={"policy": BY_NAME}).status_code == 200
    see = lambda: client.get(f"{API}/{lid}/suggest", headers=h).json()  # noqa: E731
    d = see()
    assert {g["folder"] for g in d["groups"]} <= {"이름대로", None} and (d["total"], d["counts"]["later"]) == (15, 12) and sum(d["counts"].values()) == 15
    assert [see()["counts"]["later"] for _ in range(4)] == [9, 6, 3, 0]  # some more each time it is opened
    assert [(g["folder"], g["n"]) for g in see()["groups"] if g["folder"]] == [("이름대로", 12)]
    # where its blocks stand on the page is not what it says
    laid = BY_NAME | {"blocks": [b | {"at": [3, k]} for k, b in enumerate(BY_NAME["blocks"])]}
    assert client.patch(f"{API}/{lid}", headers=h, json={"policy": laid}).status_code == 200 and see()["counts"]["later"] == 0


def test_new_photos_are_held_to_the_policy_before_the_rest_of_a_library_is_read(client, key, site, monkeypatch):  # noqa: F811
    h, lid = as_user(key), many(client, as_user(key), site, monkeypatch)
    monkeypatch.setattr(photowork, "judge", lambda *_a: None)  # it does not come to the end of the reading
    client.patch(f"{API}/{lid}", headers=h, json={"policy": BY_NAME})
    settled(client, h, lid)
    now = client.get(f"{API}/{lid}/now", headers=h).json()
    assert now["asked"] == {"n": 15, "open": False}
    d = client.get(f"{API}/{lid}/suggest", headers=h).json()
    assert d["counts"]["later"] == 0 and [(g["folder"], g["n"]) for g in d["groups"] if g["folder"]] == [("이름대로", 12)]


def test_a_worker_that_still_has_the_policy_before_writes_nothing_of_it(tmp_path):
    from portal.photoindex import Index
    with closing(Index(tmp_path)) as at:
        was = at.asking("old")
        assert at.guess([], 1, "old") and at.asked(was | {"open": True})
        at.asking("new")
        assert not at.guess([], 1, "old") and not at.asked(was) and at.guesses("new") == {} and not at.guessed()["open"]


def test_all_that_is_sure_is_decided_not_only_what_is_shown_of_each_folder(client, key, site, monkeypatch):  # noqa: F811
    h, lid = as_user(key), many(client, as_user(key), site, monkeypatch)
    monkeypatch.setattr(photos, "TOGETHER", 2)
    sure = client.get(f"{API}/{lid}/suggest", headers=h).json()["counts"]["sure"]
    assert sure > 4 and client.post(f"{API}/{lid}/decide", headers=h, json={"sure": True}).json() == {"n": sure, "put": sure}
