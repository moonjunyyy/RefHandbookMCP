"""Projects (portal/projects.py, /account/api/v1/projects): groups people make themselves — made by a
member, found and joined by policy, owned by one member who sets who may do what, archived or deleted —
over the fake directory the other tests use."""

import json
import re

from portal.directory import DirectoryError

from .test_account_api import api
from .test_app import env, login  # noqa: F401 — fixture

P = "/projects"


def create(c, s, name, **over):
    return api(c, s, "POST", P, {"name": name, "title": over.pop("title", name.title()), **over})


def test_a_member_makes_a_project_and_owns_it(env):
    s, d, k, ka, app, tmp = env
    c, _ = login(app, "alice", "alice-password-1")
    assert api(c, s, "GET", P).json() == {"projects": [], "may_create": True}
    r = create(c, s, "chain", description="사슬 이미지", join_policy="request")
    assert r.status_code == 201
    v = r.json()
    assert v["cn"] == "chain" and v["gid"] >= s.project_gid_min and v["members"] == ["alice"]
    assert v["owner"] == "alice" and v["role"] == "owner" and v["may"]["manage"] and not v["may"]["leave"]
    # the group is a POSIX group under the projects' OU, apart from the site's role groups
    assert d.projects["chain"]["members"] == {"alice"} and d.projects["chain"]["description"] == "사슬 이미지"
    assert "chain" not in api(c, s, "GET", "/me").json()["user"]["groups"]
    # a name a user or a group has, a reserved one, a bad one
    assert create(c, s, "moon").status_code == 502  # the directory refuses: a user has it
    assert create(c, s, "homes").status_code == 400 and create(c, s, "Chain").status_code == 400
    assert create(c, s, "chain").status_code == 400  # taken by this project
    assert api(c, s, "POST", P, {"name": "x2", "join_policy": "whatever"}).status_code == 400
    assert (tmp / "audit.log").read_text().count('"project_create"') == 1


def test_joining_by_policy(env):
    s, d, k, ka, app, _ = env
    a, _ = login(app, "alice", "alice-password-1")
    h, _ = login(app, "helen", "helen-password-1")
    create(a, s, "open-one", join_policy="open")
    create(a, s, "ask-one", join_policy="request")
    create(a, s, "link-one", join_policy="invite")
    create(a, s, "hidden", join_policy="open", listed=False)
    seen = [p["cn"] for p in api(h, s, "GET", P).json()["projects"]]
    assert seen == ["ask-one", "link-one", "open-one"]  # listed ones, by title; the hidden one not at all
    assert api(h, s, "GET", f"{P}/hidden").status_code == 403  # as absent: tells nothing
    # open: in at once
    v = api(h, s, "POST", f"{P}/open-one/join").json()
    assert v["member"] and v["role"] == "member" and d.projects["open-one"]["members"] == {"alice", "helen"}
    assert api(h, s, "POST", f"{P}/open-one/join").status_code == 400  # already in
    # request: waits for an owner; the owner sees it; approving adds
    v = api(h, s, "POST", f"{P}/ask-one/join", {"note": "같이 하고 싶어요"}).json()
    assert not v["member"] and v["requested"] and not v["may"]["join"]
    assert api(h, s, "POST", f"{P}/ask-one/join").status_code == 400  # asked already
    reqs = api(a, s, "GET", f"{P}/ask-one").json()["requests"]
    assert [r["uid"] for r in reqs] == ["helen"] and reqs[0]["note"] == "같이 하고 싶어요"
    assert "requests" not in api(h, s, "GET", f"{P}/ask-one").json()  # not for a non-owner
    v = api(a, s, "POST", f"{P}/ask-one/requests/{reqs[0]['id']}/approve").json()
    assert "helen" in v["members"] and api(a, s, "GET", f"{P}/ask-one").json()["requests"] == []
    assert api(a, s, "POST", f"{P}/ask-one/requests/{reqs[0]['id']}/approve").status_code == 403  # gone
    # a request taken back, and one rejected
    create(a, s, "ask-two", join_policy="request")
    api(h, s, "POST", f"{P}/ask-two/join")
    assert not api(h, s, "POST", f"{P}/ask-two/withdraw").json()["requested"]
    api(h, s, "POST", f"{P}/ask-two/join")
    rid = api(a, s, "GET", f"{P}/ask-two").json()["requests"][0]["id"]
    assert "helen" not in api(a, s, "POST", f"{P}/ask-two/requests/{rid}/reject").json()["members"]
    # invite: a link, used once, by whoever is signed in
    assert api(h, s, "POST", f"{P}/link-one/join").status_code == 403
    r = api(a, s, "POST", f"{P}/link-one/invites", {"note": "헬렌에게"})
    assert r.status_code == 201 and re.search(r"/projects/join/[\w-]+$", r.json()["link"])
    token = r.json()["link"].rsplit("/", 1)[1]
    assert [i["note"] for i in api(a, s, "GET", f"{P}/link-one").json()["invites"]] == ["헬렌에게"]
    assert api(h, s, "POST", f"{P}/join", {"token": token}).json()["member"]
    assert api(h, s, "POST", f"{P}/join", {"token": token}).status_code == 403  # used up
    r = api(a, s, "POST", f"{P}/link-one/invites", {"note": ""})
    token = r.json()["link"].rsplit("/", 1)[1]
    assert api(h, s, "POST", f"{P}/join", {"token": token}).status_code == 400  # already a member…
    assert len(api(a, s, "GET", f"{P}/link-one").json()["invites"]) == 1  # …so the link stays usable
    iid = api(a, s, "GET", f"{P}/link-one").json()["invites"][0]["id"]
    assert api(a, s, "POST", f"{P}/link-one/invites/{iid}/revoke").json() == {"revoked": True}
    assert api(h, s, "POST", f"{P}/join", {"token": token}).status_code == 403


