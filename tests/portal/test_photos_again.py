"""The photos that were put away, held to the policy again where they are; the files that are one and the same; a library of many
photos kept up to date; and the libraries taking turns (portal/photos.py, docs/photos.md §3, §5)."""
import io
import json
import os
import sqlite3
import threading
import unicodedata
from contextlib import closing

import numpy as np
from PIL import Image, ImageCms, PngImagePlugin
from PIL.ExifTags import IFD, Base

from portal import blockflow, photoeye, photoindex, photorules, photowork, stores, vault
from portal import photos as photos_

from .test_photos import API, BLUE, GREEN, RED, STORE, ask, bound, client, drawn, key, made, settled, shelf, shot, site, to, weigh  # noqa: F401 — fixtures
from .test_vault import as_user


def piles(client, h, lid):
    settled(client, h, lid)
    return client.get(f"{API}/{lid}", headers=h).json()["piles"]


def astray(client, h, lid, **asked):
    return client.get(f"{API}/{lid}/suggest", headers=h, params={"of": "astray", **asked}).json()


# ── sorted where they are ──


def test_a_photo_in_the_wrong_folder_is_found_where_it_is(client, key, site):  # noqa: F811
    h, me = as_user(key), site / "data" / "alice" / "사진"
    lid = made(client, h)["id"]
    assert piles(client, h, lid) == {"astray": 0, "less": 0, "same": 0, "judged": 18, "judge": 18}
    wrong = [me / "20240712_산" / f"IMG_{107 + i}.jpg" for i in range(2)]
    for i, p in enumerate(wrong):
        shot(p, RED, f"2024:05:01 11:0{i}:00", "Pixel 9", seed=70 + i)
    client.post(f"{API}/{lid}/look-again", headers=h)
    assert piles(client, h, lid)["astray"] == 2
    d = astray(client, h, lid)
    g, = d["groups"]
    assert (d["total"], g["from"], g["folder"], g["new"], g["n"]) == (2, "20240712_산", "20240501_제주", False, 2) and {p["name"] for p in g["photos"]} == {p.name for p in wrong}
    one, two = (p["id"] for p in g["photos"])

    # one is where it belongs, says the person: it is not named again, until they say otherwise
    assert client.post(f"{API}/{lid}/right", headers=h, json={"photos": [one]}).json() == {"n": 1}
    client.post(f"{API}/{lid}/look-again", headers=h)
    assert piles(client, h, lid)["astray"] == 1 and [p["id"] for p in astray(client, h, lid)["groups"][0]["photos"]] == [two]
    client.post(f"{API}/{lid}/right", headers=h, json={"photos": [one], "right": False})
    assert piles(client, h, lid)["astray"] == 2

    # moved, it fits; taken back, it does not
    batch = client.post(f"{API}/{lid}/move", headers=h, json={"moves": [{"id": i, "to": g["folder"]} for i in (one, two)]}).json()["batch"]
    assert piles(client, h, lid)["astray"] == 0 and not astray(client, h, lid)["groups"]
    client.post(f"{API}/{lid}/undo", headers=h, json={"batch": batch})
    client.post(f"{API}/{lid}/look-again", headers=h)
    assert piles(client, h, lid)["astray"] == 2

    # put by hand where the policy does not say: that is right too, and goes with the folder's name
    client.post(f"{API}/{lid}/move", headers=h, json={"moves": [{"id": one, "to": "화면", "own": True}, {"id": two, "to": "20240501_제주"}]})
    assert piles(client, h, lid)["astray"] == 0
    place = client.get(f"{API}/{lid}", headers=h).json()["place"]
    client.post(f"{STORE}/{place}/files/move", headers=h, json={"from": "사진/화면", "to": "사진/스크린샷"})
    assert (me / "스크린샷").is_dir() and piles(client, h, lid)["astray"] == 0
    client.post(f"{API}/{lid}/right", headers=h, json={"photos": [one], "right": False})
    assert piles(client, h, lid)["astray"] == 1


def test_a_policy_that_changes_is_held_to_all_of_them_again(client, key, site):  # noqa: F811
    h = as_user(key)
    lid = made(client, h)["id"]
    flow = {"start": "q", "blocks": [ask("q", [("name", "starts", "Screenshot_1")], "f", "w"), to("f", "화면/하나"), weigh("w", {"kind": "near", "by": "look"})]}
    assert client.patch(f"{API}/{lid}", headers=h, json={"policy": flow}).status_code == 200
    assert piles(client, h, lid)["astray"] == 1
    g, = astray(client, h, lid)["groups"]
    assert (g["from"], g["folder"], g["new"]) == ("화면", "화면/하나", True)
    client.patch(f"{API}/{lid}", headers=h, json={"leave": ["화면"]})
    assert piles(client, h, lid) == {"astray": 0, "less": 0, "same": 0, "judged": 12, "judge": 12}  # what is left alone is not asked about


def test_a_folder_is_sorted_again_into_the_folders_in_it_and_a_second_time_changes_nothing(client, key, site):  # noqa: F811
    h, me = as_user(key), site / "data" / "alice" / "사진"
    for i, month in enumerate(("2023:03", "2023:03", "2023:04")):
        shot(me / "여행" / f"t{i}.jpg", GREEN, f"{month}:05 10:00:00", seed=80 + i)
    shot(me / "여행" / "2023-04" / "t9.jpg", GREEN, "2023:03:09 10:00:00", seed=90)
    lid = made(client, h)["id"]
    client.patch(f"{API}/{lid}", headers=h, json={"policy": {"start": "f", "blocks": [to("f", "{folder}/{yyyy}-{mm}")]}})
    settled(client, h, lid)
    again = lambda **q: client.get(f"{API}/{lid}/suggest", headers=h, params={"of": "folder", "folder": "여행", **q}).json()  # noqa: E731
    d = again(inside=1)
    assert (d["total"], d["stay"]) == (4, 0)
    assert {(g["folder"], g["new"]): sorted(p["name"] for p in g["photos"]) for g in d["groups"]} == {("여행/2023-03", True): ["t0.jpg", "t1.jpg", "t9.jpg"], ("여행/2023-04", False): ["t2.jpg"]}
    client.post(f"{API}/{lid}/move", headers=h, json={"moves": [{"id": p["id"], "to": g["folder"]} for g in d["groups"] for p in g["photos"]]})
    assert sorted(str(p.relative_to(me)) for p in (me / "여행").rglob("*.jpg")) == ["여행/2023-03/t0.jpg", "여행/2023-03/t1.jpg", "여행/2023-03/t9.jpg", "여행/2023-04/t2.jpg"]
    d = again()
    assert (d["total"], d["stay"], d["groups"]) == (4, 4, [])


