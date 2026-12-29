"""Who uses the site, come the ways one can: made by an administrator, by an invitation, by asking; and the projects they are in."""

ACCOUNT = "/account/api/v1"
SHELL = {"loginShell": "/bin/bash"}


def day(bed):
    mina = bed.person("mina").sign_in()

    # by the administrator, with something to sign in with once
    made = mina.post(f"{ACCOUNT}/users", {"uid": "jun", "name": "오준", "mail": "jun@example.org", **SHELL})
    jun = bed.arrived("jun", made["password"])
    # by an invitation; one more is out, and one was taken back
    bed.person("sora").join(mina.post(f"{ACCOUNT}/invites", {"note": "소라에게"})["link"], "윤소라", "sora@example.org")
    sora = bed.arrived("sora").sign_in()
    mina.post(f"{ACCOUNT}/invites", {"note": "아직 안 온 사람"})
    wrong = mina.post(f"{ACCOUNT}/invites", {"note": "잘못 만듦"})["invite"]["id"]
    mina.post(f"{ACCOUNT}/invites/{wrong}/revoke")
    # by asking: two let in, one refused, one still waiting
    for uid, name, why in (("theo", "테오", "공동 연구"), ("hana", "", "학기 동안만"), ("spam", "", "광고"), ("yuna", "이유나", "다음 달부터")):
        bed.person(uid).submit("/account/request", "/account/request", {"uid": uid, "purpose": why, "name": name, "mail": "", "consent": "1"})
    asked = {r["uid"]: r["id"] for r in mina.get(f"{ACCOUNT}/requests")}
    theo, hana = (bed.arrived(uid, mina.post(f"{ACCOUNT}/requests/{asked[uid]}/approve", SHELL)["password"]) for uid in ("theo", "hana"))
    mina.post(f"{ACCOUNT}/requests/{asked['spam']}/reject")
    mina.put(f"{ACCOUNT}/users/jun/groups/helpdesk")
    jun.patch(f"{ACCOUNT}/me", {"displayName": "오준 (데스크)", "mail": "jun@example.org", **SHELL})

    # the projects: one that is asked to be in, one by invitation, one put away
    at = f"{ACCOUNT}/projects"
    mina.post(at, {"name": "atlas", "title": "지도 연구", "description": "함께 그리는 지도", "join_policy": "request", "listed": True})
    jun.post(f"{at}/atlas/join", {"note": "측량을 맡을게요"})
    sora.post(f"{at}/atlas/join", {"note": ""})
    for r in mina.get(f"{at}/atlas")["requests"]:
        mina.post(f"{at}/atlas/requests/{r['id']}/approve")
    hana.post(f"{at}/atlas/join", {"note": "아직 답이 없음"})
    said = mina.put(f"{at}/atlas/roles/new", {"title": "일정 맡은이", "keys": ["event.assign", "task.assign"]})
    role = next(r["id"] for r in said["policy"]["groups"] if r["title"] == "일정 맡은이")
    mina.put(f"{at}/atlas/members/jun/roles/{role}")
    sora.post(at, {"name": "garden", "title": "텃밭", "description": "", "join_policy": "invite", "listed": False})
    link = sora.post(f"{at}/garden/invites", {"note": "테오"})["link"]
    theo.post(f"{at}/join", {"token": link.rpartition("/")[2].rpartition("=")[2]})
    sora.post(f"{at}/garden/invites", {"note": "아직 안 쓴 것"})
    theo.post(at, {"name": "oldlab", "title": "옛 실험실", "description": "끝난 일", "join_policy": "open", "listed": True})
    theo.post(f"{at}/oldlab/archive")

    mina.patch(f"{ACCOUNT}/users/hana", {"enabled": False})  # who has left: the account is shut, what was theirs stands