def test_one_owner_members_and_the_hand_over(env):
    s, d, k, ka, app, _ = env
    a, _ = login(app, "alice", "alice-password-1")
    h, _ = login(app, "helen", "helen-password-1")
    create(a, s, "team", join_policy="invite")
    # one who is not in it manages nothing
    assert api(h, s, "PUT", f"{P}/team/members/helen", {}).status_code == 403
    assert api(h, s, "PATCH", f"{P}/team", {"title": "x"}).status_code == 403
    assert api(a, s, "PUT", f"{P}/team/members/nobody", {}).status_code == 403  # no such user
    v = api(a, s, "PUT", f"{P}/team/members/helen", {}).json()
    assert v["members"] == ["alice", "helen"] and v["owner"] == "alice"
    assert api(a, s, "PUT", f"{P}/team/members/helen", {}).status_code == 400  # already in
    # a member with the base alone manages nothing either
    assert api(h, s, "PATCH", f"{P}/team", {"title": "x"}).status_code == 403
    assert api(h, s, "PUT", f"{P}/team/members/moon", {}).status_code == 403
    # the owner cannot leave or be removed; the project is handed over, by the owner alone
    assert api(a, s, "POST", f"{P}/team/leave").status_code == 403
    assert api(a, s, "DELETE", f"{P}/team/members/alice").status_code == 403
    assert api(h, s, "POST", f"{P}/team/owner", {"uid": "helen"}).status_code == 403
    assert api(a, s, "POST", f"{P}/team/owner", {"uid": "alice"}).status_code == 400
    assert api(a, s, "POST", f"{P}/team/owner", {"uid": "moon"}).status_code == 400  # not a member
    v = api(a, s, "POST", f"{P}/team/owner", {"uid": "helen"}).json()
    assert v["owner"] == "helen" and v["role"] == "member" and not v["may"]["members"] and v["may"]["leave"]
    v = api(a, s, "POST", f"{P}/team/leave").json()
    assert not v["member"] and v["role"] == "none" and d.projects["team"]["members"] == {"helen"}
    assert "requests" not in api(a, s, "GET", f"{P}/team").json()  # listed, so still seen; not managed
    assert (env[5] / "audit.log").read_text().count('"project_owner_handover"') == 1