def test_a_photo_is_sorted_within_the_folder_it_is_in():
    s = shelf(["", "제주", "제주/2024-01", "제주/2023-12", "제주/바다", "2024-01"],
              [("제주", 19723, 0, "a.jpg"), ("제주/2024-01", 19723, 0, "b.jpg"), ("제주/2023-12", 19723, 0, "c.jpg"), ("제주/바다", 19723, 0, "d.jpg"), ("2024-01", 19723, 0, "e.jpg"), ("", 19723, 0, "f.jpg")])
    first = lambda text: [f[0]["folder"] if f else None for f in photorules.again(photorules.policy({"start": "f", "blocks": [to("f", text)]}), s, np.arange(6)).folders]  # noqa: E731
    assert first("{folder}/{yyyy}-{mm}") == ["제주/2024-01", "제주/2024-01", "제주/2024-01", "제주/바다/2024-01", "2024-01", None]
    assert first("{folder}/원본") == ["제주/원본", "제주/2024-01/원본", "제주/2023-12/원본", "제주/바다/원본", "2024-01/원본", None]
    assert first("{folder}/{name}") == ["제주/a", "제주/2024-01/b", "제주/2023-12/c", "제주/바다/d", "2024-01/e", None]
    # and once more, from there: nothing moves
    for text in ("{folder}/{yyyy}-{mm}", "{folder}/{yyyy}/{mm}", "{folder}/원본", "{folder}/{name}", "{folder}/{camera} {hh}", "{folder}/{number}"):
        flow = photorules.policy({"start": "f", "blocks": [to("f", text)]})
        rows = [("제주", 19723.6, 0, "a 12.jpg"), ("제주/바다", 19793.2, 0, "b 7.jpg")]
        one = [f[0]["folder"] if f else None for f in photorules.again(flow, shelf(["제주", "제주/바다"], rows), np.arange(2)).folders]
        if None in one:
            continue
        there = shelf(one, [(f, *r[1:]) for f, r in zip(one, rows)])
        assert [f[0]["folder"] for f in photorules.again(flow, there, np.arange(2)).folders] == one, text


def test_what_weighs_may_look_among_some_folders_and_lead_on_to_what_divides_the_one_it_came_to():
    folders = ["", "여행/바다", "여행/산", "집", "여행/산/2024"]
    rows = [("여행/바다", 19723, 0, "a1.jpg"), ("여행/바다", 19723, 0, "a2.jpg"), ("여행/산", 19723, 1, "b1.jpg"), ("여행/산", 19723, 1, "b2.jpg"), ("집", 19723, 2, "c1.jpg"), ("집", 19723, 2, "c2.jpg"),
            ("여행/바다", 19754, 1, "wrong.jpg"), ("집", 19754, 1, "home.jpg"), ("", 19754, 1, "new.jpg")]
    s = shelf(folders, rows)
    near = {"kind": "near", "by": "look"}
    first = lambda flow, at: [f[0]["folder"] if f else None for f in photorules.again(photorules.policy(flow), s, np.array(at)).folders]  # noqa: E731
    assert first({"start": "w", "blocks": [weigh("w", near, among="여행")]}, [6, 7, 8]) == ["여행/산"] * 3
    # within the folder it is in; one in a folder with none in it, among those beside it
    assert first({"start": "w", "blocks": [weigh("w", near, among="{folder}")]}, [6]) == ["여행/산"]
    flow = {"start": "w", "blocks": [weigh("w", near, then="f"), to("f", "{picked}/{yyyy}")]}
    went = photorules.again(photorules.policy(flow), s, np.array([6, 8]))
    assert [f[0]["folder"] for f in went.folders] == ["여행/산/2024"] * 2 and [x["folder"] for x in went.folders[0]][1] == "여행/산" and went.ways[0] == [["w", "then"], ["f", "then"]]
    assert went.folders[0][0]["score"] == went.folders[0][1]["score"]  # no surer than what picked it
    # while the block below is written, the folder a photo is in stands for the one that would be picked
    trip, come, said = blockflow.tried(photorules.KIT, flow, "f", s)
    assert [x and x[""] for x in said] == ["여행/바다/2024"] * 2 + ["여행/산/2024"] * 2 + ["집/2024"] * 2 + ["여행/바다/2024", "집/2024", None] and len(come) == 9
    # and a policy that divides the folders is right about a photo when it divides the one it is in
    assert photorules.trial(photorules.policy({"start": "f", "blocks": [to("f", "{folder}/{yyyy}")]}), s)["first"] == 1
    # what is weighed before it is divided does not speak for where the photo is
    assert [(best, own) for best, _, own, _ in photorules.judged(photorules.policy(flow), shelf(folders, rows[:6]), np.array([2, 3]))] == [("여행/산/2024", 0)] * 2


def test_an_eye_the_folders_taught_sees_what_sets_them_apart():
    """Of 32 numbers two say the folder, faintly, and the others say something else, loudly."""
    rng = np.random.default_rng(1)
    y = np.repeat(np.arange(8), 60)
    look = rng.normal(0, 1, (480, 32)) * np.r_[np.full(8, .3), np.full(24, 1.0)]
    look[:, :8] += np.eye(8)[y] * 1.3
    ids, blank = np.arange(480), np.zeros(480)
    s = photorules.Shelf(ids, [f"{i}.jpg" for i in ids], y, [f"무리 {k}" for k in range(8)], np.zeros(480, bool), np.ones(8, bool), blank * np.nan, blank > 0, blank * np.nan, blank * np.nan, [""] * 480, blank.astype(int), blank.astype(int),
                         np.clip(look * 40, -127, 127).astype(np.int8))
    eye, said = photoeye.teach(s)
    assert eye is not None and said["taught"] > said["raw"] + .1, said
    raw = photorules.trial(photorules.policy({"rules": [{"kind": "near", "by": "look"}]}), s)
    s.eye = eye
    taught = photorules.trial(photorules.policy({"rules": [{"kind": "near", "by": "look"}]}), s)
    assert taught["first"] > raw["first"] + .1
    assert abs(taught["first"] - said["taught"]) < .12  # asked fairly: not of an eye that was taught by the very photos
    # folders that say nothing teach nothing
    s.folder = rng.permutation(y)
    s._kept.clear()
    s.eye = None
    assert photoeye.teach(s)[0] is None


def test_an_eye_is_kept_and_the_photos_that_come_are_seen_with_it(tmp_path):
    rng = np.random.default_rng(1)
    eye = photoeye.Eye(rng.normal(0, .1, 8).astype(np.float32), rng.normal(0, 1, (8, 4)).astype(np.float32))
    photoeye.keep(tmp_path, eye)
    again = photoeye.kept(tmp_path)
    assert np.array_equal(again.mid, eye.mid) and np.array_equal(again.to, eye.to)
    photoeye.keep(tmp_path, None)
    assert photoeye.kept(tmp_path) is None


# ── and again, when the folders are not what they were ──


