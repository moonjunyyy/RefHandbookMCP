"""What people had in the site's apps by 0.22.0: a small group's year, something in every store there is."""

import grp
from pathlib import Path

from person import Model

SCENES = Path(__file__).resolve().parents[3] / "apps/photos/e2e"


def day(bed):
    bed.until(lambda: grp.getgrnam("garden"), "NSS: the projects")
    mina, jun, sora, theo = (bed.person(u).sign_in() for u in ("mina", "jun", "sora", "theo"))
    days_and_todos(mina, jun, sora, theo)
    files_and_notes(bed, mina, jun, sora)
    photos(bed, mina, sora)
    words_for_all(mina, jun, sora)
    blogs(mina, sora)
    kept_in_apps(mina, theo)
    models(mina, jun)
    let(theo)


def days_and_todos(mina, jun, sora, theo):
    at = "/calendar/api/v1"

    def main(p, kind, owner):
        return next(c["id"] for c in p.get(f"{at}/calendars")["calendars"] if (c["kind"], c["owner"], c["main"]) == (kind, owner, True))

    def event(p, cal, summary, start, end, **more):
        return p.post(f"{at}/events", {"cal": cal, "summary": summary, "start": start, "end": end, **more})

    own, atlas = main(mina, "user", "mina"), main(mina, "group", "atlas")
    run = mina.post(f"{at}/calendars", {"name": "운동", "color": "#33aa55"})["id"]
    field = jun.post(f"{at}/calendars", {"name": "답사", "group": "atlas"})["id"]
    event(mina, own, "치과", "2026-11-03T05:00:00Z", "2026-11-03T06:00:00Z", location="시내", description="2번째")
    event(mina, own, "출장", "2026-11-05", "2026-11-07", allday=True)
    event(mina, own, "생일", "2026-03-12", "2026-03-12", allday=True, rrule="FREQ=YEARLY")
    event(mina, run, "달리기", "2026-10-05T21:30:00Z", "2026-10-05T22:10:00Z", rrule="FREQ=WEEKLY;BYDAY=MO,TH")
    standup = event(jun, atlas, "아침 모임", "2026-11-02T00:30:00Z", "2026-11-02T00:45:00Z", rrule="FREQ=WEEKLY;BYDAY=MO,WE,FR")
    mina.patch(f"{at}/events/{standup['id']}", {"exdates": ["2026-11-04T00:30:00Z"]})
    event(jun, field, "바닷가 측량", "2026-12-10T01:00:00Z", "2026-12-10T08:00:00Z", assignee="sora")
    event(theo, main(theo, "group", "garden"), "물 주기", "2026-12-01T22:00:00Z", "2026-12-01T22:20:00Z", rrule="FREQ=DAILY;INTERVAL=2;COUNT=40")
    mina.post(f"{at}/feeds")
    jun.post(f"{at}/devices", {"name": "폰"})

    def todo(p, text, **more):
        return p.post(f"{at}/tasks", {"text": text, **more})["id"]

    def done(p, tid):
        p.patch(f"{at}/tasks/{tid}", {"done": True})

    talk = todo(mina, "발표 준비", due="2026-12-20", day="2026-12-15", note="스무 장 안쪽으로", est=120, star=True)
    parts = [todo(mina, part, parent=talk) for part in ("그림 고르기", "말할 것 적기", "연습")]
    done(mina, parts[0])
    todo(mina, "약 먹기", day="2026-12-28", rrule="FREQ=DAILY")
    todo(mina, "장보기", due="2026-12-29")
    done(mina, todo(mina, "세금 신고"))
    todo(jun, "측량기 빌리기", group="atlas", due="2026-12-09", assignee="sora")
    todo(sora, "표 그리기", group="atlas", state="doing")
    todo(theo, "씨앗 주문", group="garden")
    mina.post(f"{at}/tasks/{talk}/block", {"start": "2026-12-15T05:00:00Z", "cal": own})


NOTES = {
    "집.md": "# 집\n\n[[일/지도]] 와 [[사람/소라|소라]] 로 간다. #처음\n",
    "일/지도.md": "---\ntags: [지도, 일]\n---\n# 지도\n\n- [ ] 바닷가 다시 재기\n- [x] 산 쪽\n\n$$ \\int_0^1 f(x)\\,dx $$\n\n![[그림.png]]\n",
    "사람/소라.md": "# 소라\n\n[[집]]에서 처음 만났다.\n",
    "표.md": "| 달 | 값 |\n|---|---|\n| 1 | 10 |\n| 2 | 20 |\n",
}