def test_permission_groups_the_base_and_the_published_file(tmp_path):
    from portal.config import Settings
    from portal.invites import InviteStore
    from portal.main import create_app
    from portal.projects import ProjectStore
    from portal.requests import RequestStore

    from .test_app import FakeDirectory, FakeKAdmin, FakeKerberos

    tmp = tmp_path
    s = Settings(session_secret="x" * 40, cookie_secure=False, audit_log=str(tmp / "audit.log"), kadmin_policy="",
                 projects_policy=str(tmp / "policy.json"))
    d, k = FakeDirectory(s), FakeKerberos()
    app = create_app(s, d, k, FakeKAdmin(k, d), RequestStore(str(tmp / "requests.db")),
                     invites=InviteStore(str(tmp / "invites.db")), projects=ProjectStore(str(tmp / "projects.db")))
    assert json.loads((tmp / "policy.json").read_text())["projects"] == {}  # written at start
    a, _ = login(app, "alice", "alice-password-1")
    h, _ = login(app, "helen", "helen-password-1")
    create(a, s, "lab", join_policy="open")
    api(h, s, "POST", f"{P}/lab/join", {})
    v = api(h, s, "GET", f"{P}/lab").json()
    assert v["rights"] == [] and not v["may"]["members"] and not v["may"]["grant"]  # the base: nothing of the catalogue
    assert [g["id"] for g in v["policy"]["groups"]] == ["admin"] and v["policy"]["base"] == []
    assert [x["app"] for x in v["catalogue"]] == ["project", "calendar", "tasks"]
    assert [c["name"] for c in v["common"]] == ["일정", "할 일", "노트"]  # what the apps do: every member's
    assert all(isinstance(w, str) and "," not in w for c in v["common"] for w in c["what"])  # a line each, not a sentence
    # the owner alone makes groups and sets the base; giving a group needs 'grant'
    assert api(h, s, "PUT", f"{P}/lab/roles/new", {"title": "x", "keys": []}).status_code == 403
    assert api(a, s, "PUT", f"{P}/lab/roles/new", {"title": "y", "keys": ["nope"]}).status_code == 400
    assert api(a, s, "PUT", f"{P}/lab/roles/new", {"title": "y", "keys": ["event.create"]}).status_code == 400  # the app's own, not a permission
    v = api(a, s, "PUT", f"{P}/lab/roles/new", {"title": "담당 정하기", "keys": ["task.assign", "event.assign"]}).json()
    rid = next(g["id"] for g in v["policy"]["groups"] if g["title"] == "담당 정하기")
    assert next(g for g in v["policy"]["groups"] if g["id"] == rid)["keys"] == ["event.assign", "task.assign"]
    assert api(h, s, "PUT", f"{P}/lab/members/helen/roles/{rid}", {}).status_code == 403
    assert api(a, s, "PUT", f"{P}/lab/members/alice/roles/{rid}", {}).status_code == 400  # the owner has it all
    v = api(a, s, "PUT", f"{P}/lab/members/helen/roles/{rid}", {}).json()
    assert v["policy"]["grants"] == {"helen": [rid]}
    v = api(h, s, "GET", f"{P}/lab").json()
    assert v["rights"] == ["event.assign", "task.assign"]
    assert api(h, s, "PATCH", f"{P}/lab", {"title": "Lab"}).status_code == 403  # not in that group
    # 관리자: the whole catalogue — settings and members; still not the owner's acts
    api(a, s, "PUT", f"{P}/lab/members/helen/roles/admin", {})
    assert api(h, s, "PATCH", f"{P}/lab", {"title": "Lab"}).status_code == 200
    assert api(h, s, "PUT", f"{P}/lab/base", {"keys": []}).status_code == 403
    assert api(h, s, "PUT", f"{P}/lab/roles/{rid}", {"title": "z", "keys": []}).status_code == 403
    assert api(h, s, "DELETE", f"{P}/lab?confirm=lab").status_code == 403
    assert api(h, s, "POST", f"{P}/lab/owner", {"uid": "helen"}).status_code == 403
    api(a, s, "PUT", f"{P}/lab/base", {"keys": ["task.assign"]})
    # the file the calendar service reads says the same, readable by it
    e = json.loads((tmp / "policy.json").read_text())["projects"]["lab"]
    assert e["owner"] == "alice" and e["base"] == ["task.assign"] and e["grants"] == {"helen": [rid, "admin"]}
    assert e["groups"][rid]["title"] == "담당 정하기" and (tmp / "policy.json").stat().st_mode & 0o777 == 0o644
    # 관리자 stays; a deleted group leaves its members; a member who goes takes no group along
    assert api(a, s, "DELETE", f"{P}/lab/roles/admin").status_code == 400
    assert api(a, s, "DELETE", f"{P}/lab/roles/{rid}").json()["policy"]["grants"] == {"helen": ["admin"]}
    api(a, s, "DELETE", f"{P}/lab/members/helen")
    assert "helen" not in json.loads((tmp / "policy.json").read_text())["projects"]["lab"]["grants"]