class Kept:
    """An index of made-up photos, and the worker's part that holds them to a policy."""

    def __init__(self, tmp_path, folders, policy=None):
        self.rng, self.at, self.kind = np.random.default_rng(3), photoindex.Index(tmp_path, mend=True), {}
        self.job = {"top": "가", "inbox": [""], "leave": [], "books": [], "used": {}, "right": [], "threads": 2, "policy": photorules.policy(policy or {"rules": [{"kind": "near", "by": "look"}]})}
        found = {}
        for folder, name, kind, n in folders:
            for i in range(n):
                found[f"가/{folder}/{name}{i}.jpg"] = (len(found) + 1, 1.0)
                self.kind[f"{name}{i}.jpg"] = kind
        self.at.meet(found)
        for i, name in self.at.db.execute("SELECT id, name FROM photos").fetchall():
            look = np.zeros(384)
            look[self.kind[name] * 10:self.kind[name] * 10 + 10] = 1
            self.at.db.execute("UPDATE photos SET read = 1, look = ? WHERE id = ?", (photoindex.small(look + self.rng.normal(0, .15, 384)), i))
        self.at.changed()

    def run(self, ended=None, **more):
        n = {"judged": 0}
        photowork.judge(self.at, self.job | more, n, ended or threading.Event())
        return n

    def move(self, name, a, b):
        self.at.follow([(f"가/{a}/{name}", f"가/{b}/{name}")], lambda p: True)
        self.at.changed()

    def strays(self):
        return {(a.removeprefix("가/"), b.removeprefix("가/")): n for a, b, n, _, _ in self.at.strays()}


SEA = [("여행", "여행", 0, 40), ("바다", "바다", 1, 40), ("새바다", "새바다", 1, 1), ("여행", "wrong", 1, 3)]


def test_what_is_said_of_a_photo_follows_the_folders_though_they_change_one_photo_at_a_time(tmp_path, monkeypatch):
    k = Kept(tmp_path, SEA)
    assert k.run()["judged"] == 84 and k.strays() == {("여행", "바다"): 3}
    assert k.run() == {"judged": 0}
    monkeypatch.setattr(photowork, "AGAIN_AFTER", 10 ** 9)  # not all of them: those it concerns alone
    for i in range(40):
        k.move(f"바다{i}.jpg", "바다", "새바다")
        n = k.run()
        assert 4 <= n["judged"] <= 46 and n["due"] > 0
    assert k.strays() == {("여행", "새바다"): 3}  # not the folder that is empty now
    monkeypatch.setattr(photowork, "AGAIN_AFTER", 0)
    assert k.run() == {"judged": 84} and k.run() == {"judged": 0} and not k.at.stirred()


def test_a_photo_that_went_or_came_from_elsewhere_is_a_change_too_and_one_that_waits_is_none(tmp_path, monkeypatch):
    k = Kept(tmp_path, [*SEA, ("받은 것", "new", 1, 2)])
    k.job["inbox"] = ["받은 것"]
    k.run()
    monkeypatch.setattr(photowork, "AGAIN_AFTER", 10 ** 9)
    k.at.follow([("가/바다/바다0.jpg", None)], lambda p: True)
    assert k.run()["judged"] >= 39
    k.move("new0.jpg", "받은 것", "받은 것/안")
    assert k.run()["judged"] == 0
    k.move("new0.jpg", "받은 것/안", "바다")
    assert k.run()["judged"] >= 40


def test_a_round_that_was_cut_short_goes_on_where_it_was_and_shows_what_was_known_meanwhile(tmp_path, monkeypatch):
    monkeypatch.setattr(photowork, "ASKED", 8)
    k = Kept(tmp_path, SEA)
    k.run()
    k.at.say("judge all", "1")  # the person asks for it
    ended = threading.Event()
    asked = []
    judged = photorules.judged

    def some(p, s, rows):
        asked.extend(s.ids[rows].tolist())
        if len(asked) >= 24:
            ended.set()
        return judged(p, s, rows)
    monkeypatch.setattr(photorules, "judged", some)
    k.run(ended)
    assert 24 <= len(asked) < 84 and k.strays() == {("여행", "바다"): 3} and json.loads(k.at.said("judged"))["open"]
    assert {k.at.paths([i])[i].rpartition("/")[2][:5] for i in asked[:3]} == {"wrong"}  # what is seen, first
    k.run()
    assert sorted(asked) == sorted(k.at.judged()) and not json.loads(k.at.said("judged"))["open"]


def test_an_index_of_the_release_before_is_asked_once_more_as_a_whole(tmp_path):
    k = Kept(tmp_path, SEA)
    k.run()
    k.at.say("judged", json.dumps({"key": json.loads(k.at.said("judged"))["key"], "eye": "x", "whole": True}))
    k.at.db.execute("DELETE FROM asked")
    assert k.strays() == {("여행", "바다"): 3} and k.run()["judged"] == 84 and k.strays() == {("여행", "바다"): 3}


def test_one_that_has_something_to_do_in_a_while_has_its_turn_then(monkeypatch):
    ran = []

    def run(d, ended):
        ran.append(d)
        return {"due": 0.05} if len(ran) < 3 else {}
    hands = photos_.Hands(run, lambda lib, walk: (lib, walk), lambda: [])
    hands.ask("가")
    for _ in range(200):
        if len(ran) == 3:
            break
        threading.Event().wait(0.02)
    threading.Event().wait(0.2)
    assert ran == [("가", True), ("가", False), ("가", False)] and not hands.later


def test_it_is_said_why_a_folder_is_named_for_a_photo(client, key, site):  # noqa: F811
    h, me = as_user(key), site / "data" / "alice" / "사진"
    lid = made(client, h)["id"]
    settled(client, h, lid)
    shot(me / "20240712_산" / "IMG_107.jpg", RED, "2024:05:01 11:00:00", "Pixel 9", seed=70)
    client.post(f"{API}/{lid}/look-again", headers=h)
    assert piles(client, h, lid)["astray"] == 1
    d = astray(client, h, lid)
    g, = d["groups"]
    p, = g["photos"]
    assert d["plainly"] == 3 and .3 <= g["enough"] <= .7 and {r for _, r, _ in p["to"][0]["why"]} == {0, 1} and p["here"] * 3 <= p["to"][0]["score"]
    w = client.get(f"{API}/{lid}/why", headers=h, params={"photo": p["id"], "to": g["folder"]}).json()
    assert w["folders"] == ["20240501_제주", "20240712_산"] and w["score"][0] == p["to"][0]["score"] > w["score"][1]
    look, time_ = w["rules"]
    assert (look["rule"], time_["rule"]) == (0, 1) and look["of"] == 20 - 1 or look["of"] <= 20
    assert time_["n"][0] == time_["of"] and time_["n"][1] == 0 and time_["said"][0] == 1.0
    assert {x["folder"] for x in w["near"][0]} == {"20240501_제주"} and w["near"][0][0]["near"] > w["near"][1][0]["near"] and p["id"] not in {x["id"] for x in w["near"][1]}
    # of one that waits there is no folder it is in
    new = next(x for x in client.get(f"{API}/{lid}/suggest", headers=h).json()["groups"] for _ in x["photos"] if x["folder"])
    w = client.get(f"{API}/{lid}/why", headers=h, params={"photo": new["photos"][0]["id"], "to": new["folder"]}).json()
    assert w["folders"] == [new["folder"]] and len(w["near"]) == 1 and w["rules"][0]["said"][0] > 0
    assert client.get(f"{API}/{lid}/why", headers=h, params={"photo": 10 ** 9, "to": "화면"}).status_code == 404


