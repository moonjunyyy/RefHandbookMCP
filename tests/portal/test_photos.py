"""The photo folders (portal/photos.py, docs/photos.md): a folder of a storage place looked after as photos — read, looked
at, put away by a policy of the person's own rules, found by a picture — over real files, with the tests' small model."""
import base64
import io
import json
import sqlite3
import struct
import threading
import time
import zipfile
import zlib
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from PIL.ExifTags import GPS, IFD, Base

from portal import blockflow, filecore, names, photoindex, photorules, photowork, photozip, stores, vault
from portal import photos as photos_
from portal.config import Settings
from portal.vault import Registry, create_app

from .conftest import SITE
from .test_vault import ISS, as_user
from .test_vault import key as _signing_key

API = "/photos/api/v1/libraries"
MODEL = Path(__file__).parent.parent / "photo-model"
key = _signing_key
RED, GREEN, BLUE = (200, 40, 40), (40, 180, 60), (40, 60, 200)


def picture(colour, size=(640, 480), seed=0) -> Image.Image:
    """A colour with a little of its own on it."""
    rng = np.random.default_rng(seed)
    a = np.clip(np.array(colour)[None, None] + rng.normal(0, 6, (size[1] // 16, size[0] // 16, 3)), 0, 255).astype(np.uint8)
    return Image.fromarray(a).resize(size, Image.Resampling.BICUBIC)


def shot(path: Path, colour, taken: str | None = None, camera: str = "", at=None, size=(640, 480), seed=0) -> Path:
    """A photo: such a picture, and what a camera writes beside it."""
    im = picture(colour, size, seed)
    exif = Image.Exif()
    if camera:
        exif[Base.Model] = camera
    if taken:
        exif.get_ifd(IFD.Exif)[Base.DateTimeOriginal] = taken
    if at:
        g = exif.get_ifd(IFD.GPSInfo)
        g[GPS.GPSLatitudeRef], g[GPS.GPSLatitude] = "N", (at[0], 0.0, 0.0)
        g[GPS.GPSLongitudeRef], g[GPS.GPSLongitude] = "E", (at[1], 0.0, 0.0)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, **({"exif": exif} if path.suffix != ".png" else {}))
    return path


@pytest.fixture
def site(tmp_path):
    """alice's photos: two days put away, screenshots, two new ones at the top; a project's folder beside."""
    me = tmp_path / "data" / "alice" / "사진"
    for i in range(6):
        shot(me / "20240501_제주" / f"IMG_{100 + i}.jpg", RED, f"2024:05:01 10:{i:02d}:00", "Pixel 9", (33.4, 126.5), seed=i)
        shot(me / "20240712_산" / f"IMG_{300 + i}.jpg", GREEN, f"2024:07:12 09:{i:02d}:00", "Pixel 9", (35.3, 127.7), seed=10 + i)
        shot(me / "화면" / f"Screenshot_{i}.png", BLUE, size=(400, 800), seed=20 + i)
    shot(me / "IMG_106.jpg", RED, "2024:05:01 10:30:00", "Pixel 9", seed=40)
    shot(me / "IMG_900.jpg", GREEN, "2024:07:13 08:00:00", "Pixel 9", seed=41)
    (me / "notes.txt").write_text("not a photo")
    (me / "broken.jpg").write_bytes(b"\xff\xd8\xff nothing")
    (me / ".thumb.jpg").write_bytes(b"hidden")
    shot(tmp_path / "project" / "lab" / "shots" / "a.jpg", BLUE)
    (tmp_path / "data" / "bob").mkdir(parents=True)
    return tmp_path


def app_for(tmp_path, key, site, model=str(MODEL), threads=2, **kw):
    s = Settings(audit_log=str(tmp_path / "a.log"), sso_issuer=ISS, site_file=str(SITE), photo_model=model, photo_threads=threads)
    app = create_app(s, Registry(":memory:"), key.public_key(), roots=f"{site}/data/{{user}}=storage,{site}/project/{{group}}=project",
                     data_dir=str(tmp_path / "state"), groups_of=lambda uid: ["lab"] if uid in ("alice", "carol") else [],
                     projects_of=lambda uid: {"lab"} if uid in ("alice", "carol") else set(), photo_work=photowork.index, **kw)
    return TestClient(app)


@pytest.fixture
def client(tmp_path, key, site):
    return app_for(tmp_path, key, site)


def settled(client, h, lid):
    """The library once the reading is done."""
    hands = client.app.state.photos
    for _ in range(600):
        d = client.get(f"{API}/{lid}", headers=h).json()
        if not hands.busy(lid):
            return client.get(f"{API}/{lid}", headers=h).json()
        threading.Event().wait(0.02)
    raise AssertionError(d)


def made(client, h, path="사진", group=None, **more):
    places = client.get(API, headers=h).json()["places"]
    pid = next(p["id"] for p in places if p["group"] == group)
    r = client.post(API, headers=h, json={"place": pid, "path": path, **more})
    assert r.status_code == 201, r.text
    return settled(client, h, r.json()["id"])


def unpack(data: bytes) -> tuple[dict, list[bytes]]:
    n = struct.unpack("<I", data[:4])[0]
    head, at, out = json.loads(data[4:4 + n]), 4 + n, []
    for x in head["items"]:
        out.append(data[at:at + x["size"]])
        at += x["size"]
    return head, out


def photos(client, h, lid, **asked):
    return client.post(f"{API}/{lid}/find", headers=h, json=asked).json()


def test_a_folder_is_read_as_photos_and_says_what_stands_in_it(client, key, site):
    alice = as_user(key)
    assert client.get(API).status_code == 401
    lib = made(client, alice)
    assert (lib["name"], lib["path"], lib["group"], lib["ro"]) == ("사진", "사진", None, False)
    assert (lib["photos"], lib["read"], lib["looked"], lib["wrong"]) == (21, 20, 20, 1)
    assert {f["path"]: (f["n"], f["waiting"], f["target"]) for f in lib["folders"]} == {
        "": (3, True, False), "20240501_제주": (6, False, True), "20240712_산": (6, False, True), "화면": (6, False, True)}
    assert lib["waiting"] == 3
    one = next(p for p in photos(client, alice, lib["id"])["photos"] if p["name"] == "IMG_100.jpg")
    assert (one["width"], one["height"], one["camera"], one["own"], one["at"]) == (640, 480, "Pixel 9", True, [33.4, 126.5])
    assert datetime.fromtimestamp(one["taken"], timezone.utc).isoformat() == "2024-05-01T10:00:00+00:00"
    # asked, the days of all of them by the time they were taken: where each begins (site-frame U121); none by name
    every = photos(client, alice, lib["id"], n=60)["photos"]
    day = lambda p: None if p["taken"] is None else p["taken"] // 86400
    d = photos(client, alice, lib["id"], n=1, spans=True)
    assert d["spans"] == [{"at": p["taken"], "first": k} for k, p in enumerate(every) if k == 0 or day(p) != day(every[k - 1])] and len(d["photos"]) == 1
    assert len(d["spans"]) > 1 and "spans" not in photos(client, alice, lib["id"]) and "spans" not in photos(client, alice, lib["id"], folder="화면", order="name", spans=True)
    # its face: the newest of each folder, then the newest
    faces = client.get(API, headers=alice).json()["libraries"][0]["faces"]
    named = {p["id"]: p["name"] for p in photos(client, alice, lib["id"], n=60)["photos"]}
    assert len(set(faces)) == 4 and [named[i] for i in faces[1:3]] == ["IMG_900.jpg", "IMG_305.jpg"]
    # a file that is no picture is named with why, and is not opened again
    assert [f["path"] for f in client.get(f"{API}/{lib['id']}/faults", headers=alice).json()["faults"]] == ["사진/broken.jpg"]
    # the photos are as they were, and nothing was made beside them
    assert sorted(p.name for p in (site / "data" / "alice" / "사진").iterdir()) == sorted([".thumb.jpg", "20240501_제주", "20240712_산", "IMG_106.jpg", "IMG_900.jpg", "broken.jpg", "notes.txt", "화면"])


def test_the_small_pictures_come_several_at_once_upright_and_small(client, key, site):
    alice = as_user(key)
    exif = Image.Exif()
    exif[0x0112] = 6  # lies on its side
    at = site / "data" / "alice" / "사진" / "화면" / "turned.jpg"
    Image.new("RGB", (800, 600), RED).save(at, exif=exif)
    lib = made(client, alice)
    got = photos(client, alice, lib["id"], where={"of": [{"field": "name", "op": "has", "value": "turned"}]})["photos"]
    assert [(p["width"], p["height"]) for p in got] == [(600, 800)]
    r = client.get(f"{API}/{lib['id']}/thumbs?ids={got[0]['id']},999999,x", headers=alice)
    head, bodies = unpack(r.content)
    assert [x["id"] for x in head["items"]] == [got[0]["id"]]
    assert Image.open(io.BytesIO(bodies[0])).size == (256, 341)


def test_what_is_very_long_is_cut_not_pressed_together_and_the_ones_made_before_are_made_again(client, key, site, tmp_path):
    def longs(w, h, box):
        im = Image.new("RGB", (w, h), BLUE)
        im.paste(RED, box)
        kept = io.BytesIO()
        im.save(kept, "PNG")
        said, small = photowork.read(io.BytesIO(kept.getvalue()), "a.png", 0.0)
        assert (said["width"], said["height"]) == (w, h)
        return Image.open(io.BytesIO(small)).convert("RGB")

    def red(im):
        a = np.asarray(im, int)
        return bool((np.abs(a - np.array(RED)).max(axis=2) < 24).all())
    tall, wide = longs(100, 3000, (0, 0, 100, 800)), longs(3000, 100, (1100, 0, 1900, 100))
    assert (tall.size, wide.size) == ((256, 2048), (2048, 256)) and red(tall) and red(wide)  # where it begins, and its middle
    assert longs(100, 800, (0, 0, 100, 400)).size == (256, 2048)  # all of one that is not longer

    alice, top = as_user(key), site / "data" / "alice" / "사진" / "화면"
    long = shot(top / "long.png", RED, size=(64, 1600))
    lib = made(client, alice)
    index = next(tmp_path.rglob("index.db"))
    with closing(sqlite3.connect(index)) as db:  # as a version before left it
        ids = dict(db.execute("SELECT name, id FROM photos"))
        db.execute("DELETE FROM meta WHERE key = 'long'")
        db.commit()
    small = index.parent / "small" / f"{ids[long.name] % 256:02x}" / str(ids[long.name])
    other = index.parent / "small" / f"{ids['IMG_300.jpg'] % 256:02x}" / str(ids["IMG_300.jpg"])
    for p in (small, other):
        p.write_bytes(b"old")
    for _ in range(2):
        client.post(f"{API}/{lib['id']}/look-again", headers=alice)
        one = settled(client, alice, lib["id"])
    assert one["looked"] == one["read"] and Image.open(small).size == (256, 2048) and other.read_bytes() == b"old"  # it alone
    small.write_bytes(b"kept")
    client.post(f"{API}/{lib['id']}/look-again", headers=alice)
    settled(client, alice, lib["id"])
    assert small.read_bytes() == b"kept"  # once


def test_a_photo_that_moved_keeps_what_is_known_of_it_and_one_that_changed_is_read_again(client, key, site):
    alice = as_user(key)
    lib = made(client, alice)
    top = site / "data" / "alice" / "사진"
    before = {p["name"]: p["id"] for p in photos(client, alice, lib["id"])["photos"]}
    (top / "20240501_제주" / "IMG_100.jpg").rename(top / "화면" / "IMG_100.jpg")  # over SMB, say
    (top / "20240501_제주" / "IMG_101.jpg").unlink()
    shot(top / "20240501_제주" / "IMG_102.jpg", BLUE, "2024:05:01 10:02:00", seed=99, size=(320, 320))
    client.post(f"{API}/{lib['id']}/look-again", headers=alice)
    lib = settled(client, alice, lib["id"])
    now = {p["name"]: p for p in photos(client, alice, lib["id"])["photos"]}
    assert now["IMG_100.jpg"]["id"] == before["IMG_100.jpg"] and now["IMG_100.jpg"]["folder"] == "화면"
    assert "IMG_101.jpg" not in now and now["IMG_102.jpg"]["width"] == 320
    assert (lib["photos"], lib["looked"]) == (20, 19)
    assert not (tmp := photoindex.owner_dir(Path(str(site)) / "state", lib["id"]) / "small" / f"{before['IMG_101.jpg'] % 256:02x}" / str(before["IMG_101.jpg"])).exists(), tmp


def test_photos_that_are_to_be_moved_are_offered_folders_wherever_they_are(client, key, site):
    """One that was put away long ago and is not out of place is asked about as one that waits is: the page that moves it says the same things first."""
    alice = as_user(key, "alice")
    lib = made(client, alice)
    at = f"{API}/{lib['id']}"
    of = {p["name"]: p for p in client.post(f"{at}/find", json={"n": 100}, headers=alice).json()["photos"]}

    def offers(*names):
        return client.post(f"{at}/offers", json={"photos": [of[n]["id"] for n in names]}, headers=alice).json()
    own = offers("IMG_102.jpg")
    assert own["of"] == own["asked"] == 1 and own["folders"][0]["folder"] == "20240501_제주" and own["folders"][0]["here"] and own["folders"][0]["why"]  # where it is comes first, and it is said that it is there
    assert own["other"] == []  # and nothing else has anything of it
    assert offers("IMG_106.jpg")["folders"][0] | {"why": 0} == {"folder": "20240501_제주", "n": 1, "score": offers("IMG_106.jpg")["folders"][0]["score"], "new": False, "loose": False, "here": False, "why": 0}
    both = offers("IMG_102.jpg", "IMG_103.jpg", "IMG_302.jpg")
    assert [(x["folder"], x["n"]) for x in both["folders"]][:1] == [("20240501_제주", 2)] and "20240712_산" in [x["folder"] for x in both["folders"]] and not any(x["here"] for x in both["folders"])
    # one in the wrong folder, moved there by hand, is told of the right one; and the folder that got one lately is named
    client.post(f"{at}/move", json={"moves": [{"id": of["IMG_303.jpg"]["id"], "to": "화면"}]}, headers=alice)
    settled(client, alice, lib["id"])
    stray = offers("IMG_303.jpg")
    assert stray["folders"][0]["folder"] == "20240712_산" and not stray["folders"][0]["here"] and not stray["other"]
    assert offers("IMG_102.jpg")["lately"] == ["화면"] or "화면" in [x["folder"] for x in offers("IMG_102.jpg")["folders"] + offers("IMG_102.jpg")["other"]]
    # one that is right where it is is moved all the same: where it would go if that folder were not
    client.patch(at, json={"policy": {"rules": [{"kind": "near", "by": "look", "how": "much"}, {"kind": "used", "lately": 7}]}}, headers=alice)
    own = offers("IMG_102.jpg")
    assert own["folders"][0]["folder"] == "20240501_제주" and own["folders"][0]["here"] and "화면" in [x["folder"] for x in own["folders"] + own["other"]] and not any(x["here"] for x in own["other"])
    assert client.post(f"{at}/offers", json={"photos": []}, headers=alice).status_code == 400
    assert client.post(f"{at}/offers", json={"photos": [10 ** 9]}, headers=alice).json() == {"of": 0, "asked": 0, "folders": [], "other": [], "lately": ["화면"]}


def test_a_policy_suggests_a_folder_and_says_which_rule_did(client, key):
    alice = as_user(key)
    lib = made(client, alice)
    s = client.get(f"{API}/{lib['id']}/suggest", headers=alice).json()
    by = {p["name"]: (g["folder"], p) for g in s["groups"] for p in g["photos"]}
    assert s["total"] == 3 and by["IMG_106.jpg"][0] == "20240501_제주" and by["IMG_900.jpg"][0] == "20240712_산"
    first = by["IMG_106.jpg"][1]["to"][0]
    assert first["score"] > 0.5 and {(b, i) for b, i, _ in first["why"]} == {("b1", 0), ("b1", 1)} and not first["new"]  # the look and the time
    assert by["IMG_106.jpg"][1]["way"] == [["b1", ""]]
    # rules of the person's own: only by the date in the name; then screenshots, and a folder that is not there yet
    p = {"rules": [{"kind": "dated", "same": "day", "slack": "0:1", "how": "must"}]}
    assert client.patch(f"{API}/{lib['id']}", headers=alice, json={"policy": p}).status_code == 200
    by = {p["name"]: g["folder"] for g in client.get(f"{API}/{lib['id']}/suggest", headers=alice).json()["groups"] for p in g["photos"]}
    assert by["IMG_106.jpg"] == "20240501_제주" and by["IMG_900.jpg"] == "20240712_산"  # the day after, within a day
    p = {"rules": [{"kind": "put", "to": "모음/{yyyy}/{mm}", "if": {"of": [{"field": "camera", "op": "is", "value": "Pixel 9"}]}}]}
    client.patch(f"{API}/{lib['id']}", headers=alice, json={"policy": p})
    g = {x["photos"][0]["name"]: x for x in client.get(f"{API}/{lib['id']}/suggest", headers=alice).json()["groups"]}
    assert (g["IMG_106.jpg"]["folder"], g["IMG_106.jpg"]["new"]) == ("모음/2024/05", True) and g["broken.jpg"]["folder"] is None


def test_what_a_policy_can_be_made_of_is_told_and_what_it_cannot_is_refused(client, key):
    alice = as_user(key)
    lib = made(client, alice)
    d = client.get(f"{API}/{lib['id']}/policy", headers=alice).json()
    assert [k["id"] for k in d["tables"]["kinds"]] == ["near", "dated", "used", "named"]
    assert {b["id"]: [e for e, _ in b["exits"]] for b in d["tables"]["blocks"]} == {"ask": ["yes", "no"], "folder": ["then"], "weigh": ["then", "unsure"], "make": ["then"]}
    assert [v for v, _ in next(k for k in d["tables"]["kinds"] if k["id"] == "near")["options"]["by"]["choices"]] == ["look", "time", "place", "number"]
    fields = {f["id"]: f for f in d["tables"]["fields"]}
    assert fields["camera"]["ops"][0]["choices"] == [["Pixel 9", "Pixel 9"]] and {v for v, _ in fields["kind"]["ops"][0]["choices"]} == {"jpg", "png"}
    en = client.get(f"{API}/{lib['id']}/policy", headers={**alice, "Accept-Language": "en"}).json()
    assert not any("가" <= c <= "힣" for c in json.dumps(en["tables"], ensure_ascii=False))
    for bad in ({"rules": [{"kind": "guess"}]}, {"rules": "x"}, {}, {"rules": [{"kind": "put", "to": "a"}]},
                {"rules": [{"kind": "put", "to": "../a", "if": {"of": [{"field": "name", "op": "has", "value": "x"}]}}]},
                {"rules": [{"kind": "put", "to": "a/{who}", "if": {"of": [{"field": "name", "op": "has", "value": "x"}]}}]},
                {"rules": [{"kind": "near", "if": {"of": [{"field": "taken", "op": "from", "value": "soon"}]}}]},
                {"rules": [{"kind": "near"}] * 30}):
        assert client.patch(f"{API}/{lib['id']}", headers=alice, json={"policy": bad}).status_code == 400, bad


def test_a_policy_is_tried_on_what_is_put_away_and_one_is_made_from_the_folders(client, key):
    alice = as_user(key)
    lib = made(client, alice)
    tried = client.post(f"{API}/{lib['id']}/try", headers=alice, json={"policy": {"rules": [{"kind": "near", "by": "look"}]}}).json()["trial"]
    assert (tried["n"], tried["first"], tried["shown"]) == (18, 1.0, 1.0)
    fitted = client.post(f"{API}/{lib['id']}/fit", headers=alice).json()  # too few to choose by: the one it began with
    assert [r["kind"] for r in fitted["policy"]["blocks"][0]["rules"]] == ["near", "near"]
    client.patch(f"{API}/{lib['id']}", headers=alice, json={"policy": fitted["policy"]})
    assert client.post(f"{API}/{lib['id']}/try", headers=alice, json=fitted).json()["trial"] == client.get(f"{API}/{lib['id']}/policy", headers=alice).json()["trial"]


def test_photos_are_moved_when_the_person_says_so_never_over_another_and_taken_back(client, key, site):
    alice = as_user(key)
    lib = made(client, alice)
    top = site / "data" / "alice" / "사진"
    ids = {p["name"]: p["id"] for p in photos(client, alice, lib["id"])["photos"]}
    r = client.post(f"{API}/{lib['id']}/move", headers=alice, json={"moves": [{"id": ids["IMG_106.jpg"], "to": "20240501_제주"}, {"id": ids["IMG_900.jpg"], "to": "새 폴더/2024"}]}).json()
    assert r["moved"] == 2 and r["left"] == [] and (top / "20240501_제주" / "IMG_106.jpg").is_file() and (top / "새 폴더" / "2024" / "IMG_900.jpg").is_file()
    d = client.get(f"{API}/{lib['id']}", headers=alice).json()
    assert d["waiting"] == 1 and {f["path"]: f["n"] for f in d["folders"]}["20240501_제주"] == 7
    # a name that is there stays there, and where the person wants no other name the photo does too
    shot(top / "화면" / "IMG_106.jpg", BLUE)
    client.patch(f"{API}/{lib['id']}", headers=alice, json={"taken": ""})
    r2 = client.post(f"{API}/{lib['id']}/move", headers=alice, json={"moves": [{"id": ids["IMG_106.jpg"], "to": "화면"}]}).json()
    assert r2["moved"] == 0 and "이미 있는" in r2["left"][0]["why"] and r2["batch"] is None and (top / "20240501_제주" / "IMG_106.jpg").is_file()
    # the folder used last is known to the rule that asks for it
    client.patch(f"{API}/{lib['id']}", headers=alice, json={"policy": {"rules": [{"kind": "used", "lately": 7}]}})
    moves = client.get(f"{API}/{lib['id']}/moves", headers=alice).json()["moves"]
    assert [(m["n"], m["undone"], m["folders"]) for m in moves] == [(2, False, 2)]
    back = client.post(f"{API}/{lib['id']}/undo", headers=alice, json={"batch": r["batch"]}).json()
    assert back["moved"] == 2 and (top / "IMG_106.jpg").is_file() and (top / "IMG_900.jpg").is_file()
    assert client.post(f"{API}/{lib['id']}/undo", headers=alice, json={"batch": r["batch"]}).status_code == 404
    for bad in ([], "x", [{"id": 1}] * 1001):
        assert client.post(f"{API}/{lib['id']}/move", headers=alice, json={"moves": bad}).status_code == 400


def test_a_photo_is_found_by_another_by_a_picture_and_by_conditions(client, key, site):
    alice = as_user(key)
    lib = made(client, alice)
    ids = {p["name"]: p["id"] for p in photos(client, alice, lib["id"])["photos"]}
    near = photos(client, alice, lib["id"], like=ids["IMG_900.jpg"], n=6)
    assert {p["folder"] for p in near["photos"]} == {"20240712_산"} and near["photos"][0]["near"] > 0.95 and ids["IMG_900.jpg"] not in [p["id"] for p in near["photos"]]
    # a picture of their own, small, looked at by the worker's eye; or its vector, when the device looked itself
    small = io.BytesIO()
    Image.open(site / "data" / "alice" / "사진" / "화면" / "Screenshot_2.png").resize((256, 512)).save(small, "JPEG")
    by_picture = photos(client, alice, lib["id"], picture=base64.b64encode(small.getvalue()).decode(), n=6)["photos"]
    look = photowork.Eye(MODEL, 1).look(small.getvalue())
    by_look = photos(client, alice, lib["id"], look=base64.b64encode(look).decode(), n=6)["photos"]
    assert by_picture == by_look and {p["folder"] for p in by_look} == {"화면"}
    where = {"of": [{"field": "folder", "op": "in", "value": "화면"}, {"field": "taken", "op": "own", "value": ""}], "any": True}
    assert {p["folder"] for p in photos(client, alice, lib["id"], where=where)["photos"]} == {"화면", "20240501_제주", "20240712_산", ""}
    for where, n in (([{"field": "shape", "op": "is", "value": "tall"}], 6), ([{"field": "taken", "op": "until", "value": "2024-05-31"}, {"field": "place", "op": "own"}], 6),
                     ([{"field": "look", "op": "0.8", "value": "20240501_제주"}], 7), ([{"field": "name", "op": "like", "value": "IMG_10?"}], 7), ([{"field": "size", "op": "least", "value": 700}], 6)):
        assert photos(client, alice, lib["id"], where={"of": where})["total"] == n, where
    for bad in ({"look": "AAAA"}, {"picture": base64.b64encode(b"no picture").decode()}, {"where": {"of": [{"field": "x", "op": "y"}]}}):
        assert client.post(f"{API}/{lib['id']}/find", headers=alice, json=bad).status_code == 400, bad


def test_a_device_takes_a_part_of_the_looking_and_one_that_sees_otherwise_is_sent_home(tmp_path, key, site):
    alice = as_user(key)
    client = app_for(tmp_path, key, site, threads=0)  # the site looks at none itself
    lib = made(client, alice)
    assert (lib["read"], lib["looked"], lib["looks"]) == (20, 0, {"ready": True, "here": False})
    assert client.post(f"{API}/{lib['id']}/find", headers=alice, json={"like": photos(client, alice, lib["id"])["photos"][0]["id"]}).status_code == 409
    eye = photowork.Eye(MODEL, 1)

    def round_(see=eye.look):
        head, bodies = unpack(client.get(f"{API}/{lib['id']}/work?n=8", headers=alice).content)
        looks = [{"id": x["id"], "look": base64.b64encode(see(b)).decode()} for x, b in zip(head["items"], bodies)]
        return head, client.post(f"{API}/{lib['id']}/work", headers=alice, json={"model": head["model"], "known": head["known"], "looks": looks})
    head, r = round_()
    assert len(head["items"]) == 8 and head["known"] is None and r.json() == {"kept": 8}
    # the next has one that was seen already among them; a device whose numbers are another's is told so, and nothing of it is kept
    head, r = round_(lambda b: bytes(np.roll(np.frombuffer(eye.look(b), np.int8), 100)))
    assert len(head["items"]) == 9 and head["known"] and r.status_code == 409 and r.json()["error"]["code"] == "differs"
    assert client.get(f"{API}/{lib['id']}", headers=alice).json()["looked"] == 8
    head, r = round_()  # what it had is free again at once
    assert r.json() == {"kept": 8}
    round_()
    assert client.get(f"{API}/{lib['id']}", headers=alice).json()["looked"] == 20
    assert unpack(client.get(f"{API}/{lib['id']}/work", headers=alice).content)[0]["items"] == []
    assert client.post(f"{API}/{lib['id']}/work", headers=alice, json={"model": "other", "looks": []}).status_code == 409
    assert client.post(f"{API}/{lib['id']}/work", headers=alice, json={"model": head["model"], "looks": [{"id": 1, "look": "AAAA"}]}).status_code == 400


def test_without_the_model_the_other_rules_go_on(tmp_path, key, site):
    alice = as_user(key)
    client = app_for(tmp_path, key, site, model=str(tmp_path / "none"))
    lib = made(client, alice)
    assert (lib["read"], lib["looked"], lib["looks"]["ready"]) == (20, 0, False)
    by = {p["name"]: g["folder"] for g in client.get(f"{API}/{lib['id']}/suggest", headers=alice).json()["groups"] for p in g["photos"]}
    assert by["IMG_106.jpg"] == "20240501_제주"  # by its time
    assert client.get(f"{API}/{lib['id']}/work", headers=alice).status_code == 409


def test_a_projects_photos_are_its_members_and_nobody_elses(client, key, site):
    alice, bob, carol = as_user(key), as_user(key, "bob"), as_user(key, "carol")
    mine, shared = made(client, alice), made(client, alice, "shots", "lab")
    assert shared["group"] == "lab" and [x["id"] for x in client.get(API, headers=carol).json()["libraries"]] == [shared["id"]]
    assert client.get(f"{API}/{shared['id']}", headers=carol).status_code == 200
    for who in (bob, carol):
        assert client.get(f"{API}/{mine['id']}", headers=who).status_code == 404
        assert client.post(f"{API}/{mine['id']}/find", headers=who, json={}).status_code == 404
        assert client.get(f"{API}/{mine['id']}/thumbs?ids=1", headers=who).status_code == 404
    assert client.get(f"{API}/{shared['id']}", headers=bob).status_code == 404
    places = {p["group"]: p["id"] for p in client.get(API, headers=alice).json()["places"]}
    for body, status in (({"place": places[None], "path": "사진"}, 409), ({"place": places[None], "path": "../bob"}, 400), ({"place": places[None], "path": "사진/notes.txt"}, 400),
                         ({"place": places[None], "path": "없음"}, 404), ({"place": "nothing", "path": ""}, 404)):
        assert client.post(API, headers=alice, json=body).status_code == status, body
    assert client.post(API, headers=bob, json={"place": places[None], "path": "사진"}).status_code == 404


def test_the_folders_new_photos_come_from_and_the_ones_left_alone(client, key, site):
    alice = as_user(key)
    shot(site / "data" / "alice" / "폰" / "Camera" / "IMG_107.jpg", RED, "2024:05:01 10:40:00", seed=50)
    lib = made(client, alice)
    client.patch(f"{API}/{lib['id']}", headers=alice, json={"inbox": ["/폰"], "leave": ["화면"], "name": "우리 사진"})
    lib = settled(client, alice, lib["id"])
    assert lib["name"] == "우리 사진" and {f["path"]: (f["waiting"], f["target"]) for f in lib["folders"]} == {
        "": (False, True), "/폰/Camera": (True, False), "20240501_제주": (False, True), "20240712_산": (False, True), "화면": (False, False)}
    g = client.get(f"{API}/{lib['id']}/suggest", headers=alice).json()["groups"]
    assert [(x["folder"], [p["name"] for p in x["photos"]]) for x in g] == [("20240501_제주", ["IMG_107.jpg"])]
    r = client.post(f"{API}/{lib['id']}/move", headers=alice, json={"moves": [{"id": g[0]["photos"][0]["id"], "to": "20240501_제주"}]}).json()
    assert r["moved"] == 1 and (site / "data" / "alice" / "사진" / "20240501_제주" / "IMG_107.jpg").is_file()
    assert client.delete(f"{API}/{lib['id']}", headers=alice).status_code == 204 and client.get(API, headers=alice).json()["libraries"] == []
    assert (site / "data" / "alice" / "사진" / "20240501_제주" / "IMG_107.jpg").is_file()


def test_a_thing_is_said_of_as_many_folders_as_there_are(client, key, site):
    alice, top = as_user(key), site / "data" / "alice" / "사진"
    names_ = [f"행사_{i:03}" for i in range(120)]
    for i, n in enumerate(names_):
        shot(top / n / "사진" / "1.jpg", GREEN, seed=i, size=(64, 48))
    lib = made(client, alice)
    one = client.patch(f"{API}/{lib['id']}", headers=alice, json={"leave": names_}).json()
    assert one["leave"] == names_
    got = {f["path"]: f["target"] for f in client.get(f"{API}/{lib['id']}", headers=alice).json()["folders"]}
    assert not any(got[f"{n}/사진"] for n in names_) and got["화면"] and got["20240501_제주"]
    assert client.patch(f"{API}/{lib['id']}", headers=alice, json={"leave": ["x"] * (photos_.FOLDERS + 1)}).status_code == 400


def test_an_index_that_broke_is_made_again_from_the_photos(tmp_path):
    index = photoindex.Index(tmp_path / "x", mend=True)
    index.db.executemany("INSERT INTO photos (path, folder, name, size, mtime) VALUES (?, '산', ?, 1, 1)", [(f"산/{i}", str(i)) for i in range(4000)])
    index.close()
    file, kept = tmp_path / "x" / "index.db", tmp_path / "x" / "small" / "01"
    kept.mkdir()
    assert not photoindex.broken(file)
    whole = photoindex.Index(tmp_path / "x", mend=True)
    assert whole.db.execute("SELECT COUNT(*) FROM photos").fetchone() == (4000,)
    whole.close()
    data = bytearray(file.read_bytes())
    data[4096:20 * 4096] = b"\xff" * (19 * 4096)  # the machine went off in the middle of a write
    file.write_bytes(data)
    assert photoindex.broken(file)
    again = photoindex.Index(tmp_path / "x", mend=True)
    assert again.db.execute("SELECT COUNT(*) FROM photos").fetchone() == (0,) and not kept.exists()
    again.close()


def test_a_link_is_not_followed_out_of_the_place(client, key, site):
    secret = shot(site / "secret" / "s.jpg", RED)
    top = site / "data" / "alice" / "사진"
    (top / "s.jpg").symlink_to(secret)
    (top / "all").symlink_to(site / "secret")
    lib = made(client, as_user(key))
    assert lib["photos"] == 21 and all(f["path"] != "all" for f in lib["folders"])


# ── the rules by themselves ───────────────────────────────────────────────


def shelf(folders, rows, dims=8, **kw):
    """rows: (folder, taken day, vector's direction, name)."""
    n = len(rows)
    look = np.zeros((n, dims), np.int8)
    for i, r in enumerate(rows):
        look[i, r[2]] = 127
        look[i, (r[2] + 1) % dims] = i % 5
    return photorules.Shelf(ids=np.arange(1, n + 1), names=[r[3] for r in rows], folder=np.array([folders.index(r[0]) for r in rows]), folders=folders,
                            waiting=np.array([r[0] == "" for r in rows]), target=np.array([f != "" for f in folders]), taken=np.array([r[1] * photorules.DAY + 100.0 * i for i, r in enumerate(rows)]),
                            own=np.ones(n, bool), lat=np.full(n, np.nan), lon=np.full(n, np.nan), camera=[""] * n, width=np.full(n, 4), height=np.full(n, 3), look=look, now=0.0, **kw)


@pytest.mark.parametrize("name, days", [
    ("20240501_제주", ("2024-05-01", "2024-05-01")), ("2024-05-01 제주", ("2024-05-01", "2024-05-01")), ("여행/2024.5.1", ("2024-05-01", "2024-05-01")), ("2024년 5월", ("2024-05-01", "2024-05-31")),
    ("2024/05", ("2024-05-01", "2024-05-31")), ("2024/05-12 산", ("2024-05-12", "2024-05-12")), ("2024", ("2024-01-01", "2024-12-31")), ("20240500_기타", ("2024-05-01", "2024-05-31")),
    ("2024/가족", ("2024-01-01", "2024-12-31")), ("가족", None), ("12345678", None), ("99991331", None)])
def test_the_date_a_folder_is_named_by(name, days):
    got = photorules.dated(name)
    assert (got and tuple(d.isoformat() for d in got)) == days


@pytest.mark.parametrize("name, said", [("20240501_123000.jpg", "2024-05-01T12:30:00"), ("IMG-20240501-WA0001.jpg", "2024-05-01T00:00:00"), ("Screenshot 2024-05-01 at 12.30.05.png", "2024-05-01T12:30:05"),
                                        ("KakaoTalk_20240501_123000123.jpg", "2024-05-01T12:30:00"), ("IMG_1234.jpg", None), ("20241301.jpg", None)])
def test_the_time_a_file_is_named_by(name, said):
    got = photowork.when_named(name)
    assert (got and datetime.fromtimestamp(got, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")) == said


def test_a_rule_that_must_hold_puts_the_others_out_and_one_with_nothing_to_say_does_not():
    s = shelf(["", "20240101_a", "20240201_b", "가족"], [("20240101_a", 19723, 0, "a1.jpg"), ("20240101_a", 19723, 0, "a2.jpg"), ("20240201_b", 19754, 1, "b1.jpg"), ("20240201_b", 19754, 1, "b2.jpg"),
                                                       ("가족", 19000, 1, "c1.jpg"), ("", 19754, 0, "new.jpg")])
    row = np.array([5])  # looks like a, taken on b's day
    by_look = photorules.policy({"rules": [{"kind": "near", "by": "look"}]})
    assert photorules.suggest(by_look, s, row)[0][0]["folder"] == "20240101_a"
    look, day = {"kind": "near", "by": "look"}, {"kind": "dated", "same": "day", "how": "must"}
    both = photorules.policy({"rules": [look, day]})
    got = photorules.suggest(both, s, row)[0]
    assert got[0]["folder"] == "20240201_b" and "20240101_a" not in [x["folder"] for x in got]
    off = photorules.policy({"rules": [look, {**day, "on": False}]})
    assert photorules.suggest(off, s, row)[0][0]["folder"] == "20240101_a"
    # asked only of some photos: this one is not one of them
    some = photorules.policy({"rules": [look, {**day, "if": {"of": [{"field": "name", "op": "starts", "value": "scan"}]}}]})
    assert photorules.suggest(some, s, row)[0][0]["folder"] == "20240101_a"


def test_the_policy_made_from_the_folders_is_the_one_they_are_kept_by():
    """Folders by month, whatever is in the pictures: the date is found out, and the look is not kept for its own sake."""
    rng = np.random.default_rng(4)
    months = [f"2024-{m:02d}" for m in range(1, 13)]
    rows = [(months[m], 19723 + 31 * m + int(rng.integers(0, 28)), int(rng.integers(0, 8)), f"x{i}.jpg") for i, m in enumerate(rng.integers(0, 11, 400))]
    rows = [r for r in rows if r[0] == str(photorules.EPOCH + photorules.timedelta(days=int(r[1])))[:7]]
    s = shelf(["", *months], rows)
    p = photorules.policy(photorules.fit(s))
    assert [r["kind"] for r in p["blocks"][0]["rules"]] == ["dated"]
    t = photorules.trial(p, s)
    assert t["first"] == 1.0 and t["fresh"]["first"] == 1.0 and t["sure"]["share"] == 1.0
    # and by what is in them, whenever they were taken: the look is
    looks = [(f"무리 {k}", 19000 + int(rng.integers(0, 900)), int(k), f"y{i}.jpg") for i, k in enumerate(rng.integers(0, 8, 400))]
    p = photorules.policy(photorules.fit(shelf(["", *sorted({r[0] for r in looks})], looks)))
    assert [(r["kind"], r.get("by")) for r in p["blocks"][-1]["rules"]][0] == ("near", "look")


def test_a_condition_that_already_says_the_folder_becomes_a_rule():
    rng = np.random.default_rng(5)
    rows = [("화면", 19000 + int(rng.integers(0, 900)), int(rng.integers(0, 8)), f"Screenshot {chr(97 + i % 26)}{chr(97 + i // 26)}.jpg") for i in range(60)]  # no number to go by
    rows += [(f"무리 {k}", 19000 + int(rng.integers(0, 900)), int(k), f"IMG_{i}.jpg") for i, k in enumerate(rng.integers(0, 8, 200))]
    p = photorules.fit(shelf(["", "화면", *(f"무리 {k}" for k in range(8))], rows))
    ask, to, rest = p["blocks"]
    assert (ask["if"]["of"], ask["yes"], to["to"], to["then"]) == ([{"field": "name", "op": "starts", "value": "screenshot "}], to["id"], "화면", rest["id"])


# ── the policy as a flow ──


def ask(id_, of, yes="", no=""):
    return {"id": id_, "kind": "ask", "if": {"any": False, "of": [dict(zip(("field", "op", "value"), c)) for c in of]}, "yes": yes, "no": no}


def to(id_, folder, then=""):
    return {"id": id_, "kind": "folder", "to": folder, "then": then}


def weigh(id_, *rules, level="0", unsure="", **more):
    return {"id": id_, "kind": "weigh", "rules": list(rules), "level": level, "unsure": unsure, **more}


ROWS = [("20240101_a", 19723, 0, "a1.jpg"), ("20240101_a", 19723, 0, "a2.jpg"), ("20240201_b", 19754, 1, "b1.jpg"), ("20240201_b", 19754, 1, "b2.jpg"),
        ("", 19754, 0, "new.jpg"), ("", 19754, 0, "Screenshot 1.jpg"), ("", 19000, 0, "[글쓴이] 긴 항해 v02 p013.jpg")]


def test_a_photo_goes_down_one_way_of_the_flow_and_is_told_what_stands_on_it():
    s = shelf(["", "20240101_a", "20240201_b"], ROWS)
    p = photorules.policy({"start": "q", "blocks": [ask("q", [("name", "starts", "screenshot")], "s", "w"), to("s", "화면/{yyyy}", "w"), weigh("w", {"kind": "near", "by": "look"})]})
    went = photorules.walk(p, s, np.array([4, 5]))
    assert went.ways == [[["q", "no"], ["w", ""]], [["q", "yes"], ["s", "then"], ["w", ""]]]
    assert [[x["folder"] for x in f][:2] for f in went.folders] == [["20240101_a"], ["화면/2024", "20240101_a"]]
    assert went.folders[1][0]["why"] == [["s", 0, 1.0]] and went.folders[0][0]["why"][0][:2] == ["w", 0]
    # nothing leads to a block: no photo comes to it, and it stands where it was put
    alone = photorules.policy({"start": "s", "blocks": [to("s", "화면"), to("x", "다른 곳")]})
    assert [f[0]["folder"] for f in photorules.walk(alone, s, np.array([4])).folders] == ["화면"] and len(alone["blocks"]) == 2
    assert photorules.walk(photorules.policy({"start": "", "blocks": []}), s, np.array([4])).folders == [[]]


def test_what_is_weighed_too_lightly_goes_on_and_the_next_word_comes_first():
    s = shelf(["", "20240101_a", "20240201_b"], ROWS)
    old = {"kind": "dated", "same": "day"}  # says nothing of a photo of another day
    p = lambda level, *rules: photorules.policy({"start": "w", "blocks": [weigh("w", *rules, level=level, unsure="m"), to("m", "모음/{yyyy}")]})  # noqa: E731
    got = photorules.walk(p("0", old), s, np.array([4, 6]))
    assert [[x["folder"] for x in f] for f in got.folders] == [["20240201_b"], ["모음/2022"]] and got.ways[1] == [["w", "unsure"], ["m", "then"]]
    assert got.folders[1][0]["score"] == photorules.FALLEN  # no more sure than what sent it there
    both = photorules.walk(p("0.7", {"kind": "near", "by": "look", "how": "some"}, {**old, "how": "some"}), s, np.array([4])).folders[0]
    assert [x["folder"] for x in both][0] == "모음/2024" and {"20240101_a", "20240201_b"} <= {x["folder"] for x in both} and both[0]["score"] == 0.7


def test_a_flow_that_cannot_be_is_refused_with_the_block_it_is_about():
    for d, block in (({"start": "a", "blocks": [ask("a", [("name", "has", "x")], "b"), to("b", "c", "a")]}, "a"), ({"start": "", "blocks": [to("a", "x", "b"), to("b", "y", "a")]}, "a"),
                     ({"start": "a", "blocks": [ask("a", [])]}, "a"), ({"start": "a", "blocks": [to("a", "")]}, "a"), ({"start": "a", "blocks": [to("a", "x/{1}")]}, "a"),
                     ({"start": "z", "blocks": [to("a", "x")]}, ""), ({"start": "a", "blocks": [to("a", "x", "z")]}, ""), ({"start": "a", "blocks": [to("a", "x"), to("a", "y")]}, ""),
                     ({"start": "a", "blocks": [{"id": "a", "kind": "loop"}]}, ""), ({"start": "a", "blocks": [{"id": "A!", "kind": "folder", "to": "x"}]}, ""),
                     ({"start": "b0", "blocks": [to(f"b{i}", "x") for i in range(photorules.KIT.most_blocks + 1)]}, "")):
        with pytest.raises(photorules.PolicyError) as e:
            photorules.policy(d)
        assert e.value.block == block, d


def test_a_list_of_rules_is_the_flow_that_says_the_same():
    """What was kept before policies were flows: the folders named outright one after another, then what is weighed."""
    s = shelf(["", "20240101_a", "20240201_b"], ROWS)
    old = [{"kind": "put", "to": "화면", "if": {"of": [{"field": "name", "op": "starts", "value": "screenshot"}]}}, {"kind": "near", "by": "look"},
           {"kind": "put", "to": "늘", "on": False, "if": {"of": [{"field": "name", "op": "has", "value": "new"}]}}, {"kind": "put", "to": "{yyyy}", "if": {"of": [{"field": "name", "op": "has", "value": "1"}]}},
           {"kind": "used", "lately": 7, "on": False}]
    p = photorules.policy({"rules": old})
    assert photorules.policy(p) == p and [b["kind"] for b in p["blocks"]] == ["ask", "folder", "ask", "folder", "weigh", "ask", "folder"]
    assert [[x["folder"] for x in f] for f in photorules.walk(p, s, np.array([4, 5, 6])).folders] == [["20240101_a"], ["화면", "2024", "20240101_a"], ["2022", "20240101_a"]]
    assert [b["id"] for b in blockflow.ordered(photorules.KIT, p)] == ["b1", "b2", "b3", "b4", "b5"]  # what was off stands by itself
    assert photorules.policy({"rules": []}) == {"start": "", "blocks": []}


def test_a_regular_expression_asks_and_what_it_catches_names_the_folder(monkeypatch):
    s = shelf(["", "20240101_a", "20240201_b"], ROWS)
    p = photorules.policy({"start": "q", "blocks": [ask("q", [("name", "re", r"^\[(?P<by>[^]]+)\] (?P<title>.+) v(\d+) p\d+")], "f"), to("f", "만화/{by}/{title}/{3}권")]})
    went = photorules.walk(p, s, np.array([4, 6]))
    assert went.folders[0] == [] and went.folders[1][0]["folder"] == "만화/글쓴이/긴 항해/02권" and went.folders[1][0]["new"]
    assert blockflow.groups(r"(a)(?P<b>c)(?:d)") == ["1", "2", "b"]
    whole = lambda op, v, field="name": photorules.holds(s, {"of": [{"field": field, "op": op, "value": v}]}).tolist()  # noqa: E731
    assert whole("re", r"^SCREENSHOT") == [False] * 5 + [True, False]  # large and small letters are the same
    assert whole("re", r"^\d{8}_[a]$", "folder") == [True, True] + [False] * 5
    s.names[4] = "\u1112\u1161\u11ab\u1100\u1173\u11af.jpg"  # 한글, as another system writes it down: in its parts
    s._kept.clear()
    assert whole("re", "^한글") == [False] * 4 + [True, False, False]
    assert whole("re", r"^(?!img|screen)a(?=\d)") == [True] * 2 + [False] * 5
    for wrong in ("ab[", "(a", "(?P<1>a)", "*"):
        with pytest.raises(photorules.PolicyError):
            photorules.conditions({"of": [{"field": "name", "op": "re", "value": wrong}]})
    # one that would go on for ever is over when its time is, and nothing else waited for it
    s.names[4] = "a" * 250 + "!"
    s._kept.clear()
    monkeypatch.setattr(names, "SECONDS", 0.5)
    ticks, t = [], time.perf_counter()
    clock = threading.Thread(target=lambda: [ticks.append(time.sleep(0.01)) for _ in range(40)])
    clock.start()
    with pytest.raises(photorules.PolicyError, match="오래"):
        whole("re", r"(a+)+$")
    assert time.perf_counter() - t < 3 and len(ticks) > 20
    clock.join()


def value(name, op, v=""):
    return {"field": "value", "what": name, "op": op, "value": v}


def test_what_a_photo_says_and_what_was_caught_go_into_every_field_and_find_the_folder_there_is():
    """What portal/test_blockflow.py holds for anything, with what is a photo's own: its variables, a folder that is there, a rule by a folder's name."""
    s = shelf(["", "만화/긴 항해/01권", "만화/긴 항해/02권", "만화/\u1112\u1161\u11ab \u1100\u1161\u11bc", "2022"], [("만화/긴 항해/01권", 19000, 0, "x1.jpg"), ("2022", 19000, 0, "x2.jpg"),
              ("", 19000, 0, "[글쓴이] 긴 항해 v02 p013.jpg"), ("", 19000, 0, "[누구] 새 책 v10 p001.jpg"), ("", 19754, 0, "IMG_2024 (2024).jpg"), ("", 19754, 0, "한 강 3.jpg")])
    new = np.array([2, 3, 4, 5])
    first = lambda *blocks, start="q": [x and x[0]["folder"] for x in photorules.walk(photorules.policy({"start": start, "blocks": list(blocks)}), s, new).folders]  # noqa: E731
    book = ("name", "re", r"^\[(?P<by>[^]]+)\] (?P<title>.+) v(\d+) p\d+")
    there = {"id": "t", "kind": "ask", "if": {"of": [{"field": "there", "op": "is", "value": "만화/{title}/{3:2}권"}]}, "yes": "f", "no": "g"}
    assert first(ask("q", [book], "t"), there, to("f", "만화/{title}/{3:2}권"), to("g", "새로/{by}/{title}/{3:n}")) == ["만화/긴 항해/02권", "새로/누구/새 책/10", [], []]
    # what two of them say, held to each other
    year = {"id": "q", "kind": "ask", "if": {"of": [{"field": "name", "op": "re", "value": r"(\d{4})"}, value("1", "same", "{yyyy}")]}, "yes": "f", "no": ""}
    assert first(year, to("f", "맞음/{yyyy}")) == [[], [], "맞음/2024", []]
    assert first(ask("q", [("name", "re", r"\({yyyy}\)")], "f"), to("f", "{name}/{number}/{width}x{height}/{hh}")) == [[], [], f"IMG_2024 (2024)/2024/{int(s.width[4])}x{int(s.height[4])}/00", []]
    # a folder named by its letters is the one there is, however these were written down there; one by its own path keeps it
    known = photorules.walk(photorules.policy({"start": "f", "blocks": [to("f", "만화/{name}")]}), shelf(s.folders, [("2022", 1, 0, "x.jpg"), ("", 1, 0, "한 강.jpg")]), np.array([1])).folders[0][0]
    assert known["folder"] == s.folders[3] and not known["new"]
    here = shelf(["", "가/나"], [("가/나", 1, 0, "a.jpg"), ("", 1, 0, "b.jpg")])
    assert [x and x[0]["folder"] for x in photorules.walk(photorules.policy({"start": "f", "blocks": [to("f", "{folder}/옛것")]}), here, np.array([0, 1])).folders] == ["가/나/옛것", []]
    # nothing that was caught makes a folder more, or one that is hidden
    bad = shelf(["", "x"], [("x", 1, 0, "a.jpg"), ("", 1, 0, "a..b.jpg")])
    made = lambda name, text: photorules.policy({"start": "m", "blocks": [{"id": "m", "kind": "make", "name": name, "how": "text", "text": text, "then": "f"}, to("f", f"가/{{{name}}}")]})  # noqa: E731
    assert [photorules.walk(made(k, "../../{name}/.b"), bad, np.array([1])).folders[0][0]["folder"] for k in ("v", "folder")] == ["가/a..b .b", "가/a..b/b"]


def test_a_rule_goes_by_what_a_folder_is_called():
    s = shelf(["", "만화/긴_항해", "만화/긴_항해/01권", "만화/짧은 항해", "항해", "가"], [("만화/긴_항해/01권", 1, 0, "a.jpg"), ("항해", 1, 0, "b.jpg"), ("", 1, 0, "[글쓴이] 긴 항해 v02.jpg"), ("", 1, 0, "가나.jpg")])
    s.target[:] = True
    of = lambda i, **k: {x["folder"]: x["score"] for x in photorules.walk(photorules.policy({"start": "w", "blocks": [weigh("w", {"kind": "named", **k})]}), s, np.array([i])).folders[0]}  # noqa: E731
    assert of(2) == {"만화/긴_항해": 1.0, "항해": 1.0, "만화/긴_항해/01권": 0.5}  # the name of the file has theirs in it; one letter is no name
    assert of(2, way="is", text="긴 항해") == {"만화/긴_항해": 1.0, "만화/긴_항해/01권": 0.5} and of(2, way="has", text="항해") == {"만화/긴_항해": 1.0, "만화/짧은 항해": 1.0, "항해": 1.0, "만화/긴_항해/01권": 0.5}
    assert of(3) == {} and of(3, way="is", text="{name}") == {}
    # a rule may go by what was caught above it, and may be for some photos only by that
    p = photorules.policy({"start": "q", "blocks": [ask("q", [("name", "re", r"\] (?P<title>.+) v(\d+)")], "w"),
                                                    weigh("w", {"kind": "named", "way": "is", "text": "{title}", "if": {"of": [value("2", "least", "2")]}}, {"kind": "named", "way": "is", "text": "항해", "if": {"of": [value("2", "more", "2")]}})]})
    assert [x["folder"] for x in photorules.walk(p, s, np.array([2])).folders[0]] == ["만화/긴_항해", "만화/긴_항해/01권"]
    with pytest.raises(photorules.PolicyError):
        photorules.policy({"rules": [{"kind": "named", "text": " "}]})


def test_the_pages_are_told_how_a_flow_does_where_it_went_and_what_a_condition_catches(client, key):
    alice = as_user(key)
    at = f"{API}/{made(client, alice)['id']}"
    flow = {"start": "q", "blocks": [ask("q", [("name", "re", r"^IMG_(\d)")], "f", "w"), to("f", "첫 숫자 {1}", "w"), weigh("w", {"kind": "near", "by": "look"})]}
    new = next(p["id"] for p in photos(client, alice, at.rpartition("/")[2], where={"of": [{"field": "name", "op": "has", "value": "106"}]})["photos"])
    tried = client.post(f"{at}/try", headers=alice, json={"policy": flow, "photos": [new, 10 ** 9]}).json()
    t = tried["trial"]
    assert [(w["id"], w["way"], w["to"][0]["folder"]) for w in tried["went"]] == [(new, [["q", "yes"], ["f", "then"], ["w", ""]], "첫 숫자 1")]
    assert t["arrows"] == {"q.yes": 12, "q.no": 6, "f.then": 12, "w.": 18} and t["blocks"] == {"f": [12, 0], "w": [6, 6]} and t["first"] == round(6 / 18, 4)
    r = client.patch(at, headers=alice, json={"policy": flow | {"blocks": [*flow["blocks"][:1], to("f", "{who}"), flow["blocks"][2]]}})
    assert r.status_code == 400 and r.json()["error"]["code"] == "block:f"
    assert client.patch(at, headers=alice, json={"policy": flow}).status_code == 200
    waiting = {p["name"]: p for g in client.get(f"{at}/suggest", headers=alice).json()["groups"] for p in g["photos"]}
    assert waiting["IMG_900.jpg"]["way"] == [["q", "yes"], ["f", "then"], ["w", ""]] and waiting["IMG_900.jpg"]["to"][0]["folder"] == "첫 숫자 9"
    h = client.post(f"{at}/holds", headers=alice, json={"if": flow["blocks"][0]["if"]}).json()
    assert (h["total"], h["of"], len(h["photos"])) == (14, 21, 6) and h["photos"][0]["caught"] == {"1": h["photos"][0]["name"][4]}
    assert client.post(f"{at}/holds", headers=alice, json={"if": {"of": [{"field": "name", "op": "re", "value": "("}]}}).json()["wrong"].startswith("정규식을 읽을 수 없습니다: missing )")
    # a block below is tried on what comes to it, with what is known there, whatever else is not written yet
    wip = {"start": "q", "blocks": [flow["blocks"][0], {"id": "f", "kind": "ask", "if": {"of": [value("1", "least", "5")]}, "yes": "g", "no": ""}, to("g", "{1:2}/{kind}"), to("w", "")]}
    h = client.post(f"{at}/holds", headers=alice, json={"policy": wip, "block": "f"}).json()
    assert h["of"] == 14 and h["total"] == sum(int(p["name"][4]) >= 5 for p in photos(client, alice, at.rpartition("/")[2], where=flow["blocks"][0]["if"])["photos"])
    assert client.post(f"{at}/holds", headers=alice, json={"policy": wip, "block": "g"}).json()["photos"][0]["caught"] == {"": "09/jpg"}
    h = client.post(f"{at}/holds", headers=alice, json={"policy": wip | {"blocks": [ask("q", [("name", "re", "(")], "f"), *wip["blocks"][1:]]}, "block": "g"}).json()
    assert h["block"] == "q" and h["wrong"]
    assert client.post(f"{at}/try", headers=alice, json={"policy": flow, "photos": [new]}).json()["went"][0]["got"] == {"1": "1"} and waiting["IMG_900.jpg"]["got"] == {"1": "9"}


def test_the_policies_kept_as_rules_go_over_to_flows_with_their_store(tmp_path):
    db = sqlite3.connect(":memory:")
    db.executescript(photos_.SCHEMA + photos_.READING)
    rules = {"rules": [{"kind": "near", "by": "look", "within": "0.0", "on": True, "how": "much", "if": {"any": False, "of": []}}]}
    row = lambda i, p: (i, "alice", i, "x", i, "[]", "[]", p, '{"n": 3}', "alice", 1.0)  # noqa: E731
    db.executemany("INSERT INTO libraries VALUES (?,?,?,?,?,?,?,?,?,?,?)", [row("a", json.dumps(rules)), row("b", "not json")])
    assert photos_.to_flow(db)
    photos_.flowed(db)
    kept = dict(db.execute("SELECT id, policy FROM libraries"))
    assert {k: v for k, v in json.loads(kept["a"]).items() if k != "was"} == photorules.unled(photorules.policy(rules))[0] and kept["b"] == "not json" and not photos_.to_flow(db)
    assert db.execute("SELECT trial FROM libraries ORDER BY id").fetchall() == [("{}",), ('{"n": 3}',)]
    # and back, for the release before
    photos_.ruled(db)
    assert json.loads(db.execute("SELECT policy FROM libraries WHERE id = 'a'").fetchone()[0]) == rules and photos_.to_flow(db)


def test_what_0_22_0_kept_of_photo_folders_comes_back_to_the_letter(tmp_path):
    """A library as that release writes it: its rules in any order, and how they did on what is put away. The installer asks
    for the way back on a copy (stores.check) and goes no further where it is not the same."""
    path, before = tmp_path / "vault.db", stores.Form("vault", vault.FORM.steps[:2])
    if_ = {"any": False, "of": [{"field": "name", "op": "has", "value": "Screenshot"}]}
    near, put = {"kind": "near", "on": True, "how": "some", "if": {"any": False, "of": []}, "by": "look", "within": "0.0"}, {"kind": "put", "on": True, "how": "some", "if": if_, "to": "화면"}
    lists = {"new": [near], "rules last": [near, put], "off": [{**put, "on": False}, near, {**put, "to": "나중", "how": "much"}], "none": []}
    with closing(stores.connect(path, before)) as db, db:
        db.executemany("INSERT INTO libraries VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       [(k, "alice", k, "x", k, '[""]', "[]", json.dumps({"rules": r}, ensure_ascii=False), '{"asked": 70, "sure": {"score": 0.4}}', "alice", 1.5) for k, r in lists.items()])
        was = stores.content(db)
    assert "the same as before" in stores.check(path, vault.FORM)[1]

    kept = photos_.Kept(stores.connect(path, vault.FORM, isolation_level=None), threading.RLock())
    of = {x.id: x for x in kept.all()}
    assert all(set(x.policy) == {"start", "blocks"} and x.trial == {} for x in of.values())  # what is for the way back is no part of it
    kept.change(of["new"], name="새 이름", trial={"asked": 80})
    kept.change(of["off"], inbox=["들어온 것"])
    kept.change(of["none"], policy=photorules.policy({"rules": [{"kind": "used"}]}))
    assert photos_.unsaid(kept.db) == []
    kept.change(of["none"], policy=photorules.policy({"start": "a", "blocks": [ask("a", [("name", "re", "(x)")], "b"), to("b", "{1}")]}))
    assert photos_.unspoken(kept.db) == [] and vault.FORM.steps[3].changes[0].loses(kept.db) == [("libraries.policy", 1)]  # what `refhandbook stores back` says before it does it
    kept.change(of["none"], policy=photorules.policy({"rules": [{"kind": "used"}]}))
    kept.db.close()
    stores.back(path, vault.FORM, 2)
    with closing(sqlite3.connect(path)) as db:
        now = {r[0]: (json.loads(r[1])["rules"], json.loads(r[2])) for r in db.execute("SELECT id, policy, trial FROM libraries")}
        assert {k: v[0] for k, v in now.items() if k != "none"} == {k: v for k, v in lists.items() if k != "none"} and [r["kind"] for r in now["none"][0]] == ["used"]
        assert {k: bool(v[1]) for k, v in now.items()} == {"new": True, "rules last": True, "off": False, "none": False}  # counted on other folders, or for other rules
        assert was.keys() == stores.content(db).keys()


def test_what_0_29_0_kept_comes_back_to_the_letter_and_the_rest_as_far_as_it_could_say(tmp_path):
    """Braces were letters like any other in a condition; now they hold variables. What is in them is set apart on the way up, and
    is back on the way down: the installer asks for that on a copy (stores.check)."""
    path, before = tmp_path / "vault.db", stores.Form("vault", vault.FORM.steps[:4])
    asks = [("name", "has", "{해}"), ("name", "like", "{*}.jpg"), ("name", "re", r"^(?P<해>\d{4})_{해}_\d{2}")]
    old = {"plain": {"start": "q", "blocks": [ask("q", [("name", "re", r"^(\d{4})")], "f", "w"), to("f", "{1}/{mm}"), weigh("w", {"kind": "near", "by": "look", "on": True, "how": "some", "if": {"any": False, "of": []}, "within": "0.0"})]},
           "braces": {"start": "a", "blocks": [ask("a", asks[:1], "f", "b"), ask("b", asks[1:2], "f", "c"), ask("c", asks[2:], "f"), to("f", "{{해}}/}{")]}}
    with closing(stores.connect(path, before)) as db, db:
        db.executemany("INSERT INTO libraries VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [(k, "alice", k, "x", k, '[""]', "[]", json.dumps(p, ensure_ascii=False, separators=(",", ": ")), '{"n": 70}', "alice", 1.5, "[]") for k, p in old.items()])
        was = stores.content(db)
    assert "the same as before" in stores.check(path, vault.FORM)[1]
    kept = photos_.Kept(stores.connect(path, vault.FORM, isolation_level=None), threading.RLock())
    of = {x.id: x for x in kept.all()}
    assert photorules.unled(of["plain"].policy) == (old["plain"], True) and all(set(x.policy) == {"start", "blocks"} and x.trial == {"n": 70} for x in of.values())
    now = of["braces"].policy
    assert [b["if"]["of"][0]["value"] for b in now["blocks"][:3]] == ["{{해}}", "{*}.jpg", r"^(?P<해>\d{4})_\{해\}_\d{2}"] and now["blocks"][3]["to"] == "{{{해}}}/}}{{" and photorules.policy(now) == now
    s = shelf(["", "x"], [("x", 1, 0, "a.jpg"), ("", 1, 0, "2024_{해}_05.jpg"), ("", 1, 0, "{abc}.jpg"), ("", 1, 0, "2024_{4}_05.jpg")])
    asked = lambda b: [photorules.holds(s, b["if"]).tolist()[1:]]  # noqa: E731
    assert [asked(b) for b in now["blocks"][:3]] == [[[True, False, False]], [[False, True, False]], [[True, False, False]]]
    # a flow that was changed to what that release cannot say
    new = photorules.policy({"start": "q", "blocks": [
        ask("q", [("name", "re", r"^(\d{4}) (?P<title>.+)")], "m", "e"), {"id": "m", "kind": "make", "name": "v", "how": "text", "text": "{title}", "then": "k"}, {"id": "k", "kind": "ask", "if": {"of": [value("v", "some")]}, "yes": "f", "no": "g"},
        to("f", "{v}", "g"), to("g", "{title}", "h"), to("h", "{1:n}", "w"), ask("e", [("name", "ends", "x")], "h", "l"), ask("l", [("name", "has", "{{x}}")], "", "w"),
        weigh("w", {"kind": "named"}, {"kind": "near", "by": "time"}, {"kind": "used", "if": {"of": [value("name", "has", "x")]}})]})
    kept.change(of["plain"], policy=new)
    assert vault.FORM.steps[4].changes[0].loses(kept.db) == [("libraries.policy", 1)]
    kept.db.close()
    stores.back(path, vault.FORM, 4)
    with closing(sqlite3.connect(path)) as db:
        back = {k: json.loads(p) for k, p in db.execute("SELECT id, policy FROM libraries")}
        assert back["braces"] == old["braces"] and was.keys() == stores.content(db).keys()
        b = {x["id"]: x for x in back["plain"]["blocks"]}
        assert list(b) == ["q", "g", "l", "w"] and (b["q"]["yes"], b["q"]["no"], b["g"]["then"], b["l"]["if"]["of"][0]["value"]) == ("g", "l", "w", "{x}") and [r["kind"] for r in b["w"]["rules"]] == ["near"]


def test_a_flow_is_told_to_an_earlier_release_as_far_as_a_list_of_rules_goes():
    put = lambda to_, on=True, **c: {"kind": "put", "on": on, "how": "some", "if": {"any": False, "of": [{"field": "name", "op": "has", "value": "x"} | c]}, "to": to_}  # noqa: E731
    rules = [put("가"), put("나/{yyyy}", value="y"), *photorules.listed([{"kind": "near", "by": "time"}, {"kind": "used", "on": False}]), put("다", on=False)]
    assert photorules.rules_of(photorules.policy({"rules": rules})) == {"rules": rules} and photorules.as_rules(photorules.policy({"rules": rules}))
    p = photorules.policy({"start": "q", "blocks": [ask("q", [("name", "re", "(a)")], "f", "r"), to("f", "{1}"), ask("r", [("name", "has", "z")], "w", "v"), weigh("w", {"kind": "used"}), weigh("v", {"kind": "near", "by": "look"}, unsure="g"), to("g", "{yyyy}")]})
    assert [r["kind"] for r in photorules.rules_of(p)["rules"]] == ["near"] and not photorules.as_rules(p)


# ── folders that are walked, and books ──


@pytest.fixture
def books(client, key, site):
    """alice's books: a series of volumes in a folder of its own, a scanned book of chapters, beside each other."""
    me = site / "data" / "alice" / "만화"
    for v, n in (("1권", 11), ("2권", 3), ("10권", 2)):
        for i in range(n):
            shot(me / "모험" / v / f"{i + 1}.jpg", RED, size=(300, 420), seed=i)
    shot(me / "모험" / "표지.png", BLUE, size=(300, 420), seed=90)
    for c in ("01 머리말", "02 본문"):
        shot(me / "스캔" / c / "p2.jpg", GREEN, size=(300, 420), seed=1)
        shot(me / "스캔" / c / "p10.jpg", GREEN, size=(840, 420), seed=2)
    h = as_user(key, "alice")
    return client, h, made(client, h, "만화", books=True)["id"]


def test_the_pages_of_a_folder_come_by_their_names_as_a_person_counts(books):
    client, h, lid = books
    one = client.get(f"{API}/{lid}", headers=h).json()
    assert [f["path"] for f in one["folders"]] == ["모험", "모험/1권", "모험/2권", "모험/10권", "스캔/01 머리말", "스캔/02 본문"]
    read = photos(client, h, lid, folder="모험/1권", order="name")["photos"]
    assert [p["name"] for p in read] == [f"{i}.jpg" for i in range(1, 12)]  # 10 after 9
    assert next(f for f in one["folders"] if f["path"] == "모험/1권")["cover"] == read[0]["id"]
    assert [p["name"] for p in photos(client, h, lid, folder="모험", order="name")["photos"]] == ["표지.png"]  # its own, not what its folders hold
    assert photos(client, h, lid, folder="스캔", order="name")["total"] == 0
    deep = photos(client, h, lid, where={"of": [{"field": "folder", "op": "in", "value": "스캔"}]}, order="name")["photos"]
    assert [(p["folder"], p["name"]) for p in deep] == [(f"스캔/{c}", n) for c in ("01 머리말", "02 본문") for n in ("p2.jpg", "p10.jpg")]


def test_the_pages_of_books_are_not_looked_at_nor_put_away(books, site):
    client, h, lid = books
    one = client.get(f"{API}/{lid}", headers=h).json()
    assert (one["books"], one["inbox"], one["waiting"], one["look"], one["looked"], one["read"]) == ([""], [], 0, 0, 0, one["photos"])
    assert not one["looks"]["ready"] and all(f["book"] and not f["target"] for f in one["folders"])
    assert not unpack(client.get(f"{API}/{lid}/work", headers=h).content)[0]["items"]
    faces = next(x for x in client.get(API, headers=h).json()["libraries"] if x["id"] == lid)["faces"]
    assert faces == [f["cover"] for f in one["folders"][:4]]
    # one folder of them alone is a book: the others are looked at again
    assert client.patch(f"{API}/{lid}", json={"books": ["모험"]}, headers=h).json()["books"] == ["모험"]
    settled(client, h, lid)
    one = client.get(f"{API}/{lid}", headers=h).json()
    assert (one["look"], one["looked"], one["looks"]["ready"]) == (4, 4, True)
    assert {f["path"]: f["target"] for f in one["folders"]} == {"모험": False, "모험/1권": False, "모험/2권": False, "모험/10권": False, "스캔/01 머리말": True, "스캔/02 본문": True}


def test_the_open_folder_and_the_covers_are_read_before_the_rest(tmp_path):
    at = photoindex.Index(tmp_path / "x")
    at.meet({f"{b}/{i}.jpg": (1, float(i + 100 * k)) for k, b in enumerate(("1권", "2권", "10권")) for i in range(1, 12)})
    names = lambda rows: [p for _, p, _ in rows]  # noqa: E731
    ahead = at.covers()
    at.opened("2권")
    assert names(at.unread(12, ahead=ahead)) == [*(f"2권/{i}.jpg" for i in (1, 10, 11, 2, 3, 4, 5, 6, 7, 8, 9)), "1권/1.jpg"]
    for i, p, _ in at.unread(12):
        at.learned(i, {"width": 1, "height": 1})
    assert names(at.unread(3, ahead=ahead))[0] == "10권/1.jpg"
    at.opened("1권")
    assert at.said("open") == "1권"
    at.opened("없는 폴더")
    assert at.said("open") == "1권"


def test_what_a_page_shows_without_a_picture_is_read_next_and_the_line_is_put_in_order_once(tmp_path, monkeypatch):
    at = photoindex.Index(tmp_path / "x")
    at.meet({f"{f}/{i}.jpg": (1, float(1000 * f + i)) for f in range(20) for i in range(100)})
    asked, waits = [], photoindex.waits
    monkeypatch.setattr(photoindex, "waits", lambda name, inbox: asked.append(name) or waits(name, inbox))
    shown = list(at.ids([f"3/{i}.jpg" for i in range(5)]).values())
    assert at.want([*shown, 999999]) == shown
    order = []
    while todo := at.unread(32, "", ["7"]):
        at.reading([i for i, _, _ in todo])
        order += [p for _, p, _ in todo]
        for i, _, _ in todo:
            at.learned(i, {"width": 1, "height": 1})
        assert len(todo) == 32 or len(order) == 2000
    assert len(set(order)) == 2000 and [p.partition("/")[0] for p in order[:5]] == ["3"] * 5 and {p.partition("/")[0] for p in order[5:105]} == {"7"}  # what is shown, what waits
    assert order[105:107] == ["19/99.jpg", "19/98.jpg"] and len(asked) <= 3 * 20  # the newest; a folder is asked about, not each photo each time
    assert at.want(shown) == []


def test_a_first_walk_tells_what_it_found_before_it_has_been_everywhere(tmp_path, monkeypatch):
    for f in range(4):
        shot(tmp_path / "s" / f"{f}" / "1.jpg", RED, size=(32, 32))
    monkeypatch.setattr(photowork, "EARLY", -1.0)
    told = []
    found = photowork.walk(filecore.Storage(tmp_path / "s", ro=True), [""], tell=told.append)
    assert [list(x) for x in told] == [[f"{f}/1.jpg"] for f in map(int, "".join(k[0] for k in found)[:3])]
    at = photoindex.Index(tmp_path / "x")
    at.first(told[0])
    before = at.ids(list(told[0]))
    assert at.meet(found) == (3, 0) and at.ids(list(told[0])) == before


def test_what_is_lent_goes_on_from_the_last_and_comes_round(tmp_path):
    at = photoindex.Index(tmp_path / "x")
    at.meet({f"{f}/{i}.jpg": (1, float(i)) for f in ("a", "책") for i in range(10)})
    ids = at.ids([f"a/{i}.jpg" for i in range(10)])
    for i in at.ids([f"{f}/{i}.jpg" for f in ("a", "책") for i in range(10)]).values():
        at.learned(i, {"width": 1, "height": 1})
    down = sorted(ids.values(), reverse=True)
    assert [at.lend(4, books=["책"]) for _ in range(4)] == [down[:4], down[4:8], down[8:], []]
    at.give_back(down[2:5])
    assert at.lend(4, books=["책"]) == down[2:5] and at.counts(["책"])["look"] == 10


def test_a_page_asks_again_for_the_pictures_that_are_still_to_come(client, key, site, tmp_path):
    alice = as_user(key)
    lib = made(client, alice)
    at = photoindex.Index(next(tmp_path.rglob("index.db")).parent)
    ids = [p["id"] for p in photos(client, alice, lib["id"])["photos"]][:3]
    broken = at.ids(["사진/broken.jpg"])["사진/broken.jpg"]
    at.db.execute("UPDATE photos SET read = 0 WHERE id = ?", (ids[1],))
    at.small_of(ids[1]).unlink()
    at.changed()
    r = client.get(f"{API}/{lib['id']}/thumbs?ids={','.join(map(str, [*ids, broken]))}", headers=alice)
    head, _ = unpack(r.content)
    assert [x["id"] for x in head["items"]] == [ids[0], ids[2]] and head["later"] == [ids[1]] and r.headers["cache-control"] == "no-store" and json.loads(at.said("want")) == [ids[1]]
    now = client.get(f"{API}/{lib['id']}/now", headers=alice).json()
    assert now == {"photos": 21, "read": 19, "look": 19, "looked": 19, "wrong": 1, "working": False, "held": now["held"], "asked": {"n": 0, "open": False}} and now["held"]["round"] == 1
    client.post(f"{API}/{lib['id']}/look-again", headers=alice)
    settled(client, alice, lib["id"])
    r = client.get(f"{API}/{lib['id']}/thumbs?ids={ids[1]}", headers=alice)
    assert unpack(r.content)[0]["later"] == [] and len(unpack(r.content)[1]) == 1 and "max-age" in r.headers["cache-control"]
    assert client.get(f"{API}/{lib['id']}/now", headers=as_user(key, "bob")).status_code == 404


def test_where_a_person_is_in_a_book_and_how_they_read_it_is_theirs(books, key):
    client, h, lid = books
    at = f"{API}/{lid}"
    how = {"lay": "two", "way": "rtl", "fit": "page", "cover": True, "halve": False}
    assert client.put(f"{at}/reading", json={"folder": "모험/1권", "page": "7.jpg", "at": 6, "of": 11}, headers=h).status_code == 204
    assert client.put(f"{at}/reading", json={"folder": "모험/2권", "page": "1.jpg", "at": 0, "of": 3}, headers=h).status_code == 204
    assert client.put(f"{at}/ways", json={"folder": "모험", "how": how}, headers=h).status_code == 204
    one = client.get(at, headers=h).json()
    assert [(r["folder"], r["page"], r["at"], r["of"]) for r in one["reading"]] == [("모험/2권", "1.jpg", 0, 3), ("모험/1권", "7.jpg", 6, 11)]  # what was read last first
    assert one["ways"] == [{"folder": "모험", "how": how}]
    assert client.put(f"{at}/reading", json={"folder": "모험/2권", "at": -1}, headers=h).status_code == 204
    assert [r["folder"] for r in client.get(at, headers=h).json()["reading"]] == ["모험/1권"]
    for wrong in ({"lay": "two"}, how | {"way": "up"}, how | {"cover": 1}, None):
        assert client.put(f"{at}/ways", json={"folder": "모험", "how": wrong}, headers=h).status_code == 400
    assert client.put(f"{at}/reading", json={"folder": "모험/1권", "at": 1, "of": 3}, headers=as_user(key, "bob")).status_code == 404


def test_two_who_read_the_same_books_each_have_their_own_place(client, key, site):
    alice, carol = as_user(key, "alice"), as_user(key, "carol")
    lid = made(client, alice, "shots", group="lab", books=True)["id"]
    client.put(f"{API}/{lid}/reading", json={"folder": "", "page": "a.jpg", "at": 0, "of": 1}, headers=alice)
    assert len(client.get(f"{API}/{lid}", headers=alice).json()["reading"]) == 1 and client.get(f"{API}/{lid}", headers=carol).json()["reading"] == []


# ── scans kept as a zip ──


class Old(zipfile.ZipInfo):
    """A name as an old Windows wrote it: in its own letters, and without a word of which."""

    letters = "utf-8"

    def _encodeFilenameFlags(self):  # noqa: N802 — zipfile's name for it
        return self.filename.encode(self.letters), self.flag_bits & ~0x800


def bound(at: Path, pages: dict[str, bytes], letters: str = "", how: int = zipfile.ZIP_STORED) -> Path:
    """A zip as it comes; `letters`: the ones its names are in, unsaid."""
    at.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(at, "w", how) as z:
        for name, data in pages.items():
            info = Old(name) if letters else zipfile.ZipInfo(name)
            if isinstance(info, Old):
                info.letters = letters
            info.compress_type = how
            z.writestr(info, data)
    return at


def drawn(color, seed=0, size=(300, 420)) -> bytes:
    kept = io.BytesIO()
    picture(color, size, seed).save(kept, "JPEG", quality=88)
    return kept.getvalue()


def held(path: Path) -> list[str]:
    with path.open("rb") as f, photozip.open_zip(f) as z:
        return list(photozip.pages(z, photoindex.is_picture))


def test_a_zip_is_read_by_the_names_a_person_would_give(tmp_path):
    p = {"a": b"1"}
    assert held(bound(tmp_path / "a.zip", {"1권/001.jpg": p["a"], "1권/002.jpg": b"2", "1권/Thumbs.db": b"", "__MACOSX/1권/._001.jpg": b""})) == ["001.jpg", "002.jpg"]  # one folder holds it all: it is the zip's own
    assert held(bound(tmp_path / "b.zip", {"책/1화/1.jpg": b"1", "책/2화/1.png": b"2"})) == ["1화/1.jpg", "2화/1.png"]
    assert held(bound(tmp_path / "c.zip", {"표지.jpg": b"1", "속/1.jpg": b"2", "../밖.jpg": b"", ".숨김/1.jpg": b"", "읽어 주세요.txt": b""})) == ["표지.jpg", "속/1.jpg"]
    assert held(bound(tmp_path / "d.zip", {"one\\1.jpg": b"1", "two\\1.jpg": b"2"})) == ["one/1.jpg", "two/1.jpg"]
    assert held(bound(tmp_path / "e.zip", {"글.txt": b"1"})) == []


@pytest.mark.parametrize(("letters", "names"), [("cp949", ["모험/머리말.jpg", "모험/똠방각하.jpg"]), ("euc_kr", ["가/나.jpg", "다/라.jpg"]), ("cp949", ["뷁 똠/펲시콜라 1.jpg"]), ("cp932", ["第01巻/表紙.jpg", "第02巻/あとがき.jpg"]), ("cp932", ["冒険/一.jpg"]), ("utf-8", ["책/ñ.jpg", "둘/é.jpg"])])
def test_names_in_the_letters_of_another_day_are_read(tmp_path, letters, names):
    at = bound(tmp_path / "x.zip", dict.fromkeys(names, b"1"), letters)
    if letters != "utf-8":
        assert names[0].encode(letters) in at.read_bytes() and names[0].encode() not in at.read_bytes()
    want = [n.partition("/")[2] for n in names] if len({n.partition("/")[0] for n in names}) == 1 else names
    assert held(at) == want


def test_a_name_that_is_said_once_more_is_read_from_there(tmp_path):
    """Info-ZIP's own way: the name in old letters, and beside it in ones that all read."""
    old = "é?.jpg".encode("cp437")
    at, more = bound(tmp_path / "x.zip", {"#" * 6 + ".jpg": b"1"}), "éñ.jpg".encode()
    data = at.read_bytes().replace(b"#" * 6 + b".jpg", b"./" * 2 + old)
    end = data.rindex(b"PK\5\6")
    entry = data.rindex(b"PK\1\2")
    extra = struct.pack("<HHBI", 0x7075, 5 + len(more), 1, zlib.crc32(b"./" * 2 + old)) + more
    data = data[:entry + 30] + struct.pack("<H", len(extra)) + data[entry + 32:end] + extra + data[end:end + 12] + struct.pack("<I", end - entry + len(extra)) + data[end + 16:]
    at.write_bytes(data)
    assert held(at) == ["éñ.jpg"]


def test_a_zip_that_cannot_be_read_says_why(tmp_path, monkeypatch):
    whole = bound(tmp_path / "a.zip", {"1.jpg": b"1" * 5000, "2.jpg": b"2"}).read_bytes()
    for name, data in (("cut", whole[:-40]), ("none", b"PK"), ("empty", b"")):
        (tmp_path / f"{name}.zip").write_bytes(data)
        with pytest.raises(photozip.Shut, match=photozip.BROKEN):
            held(tmp_path / f"{name}.zip")
    locked = bytearray(whole)
    for at in [i for i in range(len(locked)) if locked[i:i + 4] == b"PK\1\2"]:
        locked[at + 8] |= 1
    (tmp_path / "locked.zip").write_bytes(locked)
    with pytest.raises(photozip.Shut, match=photozip.LOCKED):
        held(tmp_path / "locked.zip")
    for how in (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA):  # nothing bounds how much of these comes out at a time
        with pytest.raises(photozip.Shut, match=photozip.PACKED):
            held(bound(tmp_path / "packed.zip", {"1.jpg": b"1" * 5000}, how=how))
    torn = bytearray(bound(tmp_path / "b.zip", {"1.jpg": b"1" * 5000, "2.jpg": b"2"}, how=zipfile.ZIP_DEFLATED).read_bytes())
    entry = torn.index(b"PK\1\2")
    torn[entry + 24:entry + 28] = struct.pack("<I", 100)  # it says it is smaller than it is
    (tmp_path / "torn.zip").write_bytes(torn)
    with (tmp_path / "torn.zip").open("rb") as f, photozip.open_zip(f) as z:
        with pytest.raises(photozip.Shut, match=photozip.TORN):
            photozip.out(z, z.getinfo("1.jpg"))
        assert photozip.out(z, z.getinfo("2.jpg")) == b"2"
    monkeypatch.setattr(photozip, "PICTURES", 1)
    with pytest.raises(photozip.Shut, match=photozip.LARGE):
        held(tmp_path / "a.zip")
    monkeypatch.setattr(photozip, "PICTURES", 2)
    assert len(held(tmp_path / "a.zip")) == 2
    monkeypatch.setattr(photozip, "NAMES", 50)
    with pytest.raises(photozip.Shut, match=photozip.LARGE):
        held(tmp_path / "a.zip")
    monkeypatch.setattr(photozip, "PAGE", 100)
    monkeypatch.setattr(photozip, "NAMES", 1 << 20)
    with (tmp_path / "a.zip").open("rb") as f, photozip.open_zip(f) as z:
        assert photozip.out(z, z.getinfo("2.jpg")) == b"2"
        with pytest.raises(photozip.Shut, match=photozip.LARGE):
            photozip.out(z, z.getinfo("1.jpg"))


def test_a_zip_of_scans_is_a_book_among_the_folders(client, key, site, monkeypatch):
    me = site / "data" / "alice" / "만화"
    first = {f"1권/{i}.jpg": drawn(RED, i) for i in range(1, 12)}
    bound(me / "모험" / "1권.zip", first, how=zipfile.ZIP_DEFLATED)
    bound(me / "모험" / "2권.CBZ", {"1화/1.jpg": drawn(BLUE, 1), "2화/1.jpg": drawn(BLUE, 2)})
    shot(me / "모험" / "10권" / "1.jpg", GREEN, size=(300, 420))
    (me / "모험" / "망가진.zip").write_bytes(b"PK\3\4 not a zip")
    (me / "글.zip").write_bytes(bound(site / "x.zip", {"a.txt": b"1"}).read_bytes())
    h = as_user(key, "alice")
    lid = made(client, h, "만화", books=True)["id"]
    one = client.get(f"{API}/{lid}", headers=h).json()
    assert [(f["path"], f["n"], f["book"], f["target"], f["waiting"]) for f in one["folders"]] == [
        ("모험/1권.zip", 11, True, False, False), ("모험/2권.CBZ/1화", 1, True, False, False), ("모험/2권.CBZ/2화", 1, True, False, False), ("모험/10권", 1, True, False, False)]
    assert (one["photos"], one["read"], one["wrong"]) == (14, 14, 2)  # one is broken, one holds no picture
    assert client.get(f"{API}/{lid}/faults", headers=h).json()["faults"] == [{"path": "만화/글.zip", "why": "그림이 들어 있지 않은 zip 입니다. zip 안에 든 zip 은 열지 않습니다."}, {"path": "만화/모험/망가진.zip", "why": "zip 을 열 수 없습니다. 파일이 온전한지 확인해 주세요."}]
    pages = photos(client, h, lid, folder="모험/1권.zip", order="name")["photos"]
    assert [p["name"] for p in pages] == [f"{i}.jpg" for i in range(1, 12)] and (pages[0]["width"], pages[0]["height"]) == (300, 420)
    assert len(unpack(client.get(f"{API}/{lid}/thumbs?ids={pages[0]['id']}", headers=h).content)[0]["items"]) == 1
    # a page as it is
    at = f"{API}/{lid}/page"
    r = client.get(at, params={"path": "만화/모험/1권.zip/7.jpg"}, headers=h)
    assert r.status_code == 200 and r.content == first["1권/7.jpg"] and r.headers["content-type"] == "image/jpeg" and r.headers["x-content-type-options"] == "nosniff"
    for no in ("만화/모험/1권.zip/1권/7.jpg", "만화/모험/1권.zip", "만화/모험/10권/1.jpg", "../bob/x.zip/1.jpg", ""):
        assert client.get(at, params={"path": no}, headers=h).status_code == 404, no
    assert client.get(at, params={"path": "만화/모험/1권.zip/7.jpg"}, headers=as_user(key, "bob")).status_code == 404
    # where one is in it is kept as in any book
    assert client.put(f"{API}/{lid}/reading", json={"folder": "모험/1권.zip", "page": "7.jpg", "at": 6, "of": 11}, headers=h).status_code == 204
    assert client.get(f"{API}/{lid}", headers=h).json()["reading"][0]["folder"] == "모험/1권.zip"
    # one that has not changed is not opened again; one that has is
    opened: list[str] = []
    was = photozip.open_zip
    monkeypatch.setattr(photozip, "open_zip", lambda f: opened.append(f.name) or was(f))
    client.post(f"{API}/{lid}/look-again", headers=h)
    settled(client, h, lid)
    assert not opened and client.get(f"{API}/{lid}", headers=h).json()["photos"] == 14
    photoindex.Index(photoindex.owner_dir(site / "state", lid)).db.execute("DELETE FROM photos WHERE path LIKE '%.zip/%'")  # as a version that knew no zips leaves it
    client.post(f"{API}/{lid}/look-again", headers=h)
    settled(client, h, lid)
    assert len(opened) == 2 and client.get(f"{API}/{lid}", headers=h).json()["photos"] == 14  # its names, then its pages
    opened.clear()
    bound(me / "모험" / "1권.zip", {f"{i}.jpg": drawn(RED, i) for i in range(1, 4)})
    client.post(f"{API}/{lid}/look-again", headers=h)
    settled(client, h, lid)
    assert opened and [p["name"] for p in photos(client, h, lid, folder="모험/1권.zip", order="name")["photos"]] == ["1.jpg", "2.jpg", "3.jpg"]
    (me / "모험" / "1권.zip").rename(me / "1권.zip")
    assert client.get(at, params={"path": "만화/모험/1권.zip/1.jpg"}, headers=h).status_code == 404  # gone, before it is walked again
    client.post(f"{API}/{lid}/look-again", headers=h)
    settled(client, h, lid)
    assert {p["id"] for p in photos(client, h, lid, folder="1권.zip")["photos"]} and photos(client, h, lid, folder="모험/1권.zip")["total"] == 0


def test_a_zip_among_photos_is_left_out_of_all_that_sorts_them(client, key, site):
    me = site / "data" / "alice" / "shots"
    bound(me / "묶음.zip", {"1.jpg": drawn(RED, 1), "2.jpg": drawn(BLUE, 2)})
    h = as_user(key, "alice")
    lid = made(client, h, "shots")["id"]
    one = client.get(f"{API}/{lid}", headers=h).json()
    z = next(f for f in one["folders"] if f["path"] == "묶음.zip")
    assert (z["book"], z["target"], z["waiting"]) == (True, False, False) and one["look"] == one["looked"] == one["photos"] - 2
    pid = photos(client, h, lid, folder="묶음.zip")["photos"][0]["id"]
    r = client.post(f"{API}/{lid}/move", json={"moves": [{"id": pid, "to": "여행"}]}, headers=h).json()
    assert r["moved"] == 0 and r["left"][0]["why"] == "zip 안의 그림은 옮기지 않습니다."
    assert client.post(f"{API}/{lid}/find", json={"like": pid}, headers=h).status_code == 409
    assert all(p["id"] != pid for g in client.get(f"{API}/{lid}/suggest", headers=h).json()["groups"] for p in g["photos"])


# ── the same files on the files' pages ────────────────────────────────────

STORE = "/vault/api/v1/storage"


def place_of(client, h, group=None):
    return next(p["id"] for p in client.get(API, headers=h).json()["places"] if p["group"] == group)


def folders(client, h, lid) -> dict[str, int]:
    return {f["path"]: f["n"] for f in client.get(f"{API}/{lid}", headers=h).json()["folders"]}


def small_pictures(client, h, lid, folder):
    ids = [p["id"] for p in photos(client, h, lid, folder=folder, order="name")["photos"]]
    return ids, unpack(client.get(f"{API}/{lid}/thumbs", headers=h, params={"ids": ",".join(map(str, ids))}).content)[1]


def test_what_the_files_pages_do_shows_among_the_photos_at_once(client, key, site, monkeypatch):
    h, lid = as_user(key), (lib := made(client, as_user(key)))["id"]
    at, pid = f"{STORE}/{place_of(client, h)}/files", place_of(client, h)
    monkeypatch.setattr(photowork, "index", lambda d, ended: {})  # no walk of the folders comes to its help
    before, pictures = small_pictures(client, h, lid, "20240501_제주")
    assert len(before) == 6 == len(pictures)
    # a folder that is renamed keeps its photos, with what was made of them
    assert client.post(f"{at}/move", headers=h, json={"from": "사진/20240501_제주", "to": "사진/여행/제주도"}).json()["path"] == "사진/여행/제주도"
    assert folders(client, h, lid)["여행/제주도"] == 6 and "20240501_제주" not in folders(client, h, lid)
    assert small_pictures(client, h, lid, "여행/제주도") == (before, pictures)
    # several moved together, one deleted, and one brought back from the trash
    some = ["사진/여행/제주도/IMG_100.jpg", "사진/여행/제주도/IMG_101.jpg"]
    client.post(f"{at}/move", headers=h, json={"from": some, "into": "사진/20240712_산"})
    assert folders(client, h, lid)["20240712_산"] == 8 and folders(client, h, lid)["여행/제주도"] == 4
    gone = client.request("DELETE", f"{at}?path=사진/화면&path=사진/여행/제주도/IMG_102.jpg", headers=h).json()
    now = folders(client, h, lid)
    assert "화면" not in now and now["여행/제주도"] == 3
    assert not any(x.is_file() for x in (site / "state" / "photos" / lid / "small").rglob(str(before[2]))), "its small picture went with it"  # (a folder there is named by a number too)
    client.post(f"{at}/move", headers=h, json={"from": gone["trash"][1], "to": "사진/여행/제주도/IMG_102.jpg"})
    assert folders(client, h, lid)["여행/제주도"] == 4
    # one that is no photo any more, and one that is one now
    client.post(f"{at}/move", headers=h, json={"from": "사진/여행/제주도/IMG_103.jpg", "to": "사진/여행/제주도/IMG_103.txt"})
    assert folders(client, h, lid)["여행/제주도"] == 3
    client.post(f"{at}/move", headers=h, json={"from": "사진/여행/제주도/IMG_103.txt", "to": "사진/여행/제주도/IMG_103.jpg"})
    assert folders(client, h, lid)["여행/제주도"] == 4
    # sent from the person's computer
    data = shot(site / "one.jpg", GREEN, "2024:07:12 10:00:00").read_bytes()
    up = client.post(f"{at}/upload", headers=h, json={"path": "사진/여행/새 사진.jpg", "size": len(data)}).json()
    assert client.put(f"{at}/upload/{up['id']}?offset=0", headers=h | {"content-type": "application/octet-stream"}, content=data).json()["done"]
    assert folders(client, h, lid)["여행"] == 1
    assert client.get(f"/photos/api/v1/at?place={pid}", headers=h).json()["libraries"] == [{k: lib[k] for k in ("id", "name", "group", "place", "path", "inbox", "leave", "books", "taken", "created")}]
    assert client.get("/photos/api/v1/at?place=other", headers=h).json()["libraries"] == []


def test_what_is_said_of_a_folder_goes_with_it_when_the_files_pages_rename_it(client, key, site):
    h, lid = as_user(key), made(client, as_user(key))["id"]
    at, one = f"{STORE}/{place_of(client, h)}/files", f"{API}/{lid}"
    policy = {"start": "a", "blocks": [
        {"id": "a", "kind": "ask", "if": {"of": [{"field": "folder", "op": "in", "value": "20240501_제주"}, {"field": "there", "op": "is", "value": "화면/{yyyy}"}, {"field": "name", "op": "has", "value": "화면"}]}, "yes": "b", "no": "c"},
        {"id": "b", "kind": "folder", "to": "화면/{yyyy}/{mm}"}, {"id": "c", "kind": "folder", "to": "화면 {yyyy}", "then": "d"}, {"id": "d", "kind": "folder", "to": "20240501_제주"}]}
    client.patch(one, headers=h, json={"leave": ["20240712_산"], "books": ["화면"], "policy": policy})
    settled(client, h, lid)
    client.put(f"{one}/reading", headers=h, json={"folder": "화면", "page": "Screenshot_2.png", "at": 2, "of": 6})
    for a, b in (("화면", "스캔/{화면}"), ("20240712_산", "산"), ("20240501_제주", "제주")):
        client.post(f"{at}/move", headers=h, json={"from": f"사진/{a}", "to": f"사진/{b}"})
    d = settled(client, h, lid)
    assert (d["leave"], d["books"], [r["folder"] for r in d["reading"]]) == (["산"], ["스캔/{화면}"], ["스캔/{화면}"])
    a, b, c, e = client.get(f"{one}/policy", headers=h).json()["policy"]["blocks"]
    assert [x["value"] for x in a["if"]["of"]] == ["제주", "스캔/{{화면}}/{yyyy}", "화면"], "a name that is asked for is no folder"
    assert (b["to"], c["to"], e["to"]) == ("스캔/{{화면}}/{yyyy}/{mm}", "화면 {yyyy}", "제주")
    # the library's own folder: it is the library still, by the name of its folder, which it was called by
    client.post(f"{at}/move", headers=h, json={"from": "사진", "to": "그림/가족"})
    d = client.get(one, headers=h).json()
    assert (d["path"], d["name"], d["there"], d["leave"], d["photos"]) == ("그림/가족", "가족", True, ["산"], 21)
    # and out of it: nothing is said any more of what is not in it
    client.post(f"{at}/move", headers=h, json={"from": "그림/가족/산", "to": "산"})
    assert client.get(one, headers=h).json()["leave"] == []
    assert settled(client, h, lid)["photos"] == 15  # how many there are is known once the folder was walked


def test_a_photo_that_was_moved_twice_is_taken_back_from_where_it_is(client, key, site):
    h, lid = as_user(key), made(client, as_user(key))["id"]
    at, one = f"{STORE}/{place_of(client, h)}/files", f"{API}/{lid}"
    new = photos(client, h, lid, folder="", order="name")["photos"]
    batch = client.post(f"{one}/move", headers=h, json={"moves": [{"id": p["id"], "to": "20240501_제주"} for p in new if p["name"] == "IMG_106.jpg"]}).json()["batch"]
    client.post(f"{at}/move", headers=h, json={"from": "사진/20240501_제주", "to": "사진/제주"})
    client.post(f"{at}/move", headers=h, json={"from": "사진/제주/IMG_106.jpg", "to": "사진/제주/돌담.jpg"})
    assert client.post(f"{one}/undo", headers=h, json={"batch": batch}).json() == {"moved": 1, "left": [], "batch": "", "named": []}
    assert (site / "data" / "alice" / "사진" / "IMG_106.jpg").exists() and not (site / "data" / "alice" / "사진" / "제주" / "돌담.jpg").exists()
    assert client.get(f"{one}/moves", headers=h).json()["moves"][0]["to"] == "제주", "where they were put, not where they went back to"


def test_a_library_whose_folder_went_away_says_so_and_is_given_another_with_all_that_is_known(client, key, site):
    h, lid = as_user(key), made(client, as_user(key))["id"]
    one, me = f"{API}/{lid}", site / "data" / "alice"
    client.patch(one, headers=h, json={"leave": ["화면"]})
    before, pictures = small_pictures(client, h, lid, "화면")
    (me / "사진").rename(me / "옛 사진")  # over SMB: no page saw it
    client.post(f"{one}/look-again", headers=h)
    d = settled(client, h, lid)
    assert (d["there"], d["photos"], client.get(API, headers=h).json()["libraries"][0]["there"]) == (False, 21, False)
    assert client.patch(one, headers=h, json={"path": "없는 곳"}).status_code == 404
    assert client.patch(one, headers=h, json={"path": "옛 사진"}).json()["path"] == "옛 사진"
    d = settled(client, h, lid)
    assert (d["there"], d["photos"], d["leave"]) == (True, 21, ["화면"]) and small_pictures(client, h, lid, "화면") == (before, pictures)
    # deleted on the files' pages, and brought back
    at = f"{STORE}/{place_of(client, h)}/files"
    trash = client.request("DELETE", f"{at}?path=옛 사진", headers=h).json()["trash"][0]
    assert client.get(one, headers=h).json()["there"] is False
    client.post(f"{at}/move", headers=h, json={"from": trash, "to": "옛 사진"})
    d = settled(client, h, lid)
    assert (d["there"], d["photos"]) == (True, 21) and small_pictures(client, h, lid, "화면") == (before, pictures)


def test_what_is_moved_while_the_folders_are_walked_is_not_lost(client, key, site, monkeypatch):
    h, lid = as_user(key), made(client, as_user(key))["id"]
    at, me = f"{STORE}/{place_of(client, h)}/files", site / "data" / "alice"
    before, pictures = small_pictures(client, h, lid, "20240501_제주")
    walk, read, reads = photowork.walk, photowork.read, []

    def moved(a, b):
        assert client.post(f"{at}/move", headers=h, json={"from": a, "to": b}).status_code == 200
    sub, top, smb = lambda: moved("사진/20240501_제주", "사진/제주"), lambda: moved("사진", "그림"), lambda: (me / "그림").rename(me / "다른 곳")
    meanwhile = [(None, sub), (top, None), (None, smb)]

    def slow(*a, **kw):  # moved after it was everywhere, it comes back with where they were; before it set out, with nothing at all
        before, after = meanwhile.pop(0) if meanwhile else (None, None)
        if before:
            before()
        found = walk(*a, **kw)
        if after:
            after()
        return found
    monkeypatch.setattr(photowork, "walk", slow)
    monkeypatch.setattr(photowork, "read", lambda f, name, mtime: reads.append(name) or read(f, name, mtime))
    client.post(f"{API}/{lid}/look-again", headers=h)
    d = settled(client, h, lid)
    assert (d["path"], d["photos"], d["there"], meanwhile) == ("그림", 21, False, []), "the last was over SMB: it waits for its folder, with all that is known"
    (me / "다른 곳").rename(me / "그림")
    client.post(f"{API}/{lid}/look-again", headers=h)
    d = settled(client, h, lid)
    assert (d["photos"], d["there"]) == (21, True) and small_pictures(client, h, lid, "제주") == (before, pictures)
    assert set(reads) <= {"broken.jpg"}, "no photo is read again: one that could not be read is tried once more where it is now"


def test_a_zip_and_a_projects_photos_follow_too(client, key, site):
    h, me = as_user(key), site / "data" / "alice"
    with zipfile.ZipFile(me / "사진" / "1권.zip", "w") as z:
        for i in range(3):
            z.write(shot(site / "tmp" / f"{i}.jpg", RED, seed=i), f"{i}.jpg")
    lid, at = made(client, h)["id"], f"{STORE}/{place_of(client, h)}/files"
    before, pictures = small_pictures(client, h, lid, "1권.zip")
    client.put(f"{API}/{lid}/reading", headers=h, json={"folder": "1권.zip", "page": "1.jpg", "at": 1, "of": 3})
    client.post(f"{at}/move", headers=h, json={"from": "사진/1권.zip", "to": "사진/만화/첫째 권.cbz"})
    assert small_pictures(client, h, lid, "만화/첫째 권.cbz") == (before, pictures) and len(before) == 3
    assert client.get(f"{API}/{lid}", headers=h).json()["reading"][0]["folder"] == "만화/첫째 권.cbz"
    client.post(f"{at}/move", headers=h, json={"from": "사진/만화/첫째 권.cbz", "to": "사진/만화/첫째 권.bak"})
    assert not [f for f in folders(client, h, lid) if f.startswith("만화")]
    # a member's page, and another member's
    team, theirs = made(client, h, "shots", "lab")["id"], as_user(key, "carol")
    client.post(f"{STORE}/{place_of(client, theirs, 'lab')}/files/move", headers=theirs, json={"from": "shots/a.jpg", "to": "shots/전시/a.jpg"})
    assert folders(client, h, team) == {"전시": 1}


def test_a_photo_moved_while_the_worker_reads_is_read_the_next_time(tmp_path):
    at = photoindex.Index(tmp_path / "x")
    shot(tmp_path / "all" / "b.jpg", RED)
    at.first({"a.jpg": (1, 1.0)})  # it was there when the folders were walked
    job = {"index": str(tmp_path / "x"), "root": str(tmp_path / "all"), "top": "", "threads": 1}
    walk = photowork.walk
    try:
        photowork.walk = lambda *a, **k: {"a.jpg": (1, 1.0)}
        photowork.index(job, threading.Event())
    finally:
        photowork.walk = walk
    assert at.counts()["wrong"] == 0 and not at.faults()
    at.follow([("a.jpg", "b.jpg")], photoindex.is_picture)
    photowork.index(job, threading.Event())
    assert at.counts() | {"look": 0} == {"photos": 1, "read": 1, "look": 0, "looked": 0, "wrong": 0}


def test_a_page_is_told_which_of_a_folder_has_a_name(client, key, site):
    h, lid = as_user(key), made(client, as_user(key))["id"]
    d = photos(client, h, lid, folder="20240501_제주", order="name", n=2, name="IMG_104.jpg")
    assert (d["at"], len(d["photos"]), d["photos"][-1]["name"]) == (4, 5, "IMG_104.jpg")
    d = photos(client, h, lid, folder="20240501_제주", order="name", n=2, name="없는 것.jpg")
    assert (d["at"], len(d["photos"])) == (None, 2)


def test_many_are_downloaded_together_from_wherever_they_are(client, key, site):
    h, at = as_user(key), f"{STORE}/{place_of(client, as_user(key))}/files"
    shot(site / "data" / "alice" / "사진" / "화면" / "IMG_100.jpg", GREEN)
    some = ["사진/20240501_제주/IMG_100.jpg", "사진/화면/IMG_100.jpg", "사진/notes.txt"]
    named = client.post(f"{at}/pack", headers=h, json={"paths": some}).json()["pack"]
    r = client.get(f"{at}/download?pack={named}", headers=h)
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert sorted(z.namelist()) == ["IMG_100 (2).jpg", "IMG_100.jpg", "notes.txt"]
        assert z.read("IMG_100 (2).jpg") == (site / "data" / "alice" / some[1]).read_bytes()
    assert client.get(f"{at}/download?pack={named}", headers=as_user(key, "bob")).status_code == 404
    assert client.get(f"{at}/download?pack=none", headers=h).status_code == 404
    assert client.post(f"{at}/pack", headers=h, json={"paths": []}).status_code == 400
    assert client.post(f"{at}/pack", headers=h, json={"paths": ["사진/없다.jpg"]}).status_code == 404