def test_several_owners_become_one(tmp_path):
    from portal.projects import ProjectStore

    db = str(tmp_path / "p.db")
    st = ProjectStore(db)
    st.add("old", "Old", "", "request", True, "helen")
    st.db.execute("INSERT INTO owners VALUES ('old', 'alice')")
    st.db.execute("INSERT INTO owners VALUES ('old', 'bob')")
    st.db.execute("PRAGMA user_version = 0")  # the record before permissions: it had no number (portal/stores.py)
    st = ProjectStore(db)
    assert st.get("old").owners == ["helen"] and st.grants("old") == {"alice": ["admin"], "bob": ["admin"]}
    st.db.execute("DELETE FROM owners")
    st.db.execute("INSERT INTO owners VALUES ('old', 'zed')")
    st.db.execute("INSERT INTO owners VALUES ('old', 'carl')")
    st.db.execute("PRAGMA user_version = 0")
    st = ProjectStore(db)  # its maker no longer an owner: the first by name
    assert st.get("old").owners == ["carl"] and "admin" in st.grants("old")["zed"]


def test_the_rights_a_service_reads():
    from portal import permissions as pm

    # the catalogue is the project unit's own features; what the apps do is not in it
    assert pm.KEYS == ("members", "settings", "grant", "event.assign", "task.assign")
    assert pm.rights(None, "x", True) == set()  # the base: nothing of the catalogue unless the owner gives it
    assert pm.rights({"owner": "x"}, "x", False) == set()
    assert pm.rights({"owner": "x"}, "x", True) >= set(pm.KEYS) | set(pm.OWNER_ACTS)
    # keys a project kept from before (event.create, event.edit …) grant nothing and break nothing
    e = {"owner": "o", "base": ["task.assign", "nope", "event.create"], "groups": {"g": {"keys": ["event.assign", "event.edit"]}},
         "grants": {"m": ["g", "gone"]}}
    assert pm.rights(e, "m", True) == {"task.assign", "event.assign"} and pm.rights(e, "n", True) == {"task.assign"}


def test_settings_archiving_and_the_admin(env):
    s, d, k, ka, app, _ = env
    a, _ = login(app, "alice", "alice-password-1")
    m, _ = login(app, "moon", "moon-password-1")
    h, _ = login(app, "helen", "helen-password-1")
    create(a, s, "paper", join_policy="open", description="first")
    v = api(a, s, "PATCH", f"{P}/paper", {"title": "The Paper", "description": "second", "listed": False}).json()
    assert v["title"] == "The Paper" and d.projects["paper"]["description"] == "second" and not v["listed"]
    assert api(a, s, "PATCH", f"{P}/paper", {}).status_code == 400
    # the admin manages every project without being in any
    v = api(m, s, "GET", f"{P}/paper").json()
    assert v["role"] == "admin" and not v["member"] and v["may"]["manage"] and "requests" in v
    assert [p["cn"] for p in api(m, s, "GET", P).json()["projects"]] == ["paper"]  # unlisted, still seen
    assert api(h, s, "GET", P).json()["projects"] == []
    # archived: no changes, no joining; members and admins still see it; restored: as before
    v = api(m, s, "POST", f"{P}/paper/archive").json()
    assert v["archived"] and v["may"]["restore"] and not v["may"]["archive"]
    assert api(a, s, "PATCH", f"{P}/paper", {"title": "x"}).status_code == 403
    assert api(h, s, "POST", f"{P}/paper/join").status_code == 403
    assert api(a, s, "POST", f"{P}/paper/archive").status_code == 403
    assert d.projects["paper"]["members"] == {"alice"}  # the group stays
    assert api(a, s, "GET", f"{P}/paper").json()["archived"]
    assert api(a, s, "POST", f"{P}/paper/restore").json()["archived"] is None
    assert api(a, s, "POST", f"{P}/paper/restore").status_code == 400