def test_what_the_files_pages_moved_is_held_to_the_policy_without_a_walk(client, key, site):  # noqa: F811
    h = as_user(key)
    lib = made(client, h)
    settled(client, h, lib["id"])
    had = client.get(f"{API}/{lib['id']}/now", headers=h).json()["held"]
    client.post(f"{STORE}/{lib['place']}/files/move", headers=h, json={"from": "사진/화면/Screenshot_1.png", "to": "사진/20240712_산/Screenshot_1.png"})
    settled(client, h, lib["id"])
    now = client.get(f"{API}/{lib['id']}/now", headers=h).json()["held"]
    assert now["round"] > had["round"] and now["at"] > had["at"] and client.get(f"{API}/{lib['id']}", headers=h).json()["piles"]["astray"] == 1


# ── a shelf brought up to date ──


def test_a_shelf_brought_up_to_date_is_the_shelf_made_anew(tmp_path):
    """Whatever became of the rows: came, read, looked at, moved, renamed, went."""
    rng = np.random.default_rng(7)
    at = photoindex.Index(tmp_path, mend=True)
    at.meet({f"가/{k}/{i}.jpg": (i, 1.0) for k in range(4) for i in range(30)})
    kw = {"top": "가", "inbox": ["0"], "leave": ["3"], "dims": 8}
    had = at.shelf(**kw)
    had.norm, had.low, had.covers, had.examples  # noqa: B018 — what is worked out once
    eye = photoeye.Eye(np.zeros(8, np.float32), rng.normal(0, 1, (8, 4)).astype(np.float32))

    def look(pid):
        at.db.execute("UPDATE photos SET look = ?, read = 1 WHERE id = ?", (photoindex.small(rng.normal(0, 1, 8)), int(pid)))
    for step in range(60):
        had.eye = eye
        had.seen  # noqa: B018
        ids = [r[0] for r in at.db.execute("SELECT id FROM photos").fetchall()]
        one = int(rng.choice(ids))
        path = at.paths([one])[one]
        match step % 6:
            case 0: look(one)
            case 1: at.learned(one, {"taken": float(rng.integers(0, 10 ** 9)), "own": True, "camera": f"c{step}", "width": 3, "height": 4})
            case 2: at.follow([(path, f"가/새 {step}/{step}.jpg")], lambda p: True)
            case 3: at.follow([(path, None)], lambda p: True)
            case 4: at.first({f"가/{step}/n.jpg": (1, 1.0), f"가/1/n{step}.jpg": (2, 1.0)})
            case 5: at.follow([("가/2" if step < 20 else f"가/2{step - 6}" if step > 24 else "가/2", f"가/2{step}")], lambda p: True)
        at.changed()
        now, anew = at.shelf(**kw, had=had), at.shelf(**kw)
        order = lambda s: np.argsort(s.ids)  # noqa: E731
        a, b = order(now), order(anew)
        assert np.array_equal(now.ids[a], anew.ids[b])
        for k in ("taken", "own", "waiting", "width", "height", "look", "lat", "norm"):
            assert np.array_equal(getattr(now, k)[a], getattr(anew, k)[b], equal_nan=k in ("taken", "lat")), (step, k)
        assert [now.names[i] for i in a] == [anew.names[i] for i in b] and [now.camera[i] for i in a] == [anew.camera[i] for i in b]
        assert [now.folders[now.folder[i]] for i in a] == [anew.folders[anew.folder[i]] for i in b] and sorted(now.folders) == sorted(anew.folders)
        assert {now.folders[f]: now.names[i] for f, i in now.covers.items()} == {anew.folders[f]: anew.names[i] for f, i in anew.covers.items()}
        assert [bool(now.target[now.folder[i]]) for i in a] == [bool(anew.target[anew.folder[i]]) for i in b] and np.array_equal(now.examples[a], anew.examples[b]) and [now.low[i] for i in a] == [anew.low[i] for i in b]
        anew.eye = eye
        assert np.allclose(now.seen[a], anew.seen[b], atol=1e-6)
        had = now
    at.close()


# ── files that are one and the same ──