def files_and_notes(bed, mina, jun, sora):
    """Storage as people fill it: from the browser, and from beside it (over SMB the files are only there one day)."""
    at = "/vault/api/v1"
    own, team = Path("/data/mina/노트"), Path("/project/atlas/회의록")
    for name, text in NOTES.items():
        (own / name).parent.mkdir(parents=True, exist_ok=True)
        (own / name).write_text(text)
    bed.python("import sys; from PIL import Image; Image.linear_gradient('L').save(sys.argv[1])", str(own / "그림.png"))
    team.mkdir(parents=True)
    (team / "첫 모임.md").write_text("# 첫 모임\n\n모두 왔다.\n")

    notes = mina.post(f"{at}/vaults", {"path": str(own), "name": "노트"})["id"]
    mina.put(f"{at}/vaults/{notes}/file?path=일/회의.md", {"text": "# 회의\n\n[[지도]] 얘기.\n"})
    mina.post(f"{at}/vaults/{notes}/move", {"from": "표.md", "to": "일/표.md"})
    jun.post(f"{at}/vaults", {"path": str(team), "name": "회의록"})

    def place(p, group=None):
        return next(x["id"] for x in p.get(f"{at}/storage")["places"] if x["group"] == group)
    mina.post(f"{at}/storage/{place(mina)}/files/mkdir", {"path": "문서/2026"})
    sora.post(f"{at}/storage/{place(sora, 'atlas')}/files/mkdir", {"path": "표"})
    Path("/data/mina/문서/2026/계획.txt").write_text("봄: 측량\n여름: 정리\n")

    cal = "/calendar/api/v1"
    talk = next(t["id"] for t in mina.get(f"{cal}/tasks")["tasks"] if t["text"] == "발표 준비")
    mina.post(f"{cal}/links", {"a": f"task:{talk}", "b": f"note:{notes}/일/지도.md"})


def photos(bed, mina, sora):
    """Photo folders with a policy each: one made from the folders and measured, one of rules put together by hand and never
    measured, one as it came."""
    at = "/photos/api/v1/libraries"
    bed.python("import sys; sys.path.insert(0, sys.argv[1]); import scenes; from pathlib import Path; "
               "scenes.make(Path('/data/mina/사진')); scenes.make(Path('/project/atlas/답사 사진')); scenes.books(Path('/data/sora/책장'))", str(SCENES))

    def made(p, path, name, group=None):
        place = next(x["id"] for x in p.get(at)["places"] if x["group"] == group)
        lid = p.post(at, {"place": place, "path": path, "name": name})["id"]

        def read():
            lib = p.get(f"{at}/{lid}")
            return lib["photos"] and lib["read"] + lib["wrong"] >= lib["photos"] and not lib["working"]
        bed.until(read, f"{name}: read", 180)
        return lid

    first = made(mina, "사진", "우리 사진")
    mina.patch(f"{at}/{first}", {"policy": mina.post(f"{at}/{first}/fit")["policy"], "leave": ["화면"]})
    mina.post(f"{at}/{first}/try", {"policy": mina.get(f"{at}/{first}/policy")["policy"]})  # its page measures it, and what it said is kept
    some = mina.post(f"{at}/{first}/find", {"n": 3})["photos"]
    mina.post(f"{at}/{first}/move", {"moves": [{"id": some[0]["id"], "to": "새로 만든/폴더"}]})
    second = made(mina, "답사 사진", "답사", "atlas")
    mina.patch(f"{at}/{second}", {"policy": {"rules": [
        {"kind": "dated", "same": "day", "slack": "0:1", "how": "must"},
        {"kind": "put", "to": "모음/{yyyy}/{mm}", "if": {"of": [{"field": "camera", "op": "is", "value": "Pixel 9"}]}},
        {"kind": "near", "by": "look"}]}})
    made(sora, "책장", "책장")