def test_an_owner_deletes_a_project_after_typing_its_name(env):
    s, d, k, ka, app, tmp = env
    a, _ = login(app, "alice", "alice-password-1")
    h, _ = login(app, "helen", "helen-password-1")
    gid = create(a, s, "gone", join_policy="open").json()["gid"]
    api(h, s, "POST", f"{P}/gone/join")
    assert api(h, s, "DELETE", f"{P}/gone?confirm=gone").status_code == 403  # a member, not an owner
    assert api(a, s, "DELETE", f"{P}/gone?confirm=gon").status_code == 400  # the name, typed again
    assert api(a, s, "DELETE", f"{P}/gone?confirm=gone").json() == {"deleted": "gone"}
    assert "gone" not in d.projects and api(a, s, "GET", f"{P}/gone").status_code == 403
    assert api(h, s, "GET", P).json()["projects"] == []
    assert '"project_delete"' in (tmp / "audit.log").read_text()
    # the name is free again, the gid is not: files left with it stay with no one
    assert create(a, s, "gone").json()["gid"] == gid + 1
    # an archived project can be deleted too, and the admin may delete any
    create(a, s, "old")
    api(a, s, "POST", f"{P}/old/archive")
    m, _ = login(app, "moon", "moon-password-1")
    assert api(m, s, "DELETE", f"{P}/old?confirm=old").json() == {"deleted": "old"}


def test_only_admins_make_projects_when_the_site_says_so(tmp_path):
    from dataclasses import replace

    from portal.config import Settings
    from portal.invites import InviteStore
    from portal.main import create_app
    from portal.projects import ProjectStore
    from portal.requests import RequestStore

    from .test_app import FakeDirectory, FakeKAdmin, FakeKerberos

    s = Settings(session_secret="x" * 40, cookie_secure=False, audit_log=str(tmp_path / "audit.log"),
                 kadmin_policy="", project_create="admin")
    d, k = FakeDirectory(s), FakeKerberos()
    stores = {"requests": RequestStore(":memory:"), "invites": InviteStore(":memory:")}
    app = create_app(s, d, k, FakeKAdmin(k, d), projects=ProjectStore(":memory:"), **stores)
    a, _ = login(app, "alice", "alice-password-1")
    assert api(a, s, "GET", P).json()["may_create"] is False
    assert create(a, s, "no").status_code == 403
    m, _ = login(app, "moon", "moon-password-1")
    assert create(m, s, "yes").status_code == 201
    # a site that does not have projects at all answers nothing for them
    off = create_app(replace(s, projects_enabled=False), d, k, FakeKAdmin(k, d), **stores)
    m, _ = login(off, "moon", "moon-password-1")
    assert api(m, s, "GET", P).status_code == 404


def test_a_group_under_the_ou_that_the_portal_did_not_make_is_not_a_project(env):
    s, d, k, ka, app, _ = env
    d.projects["stray"] = {"gid": 30999, "members": {"alice"}, "description": ""}
    a, _ = login(app, "alice", "alice-password-1")
    assert api(a, s, "GET", P).json()["projects"] == [] and api(a, s, "GET", f"{P}/stray").status_code == 403