def test_files_that_are_the_same_to_the_last_bit_are_found_and_all_but_one_put_away(client, key, site):  # noqa: F811
    h, me = as_user(key), site / "data" / "alice" / "사진"
    first = (me / "20240501_제주" / "IMG_100.jpg").read_bytes()
    copies = [me / "IMG_100 (1).jpg", me / "화면" / "x.jpg"]
    for i, p in enumerate(copies):
        p.write_bytes(first)
    large = bytearray(grainy(5))
    (me / "화면" / "L1.jpg").write_bytes(large)
    large[len(large) // 2] ^= 1  # as large, and the same at both ends: of one picture another
    (me / "화면" / "L2.jpg").write_bytes(large)
    pages = {f"{i}.jpg": drawn(RED, i) for i in range(3)}
    bound(me / "가.zip", pages)
    (me / "나.cbz").write_bytes((me / "가.zip").read_bytes())
    lid = made(client, h)["id"]
    assert piles(client, h, lid)["same"] == 2
    d = client.get(f"{API}/{lid}/same", headers=h).json()
    assert (d["photos"], d["zips"], d["files"], d["bytes"]) == (1, 1, 2, 2 * len(first)) and [k for k, _ in d["keep"]] == ["full", "placed", "old", "short"]
    assert [x["path"] for x in d["sets"][0]] == ["사진/20240501_제주/IMG_100.jpg", "사진/화면/x.jpg", "사진/IMG_100 (1).jpg"]  # the first is kept: put away, and the oldest
    assert client.get(f"{API}/{lid}/same?by=short", headers=h).json()["sets"][0][0]["path"] == "사진/IMG_100 (1).jpg"

    got = client.post(f"{API}/{lid}/same", headers=h, json={"of": "photos", "by": "placed"}).json()
    assert (got["moved"], got["bytes"], got["more"], got["left"]) == (2, 2 * len(first), 0, []) and not any(p.exists() for p in copies)
    trash = site / "data" / "alice" / ".trash" / "사진"
    assert (trash / "화면" / "x.jpg").read_bytes() == first and client.get(f"{API}/{lid}/moves", headers=h).json()["moves"][0]["trash"]
    assert piles(client, h, lid)["same"] == 1 and not client.get(f"{API}/{lid}/same", headers=h).json()["sets"]
    assert client.post(f"{API}/{lid}/undo", headers=h, json={"batch": got["batch"]}).json()["moved"] == 2 and all(p.read_bytes() == first for p in copies)

    # the person's own choice of which stays; a set they leave alone; a file that changed meanwhile
    client.post(f"{API}/{lid}/look-again", headers=h)
    assert piles(client, h, lid)["same"] == 2
    assert client.post(f"{API}/{lid}/same", headers=h, json={"of": "zips", "by": "placed", "but": ["사진/나.cbz"]}).json()["moved"] == 0
    copies[1].write_bytes(first + b"1")
    got = client.post(f"{API}/{lid}/same", headers=h, json={"of": "photos", "keep": ["사진/IMG_100 (1).jpg"]}).json()
    assert got["moved"] == 1 and [x["path"] for x in got["left"]] == ["사진/화면/x.jpg"] and copies[0].exists() and copies[1].exists() and not (me / "20240501_제주" / "IMG_100.jpg").exists()
    assert client.post(f"{API}/{lid}/same", headers=h, json={"of": "zips", "keep": ["사진/나.cbz"]}).json()["moved"] == 1 and not (me / "가.zip").exists() and (me / "나.cbz").exists()


def grainy(seed: int, size=(900, 700)) -> bytes:
    """A photo of some hundred KB: each of its points is its own."""
    rng, out = np.random.default_rng(seed), io.BytesIO()
    Image.fromarray(rng.integers(0, 255, (size[1], size[0], 3), np.uint8)).save(out, "JPEG", quality=85)
    return out.getvalue()


def beside(data: bytes, kind: int, words: bytes) -> bytes:
    """A JPEG with something more written in it, beside its picture."""
    return data[:2] + bytes((0xFF, kind)) + (len(words) + 2).to_bytes(2, "big") + words + data[2:]


def test_photos_are_one_by_the_bits_of_the_picture_whatever_else_their_files_say(client, key, site):  # noqa: F811
    """When, where and by what it was taken, which way up it is, its colours' profile, a word, a film on its end: all of it is beside
    the picture in the file. Another picture is one made smaller, one pressed again, one of which a single bit is another."""
    h, me = as_user(key), site / "data" / "alice" / "사진"
    plain = grainy(1)
    says = Image.Exif()
    says[Base.Model] = "Canon R5"
    says.get_ifd(IFD.Exif)[Base.DateTimeOriginal] = "2024:05:02 09:00:00"
    turned = Image.Exif()
    turned[Base.Orientation] = 6
    (me / "20240501_제주" / "full.jpg").write_bytes(beside(plain, 0xE1, b"Exif\0\0" + says.tobytes().removeprefix(b"Exif\0\0")))
    (me / "화면" / "turned.jpg").write_bytes(beside(plain, 0xE1, b"Exif\0\0" + turned.tobytes().removeprefix(b"Exif\0\0")))
    (me / "화면" / "bare.jpg").write_bytes(plain)
    (me / "화면" / "bare too.jpg").write_bytes(plain)  # to the last byte
    (me / "화면" / "profile.jpg").write_bytes(beside(plain, 0xE2, b"ICC_PROFILE\0\1\1" + ImageCms.ImageCmsProfile(ImageCms.createProfile("XYZ")).tobytes()))
    (me / "화면" / "word.jpg").write_bytes(beside(plain, 0xFE, "보낸 사람: 나".encode()))
    (me / "화면" / "film.jpg").write_bytes(plain + b"MotionPhoto" + bytes(range(256)) * 900)
    with Image.open(io.BytesIO(plain)) as im:
        im.load()
        im.save(me / "화면" / "pressed.jpg", quality=85)
        im.resize((450, 350)).save(me / "화면" / "smaller.jpg", quality=95)
        im.save(me / "화면" / "a.png")
        words = PngImagePlugin.PngInfo()
        words.add_text("Comment", "x" * 90_000)
        im.save(me / "화면" / "b.png", pnginfo=words, compress_level=6)
    bit = bytearray(plain)
    bit[len(bit) // 2] ^= 1
    (me / "화면" / "bit.jpg").write_bytes(bit)
    lid = made(client, h)["id"]
    settled(client, h, lid)
    d = client.get(f"{API}/{lid}/same", headers=h).json()
    got = sorted((sorted(x["name"] for x in one) for one in d["sets"]), key=len)
    jpegs = ["bare too.jpg", "bare.jpg", "film.jpg", "full.jpg", "profile.jpg", "turned.jpg", "word.jpg"]
    assert got in ([["a.png", "b.png"], jpegs], [sorted([*jpegs, "a.png", "b.png"])])  # of a PNG made of a JPEG the points are the same too; where that is seen, they are one
    assert piles(client, h, lid)["same"] == len(got) == d["photos"]
    kept = next(one for one in d["sets"] if len(one) > 2)[0]
    assert (kept["name"], kept["camera"]) == ("full.jpg", "Canon R5")  # the one that says the most of itself
    got = client.post(f"{API}/{lid}/same", headers=h, json={"of": "photos"}).json()
    assert got["moved"] == d["files"] and piles(client, h, lid)["same"] == 0
    assert all((me / "화면" / n).exists() for n in ("pressed.jpg", "smaller.jpg", "bit.jpg")) and not (me / "화면" / "turned.jpg").exists()
    assert client.post(f"{API}/{lid}/undo", headers=h, json={"batch": got["batch"]}).json()["moved"] == d["files"] and (me / "화면" / "turned.jpg").exists()


def test_what_was_written_of_the_pictures_before_it_was_asked_of_their_bits_is_written_anew(tmp_path):
    """An index of a day when two pictures were held to each other the way up they are shown, and by their small ones alone."""
    plain = grainy(2)
    turned = Image.Exif()
    turned[Base.Orientation] = 3
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "a.jpg").write_bytes(plain)
    (tmp_path / "p" / "b.jpg").write_bytes(beside(plain, 0xE1, b"Exif\0\0" + turned.tobytes().removeprefix(b"Exif\0\0")))
    d = {"index": str(tmp_path / "ix"), "root": str(tmp_path), "top": "p", "inbox": [""], "threads": 1}
    photowork.index(d, threading.Event())
    with closing(sqlite3.connect(tmp_path / "ix" / "index.db")) as db:
        db.executescript("DROP INDEX faces_head; ALTER TABLE faces DROP COLUMN head; UPDATE faces SET whole = 'w' || id;")
    photowork.index(d, threading.Event())
    with closing(photoindex.Index(tmp_path / "ix")) as at:
        assert [[x[1] for x in one] for one in at.alike()[0]] == [["p/a.jpg", "p/b.jpg"]]


def test_photos_held_to_each_other_a_few_at_a_time_are_all_found_and_keep_nobody_waiting(tmp_path, monkeypatch):
    """Each file is opened once for it, which takes long where there are many: what comes meanwhile is read between two turns."""
    monkeypatch.setattr(photowork, "EARLY", 0.0)
    monkeypatch.setattr(photowork, "BATCH", 2)
    (tmp_path / "p").mkdir()
    for k in range(6):
        plain = grainy(20 + k, (300, 200))
        (tmp_path / "p" / f"{k}a.jpg").write_bytes(plain)
        (tmp_path / "p" / f"{k}b.jpg").write_bytes(beside(plain, 0xFE, b"a word"))
    d = {"index": str(tmp_path / "ix"), "root": str(tmp_path), "top": "p", "inbox": [""], "threads": 1}
    turns, near = [], photoindex.Index.unfaced

    def some(at, n):
        got = near(at, n)
        if got and len(turns) == 1:  # one comes in the middle of it
            (tmp_path / "p" / "late.jpg").write_bytes(grainy(20, (300, 200)))
            with at.writes():
                at.db.execute("INSERT INTO photos (path, folder, name, size, mtime) VALUES ('p/late.jpg', 'p', 'late.jpg', ?, ?)", ((st := (tmp_path / "p" / "late.jpg").stat()).st_size, st.st_mtime))
        turns.append((len(got), at.counts()["photos"] - at.db.execute("SELECT COUNT(*) FROM photos WHERE read = 0").fetchone()[0]))
        return got
    monkeypatch.setattr(photoindex.Index, "unfaced", some)
    photowork.index(d, threading.Event())
    with closing(photoindex.Index(tmp_path / "ix")) as at:
        assert [[x[1][2:] for x in one] for one in at.alike()[0]] == [["0a.jpg", "0b.jpg", "late.jpg"]] + [[f"{k}a.jpg", f"{k}b.jpg"] for k in range(1, 6)]
    assert turns[0] == (4, 12) and turns[2] == (4, 13)  # it was read before the next turn


def test_the_pages_of_a_book_are_no_copies_of_each_other(client, key, site):  # noqa: F811
    """Its empty pages are one picture and its covers one file, and none of them is to be put away."""
    h, me = as_user(key), site / "data" / "alice" / "사진"
    for n in (1, 2, 3):
        shot(me / "만화" / f"{n}.jpg", (255, 255, 255), seed=400)
    lid = made(client, h)["id"]
    assert piles(client, h, lid)["same"] == 1
    client.patch(f"{API}/{lid}", headers=h, json={"books": ["만화"]})
    assert piles(client, h, lid)["same"] == 0 and client.post(f"{API}/{lid}/same", headers=h, json={"of": "photos"}).json()["moved"] == 0


def test_what_a_file_is_called_has_no_part_in_whether_it_is_another_ones_copy(client, key, site):  # noqa: F811
    """Of two photos the bits of the pictures are compared, and nothing else: not the name, its letters' size, its ending, the folder, the time."""
    h, me = as_user(key), site / "data" / "alice" / "사진"
    large = grainy(7)  # as large as photos are: first told apart by their two ends
    names = ["IMG_7.jpg", "img_7.JPG", "사본 - 무제.jpeg", unicodedata.normalize("NFD", "제주 바다.jpg"), "20240501_제주/IMG_7.jpg", "화면/전혀 다른 이름 #1 (2).jpg", "화면/ 앞에 빈칸.jpg"]
    for i, name in enumerate(names):
        (me / name).write_bytes(large)
        os.utime(me / name, (1_700_000_000 + 86400 * i,) * 2)
    (me / "화면" / "IMG_7.jpg").write_bytes(large[:200_000] + bytes((large[200_000] ^ 1,)) + large[200_001:])  # the same name and size, another picture
    lid = made(client, h)["id"]
    assert piles(client, h, lid)["same"] == 1
    got = client.get(f"{API}/{lid}/same", headers=h).json()["sets"]
    assert [sorted(x["path"] for x in one) for one in got] == [sorted(f"사진/{n}" for n in names)]


def test_a_copy_that_comes_after_the_others_were_found_is_found(client, key, site):  # noqa: F811
    h, me = as_user(key), site / "data" / "alice" / "사진"
    large = grainy(7)
    for name in ("a.jpg", "b.jpg"):
        (me / name).write_bytes(large)
    bound(me / "가.zip", {f"{i}.jpg": drawn(RED, i) + bytes(90_000) for i in range(3)})
    (me / "나.zip").write_bytes((me / "가.zip").read_bytes())
    lid = made(client, h)["id"]
    assert piles(client, h, lid)["same"] == 2

    def sets(of="photos"):
        client.post(f"{API}/{lid}/look-again", headers=h)
        settled(client, h, lid)
        return [sorted(x["path"].rpartition("/")[2] for x in one) for one in client.get(f"{API}/{lid}/same", headers=h, params={"of": of}).json()["sets"]]
    # a third beside two that are known, of the photos and of the zips
    (me / "화면" / "c.jpg").write_bytes(large)
    (me / "화면" / "다.zip").write_bytes((me / "가.zip").read_bytes())
    assert sets() == [["a.jpg", "b.jpg", "c.jpg"]] and sets("zips") == [["가.zip", "나.zip", "다.zip"]]
    # one that was put away and is there again, when one alone was left
    assert client.post(f"{API}/{lid}/same", headers=h, json={"of": "photos"}).json()["moved"] == 2 and sets() == []
    (me / "d.jpg").write_bytes(large)
    assert [len(x) for x in sets()] == [2]
    # as large as those and with the same ends, and another file all the same
    (me / "e.jpg").write_bytes(large[:200_000] + bytes((large[200_000] ^ 1,)) + large[200_001:])
    assert [len(x) for x in sets()] == [2]


def test_what_an_earlier_release_read_whole_is_found_by_a_copy_that_came_later(tmp_path):
    """Its index says nothing of the ends of those: they are read then, and only then."""
    place, root, at = photowork.filecore.Storage(tmp_path / "root"), tmp_path / "root", photoindex.Index(tmp_path / "index")
    (root / "b").mkdir(parents=True)
    for name in ("a.jpg", "b.jpg", "c.jpg", "b/d.jpg", "가.zip", "나.zip", "다.zip"):
        (root / name).write_bytes((b"x" if name != "b/d.jpg" else b"y") * (300_000 + 7 * name.endswith("zip")))
    seen = lambda names: {n: (os.stat(root / n).st_size, os.stat(root / n).st_mtime) for n in names}  # noqa: E731
    at.meet(seen(["a.jpg", "b.jpg", "b/d.jpg"]))
    at.binds({n: (*v, 1, "") for n, v in seen(["가.zip", "나.zip"]).items()})
    photowork.same(at, place, threading.Event())
    at.db.execute("UPDATE photos SET ends = ''")
    at.db.execute("CREATE TABLE zip_hashes (path TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime REAL NOT NULL, hash TEXT NOT NULL)")
    at.db.execute("INSERT INTO zip_hashes SELECT path, size, mtime, hash FROM zip_same")
    at.db.execute("DROP TABLE zip_same")
    at.close()
    at = photoindex.Index(tmp_path / "index")
    read = []
    opened, place.open_file = place.open_file, lambda path: (read.append(path), opened(path))[1]
    photowork.same(at, place, threading.Event())
    assert sorted(set(read)) == ["a.jpg", "b.jpg"] and len(at.alike()[0]) == len(at.alike()[1]) == 1  # d, as large as they, has ends to be held to theirs
    at.meet(seen(["a.jpg", "b.jpg", "c.jpg", "b/d.jpg"]))
    at.binds({n: (*v, 1, "") for n, v in seen(["가.zip", "나.zip", "다.zip"]).items()})
    read.clear()
    photowork.same(at, place, threading.Event())
    assert [[x[1] for x in one] for some in at.alike() for one in some] == [["a.jpg", "b.jpg", "c.jpg"], ["가.zip", "나.zip", "다.zip"]]
    assert sorted(read) == ["c.jpg", "c.jpg", "가.zip", "나.zip", "다.zip", "다.zip"]  # the ends, and the whole of the new ones alone
    read.clear()
    photowork.same(at, place, threading.Event())
    assert not read
    at.close()


def test_every_copy_is_found_however_many_there_are_at_once(tmp_path):
    """They are read some at a time, and where that cuts a set in two both parts are of it."""
    place, root, at = photowork.filecore.Storage(tmp_path / "root"), tmp_path / "root", photoindex.Index(tmp_path / "index")
    root.mkdir()
    for k in range(50):
        for copy in "abc":
            (root / f"{copy}{k:02}.jpg").write_bytes(bytes([k]) * 140_000)
            (root / f"{copy}{k:02}.zip").write_bytes(bytes([k]) * 140_001)
    now = {n: (os.stat(root / n).st_size, os.stat(root / n).st_mtime) for n in sorted(os.listdir(root))}
    at.meet({n: v for n, v in now.items() if n.endswith("jpg")})
    at.binds({n: (*v, 1, "") for n, v in now.items() if n.endswith("zip")})
    photowork.same(at, place, threading.Event())
    photos, zips = ([{x[1][0] for x in one} for one in some] for some in at.alike())
    assert photos == zips == [{"a", "b", "c"}] * 50
    at.close()


def test_copies_are_found_before_the_pictures_are_looked_at(tmp_path, monkeypatch):
    root, seen = tmp_path / "root", []
    for name in ("a.jpg", "b/other.JPG"):
        (root / "p" / name).parent.mkdir(parents=True, exist_ok=True)
        (root / "p" / name).write_bytes(drawn(RED, 1))
    lend = photoindex.Index.lend
    monkeypatch.setattr(photoindex.Index, "lend", lambda at, *a, **k: (seen.append(len(at.alike()[0])), lend(at, *a, **k) and [])[1])
    photowork.index({"index": str(tmp_path / "index"), "root": str(root), "top": "p", "model": "none"}, threading.Event())
    assert seen and set(seen) == {1}


def test_a_file_that_was_moved_while_it_was_to_be_read_is_held_to_the_others_where_it_is(tmp_path):
    place, root = photowork.filecore.Storage(tmp_path / "root"), tmp_path / "root"
    (root / "b").mkdir(parents=True)
    at = photoindex.Index(tmp_path / "index")
    for name in ("a.jpg", "c.jpg"):
        (root / name).write_bytes(b"x" * 300_000)
    found = {n: (300_000, (root / n).stat().st_mtime) for n in ("a.jpg", "c.jpg")}
    at.meet(found)
    (root / "c.jpg").rename(root / "b" / "c.jpg")  # the index has not heard of it
    photowork.same(at, place, threading.Event())
    assert at.alike() == ([], [])
    at.meet({"a.jpg": found["a.jpg"], "b/c.jpg": found["c.jpg"]})
    photowork.same(at, place, threading.Event())
    assert [[x[1] for x in one] for one in at.alike()[0]] == [["a.jpg", "b/c.jpg"]]
    at.close()


# ── the libraries, several at once and in turns ──


def test_several_folders_become_photo_folders_at_once(client, key, site):  # noqa: F811
    h, me = as_user(key), site / "data" / "alice"
    bound(me / "책" / "상" / "1.zip", {"1.jpg": drawn(RED, 1)})
    bound(me / "책" / "하" / "1.cbz", {"1.jpg": drawn(BLUE, 1), "2.jpg": drawn(BLUE, 2)})
    place = next(p["id"] for p in client.get(API, headers=h).json()["places"] if p["group"] is None)
    r = client.post(API, headers=h, json={"place": place, "paths": ["책/상", "책/하", "책/없다", "책/상"], "books": True})
    d = r.json()
    assert r.status_code == 201 and [(x["name"], x["path"], x["books"]) for x in d["libraries"]] == [("상", "책/상", [""]), ("하", "책/하", [""])] and [x["path"] for x in d["left"]] == ["책/없다"]
    for x in d["libraries"]:
        settled(client, h, x["id"])
    assert {x["name"]: (x["photos"], len(x["faces"])) for x in client.get(API, headers=h).json()["libraries"]} == {"상": (1, 1), "하": (2, 1)}
    assert client.post(API, headers=h, json={"place": place, "paths": ["책/상"]}).status_code == 409


def test_a_folder_with_nothing_but_zips_says_what_was_not_read(client, key, site):  # noqa: F811
    me = site / "data" / "alice" / "묶음"
    bound(me / "1권.zip", {"001.jpg": drawn(RED, 1)})
    bound(me / "모음.zip", {"1권.zip": (me / "1권.zip").read_bytes()})
    (me / "옛날.cbr").write_bytes(b"Rar!")
    h = as_user(key)
    lib = made(client, h, "묶음")
    assert (lib["photos"], lib["read"], lib["wrong"]) == (1, 1, 2)
    assert [(f["path"], f["why"][:14]) for f in client.get(f"{API}/{lib['id']}/faults", headers=h).json()["faults"]] == [("묶음/모음.zip", "그림이 들어 있지 않은 zip"[:14]), ("묶음/옛날.cbr", "zip 이 아닌 묶음은 열지"[:14])]


def test_one_with_much_to_read_does_not_keep_the_others_waiting(monkeypatch):
    monkeypatch.setattr(photos_, "SLICE", 0.0)
    ran, left, first = [], {"큰 것": 3, "작은 것": 1, "또": 1}, threading.Event()

    def run(d, ended):
        ran.append((d["lib"], d["walk"]))
        left[d["lib"]] -= 1
        first.wait(5)
        if left[d["lib"]]:
            assert ended.wait(5)  # until its time is over
        return {}
    hands = photos_.Hands(run, lambda lib, walk: {"lib": lib, "walk": walk}, lambda: [])
    hands.ask("큰 것")
    hands.ask("작은 것")
    hands.ask("또")
    first.set()
    for _ in range(400):
        if not any(map(hands.busy, left)):
            break
        threading.Event().wait(0.02)
        if sum(left.values()) == 1 and hands.at == "큰 것" and not hands.waiting:
            hands.ask("작은 것")  # another waits again
            left["작은 것"] += 1
    assert [x for x, _ in ran][:4] == ["큰 것", "작은 것", "또", "큰 것"] and dict(ran[1:3]) == {"작은 것": True, "또": True} and ("큰 것", True) == ran[0] and ran[3] == ("큰 것", False)
    # and one that is let go of is off it at once, and does not come back
    left["큰 것"] = 2
    n = len(ran)
    hands.ask("큰 것")
    while len(ran) == n:
        threading.Event().wait(0.01)
    assert hands.drop("큰 것", 5) and not hands.busy("큰 것") and len(ran) == n + 1


def test_a_worker_told_to_end_goes_on_where_it_was(tmp_path):
    place = tmp_path / "s"
    for i in range(3):
        bound(place / f"{i}.zip", {f"{k}.jpg": drawn(RED, k) for k in range(2)})
    job = {"index": str(tmp_path / "i"), "root": str(place), "top": "", "books": [""], "threads": 1, "model": ""}
    ended = threading.Event()
    ended.set()
    assert photowork.index(job, ended)["again"] == 1  # none was opened: they are asked for again
    at = photoindex.Index(tmp_path / "i")
    assert at.counts()["photos"] == 0
    photowork.index(job, threading.Event())
    assert at.counts()["read"] == 6
    at.close()


# ── what is kept ──


def test_what_0_32_0_kept_comes_back_to_the_letter_and_the_rest_as_far_as_it_could_say(tmp_path):
    path, before = tmp_path / "vault.db", stores.Form("vault", vault.FORM.steps[:5])
    near = {"kind": "near", "by": "look", "on": True, "how": "some", "if": {"any": False, "of": []}, "within": "0.0"}
    old = {"weighs": {"start": "w", "blocks": [weigh("w", near)]}, "names": {"start": "f", "blocks": [to("f", "{yyyy}")]}}
    with closing(stores.connect(path, before)) as db, db:
        db.executemany("INSERT INTO libraries VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [(k, "alice", k, "x", k, '[""]', "[]", json.dumps(p, separators=(",", ": ")), '{"n": 70}', "alice", 1.5, "[]") for k, p in old.items()])
    assert "the same as before" in stores.check(path, vault.FORM)[1]
    kept = photos_.Kept(stores.connect(path, vault.FORM, isolation_level=None), threading.RLock())
    of = {x.id: x for x in kept.all()}
    assert set(of["weighs"].policy) == {"start", "blocks"} and photorules.policy(of["weighs"].policy) == of["weighs"].policy and photos_.unmet(kept.db) == []
    kept.belong("weighs", "alice", ["x/1.jpg"])
    kept.change(of["weighs"], policy=photorules.policy({"start": "w", "blocks": [weigh("w", near, among="여행", then="a"), ask("a", [("folder", "has", "{picked}")], "x", "f"), to("x", "아니다"), to("f", "{picked}/{yyyy}", "g"), to("g", "늘")]}))
    assert photos_.unmet(kept.db) == [("libraries.policy", 1)]
    kept.db.close()
    stores.back(path, vault.FORM, 5)
    with closing(sqlite3.connect(path)) as db:
        now = {k: json.loads(p) for k, p in db.execute("SELECT id, policy FROM libraries")}
        assert now["names"] == old["names"] and [b["id"] for b in now["weighs"]["blocks"]] == ["w", "x", "g"] and now["weighs"]["blocks"][0] == weigh("w", near)
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'photo_right'").fetchone()


def test_where_the_blocks_stand_is_kept_with_the_policy_and_an_older_release_does_without(tmp_path):
    path, flow = tmp_path / "vault.db", {"start": "f", "blocks": [to("f", "{yyyy}", "g"), to("g", "나머지")]}
    laid = flow | {"blocks": [b | {"at": [0, i]} for i, b in enumerate(flow["blocks"])]}
    db = stores.connect(path, vault.FORM, isolation_level=None)
    db.executemany("INSERT INTO libraries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", [(k, "alice", k, "x", k, '[""]', "[]", json.dumps(p), "{}", "alice", 1.5, "[]", "") for k, p in {"laid": laid, "not": flow}.items()])
    assert photorules.policy(laid) == laid and photos_.laid(db) == [("libraries.policy", 1)]
    db.close()
    stores.back(path, vault.FORM, next(i for i, step in enumerate(vault.FORM.steps) if step.since == "0.39.0"))
    with closing(sqlite3.connect(path)) as db:
        assert {k: json.loads(p) for k, p in db.execute("SELECT id, policy FROM libraries")} == {"laid": flow, "not": flow}


def test_a_block_that_only_stands_elsewhere_changes_nothing_that_was_counted(client, key, site):  # noqa: F811
    h = as_user(key)
    lid = made(client, h)["id"]
    flow = {"start": "f", "blocks": [to("f", "화면", "w"), weigh("w", {"kind": "near", "by": "look"})]}
    client.patch(f"{API}/{lid}", headers=h, json={"policy": flow})
    client.post(f"{API}/{lid}/try", headers=h, json={"policy": flow})
    settled(client, h, lid)
    policy = lambda: client.get(f"{API}/{lid}/policy", headers=h).json()  # noqa: E731
    was = policy()
    assert was["trial"]["n"]
    laid = was["policy"] | {"blocks": [b | {"at": [i, 0]} for i, b in enumerate(was["policy"]["blocks"])]}
    client.patch(f"{API}/{lid}", headers=h, json={"policy": laid})
    now = policy()
    assert now["trial"] == was["trial"] and now["policy"] == laid and piles(client, h, lid)["judged"] == piles(client, h, lid)["judge"]
    client.patch(f"{API}/{lid}", headers=h, json={"policy": laid | {"start": "w"}})
    assert not policy()["trial"].get("n")


def test_a_name_that_begins_with_what_is_not_seen_begins_with_what_is(client, key, site):  # noqa: F811
    h, me = as_user(key), site / "data" / "alice" / "사진"
    for i, name in enumerate(("\u200e영수증 1.jpg", " 영수증 2.jpg", "영수증 3.jpg", "[스캔] 영수증 4.jpg")):
        shot(me / "새로" / name, RED, f"2024:05:0{i + 1} 10:00:00", seed=200 + i)
    lid = made(client, h)["id"]
    asked = lambda op: client.post(f"{API}/{lid}/holds", headers=h, json={"if": {"of": [{"field": "name", "op": op, "value": "영수증"}]}}).json()  # noqa: E731
    assert (asked("starts")["total"], asked("starts")["near"]) == (3, {"n": 1, "text": "[스캔] 영수증 4.jpg"})
    assert (asked("has")["total"], asked("has")["near"]) == (4, None)