def words_for_all(mina, jun, sora):
    at = "/board/api/v1"
    mina.post(f"{at}/notices", {"title": "금요일 저녁에 잠깐 멈춥니다", "body": "**20분**쯤입니다.", "pinned": True})
    mina.post(f"{at}/notices", {"title": "지난 공지", "body": "끝났습니다."})
    first = jun.post(f"{at}/reports", {"text": "달력에서 주를 넘기면 깜빡입니다", "at": "/calendar"})["id"]
    sora.post(f"{at}/reports", {"text": "사진이 옆으로 누워 있어요", "at": "/photos"})
    mina.patch(f"{at}/reports/{first}", {"state": "done"})


def blogs(mina, sora):
    at = "/blog/api/v1"
    mina.put(f"{at}/blog", {"name": "mina", "title": "미나의 공책", "about": "지도와 수학"})
    sora.put(f"{at}/blog", {"name": "소라", "title": "소라네"})
    post = mina.post(f"{at}/posts", {"title": "첫 글: 하나와 둘"})
    at_post = f"{at}/posts/{post['id']}"
    mina.put(f"{at_post}/files/plane.html", raw=b"<!doctype html><title>1</title><p>1</p>", kind="application/octet-stream")
    mina.put(at_post, {"body": "그림을 보면\n\n![판](plane.html)\n", "tags": ["수학"], "version": mina.get(at_post)["version"]})
    mina.post(f"{at_post}/publish")
    mina.put(at_post, {"body": "고치는 중\n", "version": mina.get(at_post)["version"]})  # changed after it was published: what is read stays
    sora.post(f"{at}/posts", {"title": "아직 쓰는 글"})


LABLOG = """
id = "lablog"
icon = "🧪"
tags = ["연구"]
module = "app.js"
storage = true

[ko]
title = "실험 일지"
description = "오늘 한 실험을 한 줄씩"

[en]
title = "Lab log"
"""


def kept_in_apps(mina, theo):
    apps = ["calendar", "todo", "photos", "vault", "blog", "board"]
    mina.put("/apps/site/api/store/prefs", {
        "theme": "dark", "apps": apps, "bar": apps[:3], "seen": apps, "guides": [f"{x}:1" for x in ("home", "site", *apps)], "homeCustomized": True,
        "home": [{"app": "calendar", "widget": "month", "at": {"4": [1, 1]}}, {"app": "todo", "widget": "tasks", "title": "할 것", "params": {"list": "mine"}}, {"app": "calendar", "widget": "today", "size": "2x1"}]})
    theo.put("/apps/site/api/store/prefs", {"lang": "en"})
    theo.put("/apps/wordgen/api/store/saved-sets", [{"name": "바다", "words": ["파도", "소금"]}])
    at = "/apps/site/api/v1"
    theo.post(f"{at}/offers", {"declaration": LABLOG, "note": "처음 내 봅니다"})
    theo.put(f"{at}/offers/lablog/files/app.js", raw=b"export default host => host.append('hello')", kind="application/octet-stream")
    theo.post(f"{at}/offers/lablog/hand-in")
    n = mina.get(f"{at}/offers/lablog")["versions"][0]["n"]
    mina.sign_in()  # what an administrator decides asks for the password just before
    mina.post(f"{at}/decisions/lablog", {"n": n, "take": True})


def models(mina, jun):
    """A person's model at work in the handbook: a topic, what the person said, what came of it, and a queue."""
    claude = Model(mina)
    said = claude.use("start")
    session = next(w.strip(".,:()`'\"") for w in said.split() if w.strip("(`'\"").startswith("S") and "-" in w)
    claude.use("pop", session=session, said="지도 연구를 정리하자")
    claude.use("entry_node", session=session, title="지도의 척도: 자리마다 다른 자", name="map-scale")
    claude.use("add", session=session, type="directive", text="자리마다 다른 자로 그린 지도에서도 거리를 견줄 수 있게 한다.", topic="map-scale", evidence="chat")
    claude.use("add", session=session, type="claim", text="자의 비는 자리의 함수 하나로 적힌다.", topic="map-scale", evidence="closure: its directive")
    claude.use("push", session=session, text="바닷가 표를 다시 재기", lane="user")
    claude.use("end", session=session)
    Model(jun).use("start")


def let(theo):
    """How far a person lets a model go in an app, where it is not as the site has it."""
    theo.put("/auth/api/v1/acting/wordgen", {"write": "yes"})
    theo.put("/auth/api/v1/acting/calendar", {"write": "no"})