def test_the_directory_refusing_is_a_reference_and_leaves_no_half_project(env):
    s, d, k, ka, app, _ = env
    a, _ = login(app, "alice", "alice-password-1")
    d.fail_projects = DirectoryError("no such object: ou=Projects")
    r = create(a, s, "half")
    assert r.status_code == 502 and "reference" in r.json()["error"]["message"]
    d.fail_projects = None
    assert api(a, s, "GET", P).json()["projects"] == []
    assert create(a, s, "half").status_code == 201  # the name is free: nothing was kept


def test_a_projects_storage_shows_to_its_members_and_root_is_asked_for_it(tmp_path):
    from portal.config import Settings
    from portal.invites import InviteStore
    from portal.main import create_app
    from portal.projects import ProjectStore
    from portal.requests import RequestStore

    from .test_app import FakeDirectory, FakeKAdmin, FakeKerberos

    asked = tmp_path / "provision-requests"
    s = Settings(session_secret="x" * 40, cookie_secure=False, audit_log=str(tmp_path / "audit.log"), kadmin_policy="",
                 projects_root=str(tmp_path / "project"), provision_requests=str(asked))
    d, k = FakeDirectory(s), FakeKerberos()
    app = create_app(s, d, k, FakeKAdmin(k, d), projects=ProjectStore(":memory:"), requests=RequestStore(":memory:"),
                     invites=InviteStore(":memory:"))
    a, _ = login(app, "alice", "alice-password-1")
    h, _ = login(app, "helen", "helen-password-1")
    v = create(a, s, "chain").json()
    assert v["storage"] == str(tmp_path / "project" / "chain") and v["storage_ready"] is False
    assert float(asked.read_text()) > 0  # root makes the root and the share now (portal/provision.py)
    (tmp_path / "project" / "chain").mkdir(parents=True)
    assert api(a, s, "GET", f"{P}/chain").json()["storage_ready"] is True
    seen = api(h, s, "GET", f"{P}/chain").json()  # listed, and she is no member: the path is not hers to see
    assert seen["storage"] is None and seen["storage_ready"] is False
    for step in ("archive", "restore"):  # the share is withdrawn and given back
        asked.unlink()
        assert api(a, s, "POST", f"{P}/chain/{step}").status_code == 200 and asked.exists()
    asked.unlink()
    assert api(a, s, "DELETE", f"{P}/chain?confirm=chain").status_code == 200 and asked.exists()
    # a site that keeps no storage for projects says none
    off = create_app(Settings(session_secret="x" * 40, cookie_secure=False, audit_log=str(tmp_path / "audit.log"), kadmin_policy="",
                              projects_root="", provision_requests=str(asked)), d, k, FakeKAdmin(k, d),
                     projects=ProjectStore(":memory:"), requests=RequestStore(":memory:"), invites=InviteStore(":memory:"))
    a2, _ = login(off, "alice", "alice-password-1")
    assert create(a2, s, "quiet").json()["storage"] is None


def test_the_services_read_the_published_file(tmp_path):
    from portal import permissions as pm

    path = tmp_path / "policy.json"
    policy = pm.Policy(str(path))
    # no file yet (or none named): every member holds the base, no one more
    assert policy.rights("lab", "bob", True) == set(pm.DEFAULT_BASE) and pm.Policy("").rights("lab", "bob", True) == set(pm.DEFAULT_BASE)
    assert policy.rights("lab", "bob", False) == set()
    pm.publish(str(path), {"lab": {"owner": "alice", "base": [], "groups": {"g": {"title": "t", "keys": ["task.assign"]}}, "grants": {"bob": ["g"]}}})
    assert policy.rights("lab", "bob", True) == {"task.assign"} and policy.rights("lab", "alice", True) >= set(pm.KEYS)
    assert policy.rights("other", "bob", True) == set(pm.DEFAULT_BASE)  # a project the file does not describe yet
    pm.publish(str(path), {"lab": {"owner": "alice", "base": ["event.assign"], "groups": {}, "grants": {}}})
    assert policy.rights("lab", "bob", True) == {"event.assign"}  # read again when it changes
    path.write_text("not json")
    assert policy.rights("lab", "bob", True) == set(pm.DEFAULT_BASE)  # unreadable: the base
