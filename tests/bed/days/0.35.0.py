"""0.35.0: the apps' bar put in order by hand; and the to-dos as a week leaves them, which from 0.36.0 on say when they were begun and
what days they had before: being done, put off twice, finished, one that repeats, one with time taken for it on the calendar, a
project's."""


def day(bed):
    mina, jun = bed.person("mina").sign_in(), bed.person("jun").sign_in()
    prefs = "/apps/site/api/store/prefs"
    had = mina.get(prefs)
    mina.put(prefs, {**had, "bar": [a for a in ("todo", "calendar", "photos") if a in had["apps"]]})

    at = "/calendar/api/v1/tasks"
    wrote = lambda who, text, **v: who.post(at, {"text": text, **v})["id"]  # noqa: E731
    change = lambda who, one, **v: who.patch(f"{at}/{one}", {"today": "2026-12-30", **v})  # noqa: E731
    doing = wrote(mina, "학회 초록", day="2026-12-26", due="2027-01-05", est=240)
    change(mina, doing, state="doing")
    mina.post(f"{at}/{doing}/block", {"start": "2026-12-29T05:00:00Z", "end": "2026-12-29T07:00:00Z"})
    off = wrote(mina, "책상 정리", day="2026-12-27", due="2026-12-28")
    for d in ("2026-12-29", "2027-01-02"):
        change(mina, off, day=d, due=d)
    change(mina, wrote(mina, "전기요금", due="2026-12-28"), done=True)
    change(mina, wrote(mina, "약 먹기", day="2026-12-30", rrule="FREQ=DAILY"), done=True)
    theirs = wrote(jun, "측량 도구 점검", group="atlas", due="2026-12-29")
    change(jun, theirs, state="doing")
