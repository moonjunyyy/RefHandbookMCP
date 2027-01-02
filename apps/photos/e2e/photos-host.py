"""The photo folders as their service answers them (portal/photos.py in the vault service), for the screen tests: no socket — a
request is a line of JSON on stdin, its answer a line on stdout. The photos are made up (scenes.py), read, and looked at by
the tests' small model (tests/photo-model); they are real files in a folder that goes with the process."""
import base64
import json
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "src"), str(Path(__file__).parent)]
os.environ.setdefault("PORTAL_REALM", "M00NNY.KR")

import scenes  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from portal import photowork, tokens  # noqa: E402
from portal.config import Settings  # noqa: E402
from portal.vault import Registry, create_app  # noqa: E402

UID, API = "tester", "/photos/api/v1/libraries"
top = Path(tempfile.mkdtemp(prefix="photos-e2e-"))
photos = top / "data" / UID / "사진"
scenes.make(photos)
(photos / "비어 있는 폴더").mkdir()
scenes.books(top / "data" / UID / "책장")
if os.environ.get("PHOTO_AGAIN"):  # again.js, follows.js
    scenes.astray(photos, top / "data" / UID / "묶음")
if os.environ.get("PHOTO_MANY"):  # places.js
    scenes.shelved(photos)
if os.environ.get("PHOTO_ROUND"):  # round.js
    scenes.unsorted(photos)
scenes.odd(top / "data" / UID / "모음")
(top / "project" / "chain").mkdir(parents=True)
key, home = Ed25519PrivateKey.generate(), "https://www.m00nny.kr"
threads = int(os.environ.get("PHOTO_THREADS", "2"))
s = Settings(audit_log="/dev/null", sso_issuer=home, site_file=str(ROOT / "deploy" / "site.toml"), photo_model=os.environ.get("PHOTO_MODEL") or str(ROOT / "tests" / "photo-model"), photo_threads=threads)
app = create_app(s, Registry(":memory:"), key.public_key(), roots=f"{top}/data/{{user}}=storage,{top}/project/{{group}}=project", data_dir=str(top / "state"),
                 groups_of=lambda uid: ["chain"], projects_of=lambda uid: {"chain"}, photo_work=photowork.index)
client = TestClient(app, base_url=home)


def ask(method: str, path: str, headers: dict | None = None, body: bytes = b""):
    return client.request(method, path, headers={**(headers or {}), "X-Auth-Token": tokens.issue(key, home, "vault", UID)}, content=body)


def said(method: str, path: str, d: dict | None = None):
    return ask(method, path, {"content-type": "application/json"}, json.dumps(d).encode() if d is not None else b"").json()


# one library is there, one of books and one of many folders, read to their end, before the first page asks
place = next(p["id"] for p in said("GET", API)["places"] if p["group"] is None)
lib = said("POST", API, {"place": place, "path": "사진", "name": "우리 사진"})["id"]
shelf = said("POST", API, {"place": place, "path": "책장", "name": "책장", "books": True})["id"]
many = said("POST", API, {"place": place, "path": "모음", "name": "모음"})["id"]
while any(app.state.photos.busy(x) for x in (lib, shelf, many)):
    threading.Event().wait(0.05)
print(json.dumps({"n": 0, "library": lib, "books": shelf, "odd": many, "place": place}), flush=True)
try:
    for line in sys.stdin:
        q = json.loads(line)
        if q.get("file"):  # a photo's bytes, for a test that brings one of its own
            print(json.dumps({"n": q["n"], "status": 200, "headers": {}, "body": base64.b64encode(next(photos.rglob(q["file"])).read_bytes()).decode()}), flush=True)
            continue
        if q.get("put"):  # one of the photos once more, by another name, where no page saw it
            shutil.copyfile(photos / q["put"]["from"], photos / q["put"]["to"])
            print(json.dumps({"n": q["n"], "status": 200, "headers": {}, "body": ""}), flush=True)
            continue
        headers = {k: v for k, v in q.get("headers", {}).items() if k.lower() in ("range", "accept-language", "content-type", "x-requested-with", "cookie")}
        r = ask(q["method"], q["path"], headers, base64.b64decode(q.get("body", "")))
        print(json.dumps({"n": q["n"], "status": r.status_code, "headers": dict(r.headers), "body": base64.b64encode(r.content).decode()}), flush=True)
finally:
    shutil.rmtree(top, ignore_errors=True)
