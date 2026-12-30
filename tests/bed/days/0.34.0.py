"""0.34.0: the mail. What is to be received, said in phrases; a mailbox and what came of it, one of them read here; what a model may read
of it, turned off. There is no mail server the bed may reach (docs/bed.md), so the mailbox and its messages are written by that
release's own store, as its reader would have; the mailbox rests, and its password was made with a key nobody has."""

MADE = """
import sys, time
from portal import mail, mailtext
b = mail.Box("b0b0b0b0b0", "mina", "mina@mail.example", "imap.mail.example", 993, "mina", b"", ["INBOX", "모임"], "2026-06-01", paused=True, created=time.time())
b.secret = mail.Seal("a key that nobody keeps, made for this one day").shut(b, "abcd efgh")
s = mail.Store(sys.argv[1])
s.put_box(b)
s.put_way(b.id, "INBOX", mail.Way(1700000000, s.rules("mina")[1], 41, 1, time.time()))
head = lambda subject, who, key: mailtext.Head(subject, who, [("강미나", "mina@mail.example")], 1782000000.0, key)
s.put_mails(b, "INBOX", s.rules("mina")[1], [
    mail.Found(12, head("답사 날짜를 정합시다", ("이준", "jun@mail.example"), "<1@mail.example>"), [mailtext.Part("2", "application/pdf", 91234, "base64", "", "지도.pdf", "", True)], "", 1782000000.0, 95000, True, False, {"trip": True}, "토요일 오전이면 좋겠습니다.", "<p>토요일 오전이면 좋겠습니다.</p>"),
    mail.Found(41, head("", ("", "list@mail.example"), ""), [], "no id of its own", 1783000000.0, 800, False, True, {"trip": True, "bills": True}, "답사 비용 청구서", "")])
s.opened("mina", s.received("mina")[-1]["id"])
"""


def day(bed):
    mina, sora = bed.person("mina").sign_in(), bed.person("sora").sign_in()
    at, prefs = "/mail/api/v1", "/apps/site/api/store/prefs"
    mina.put(f"{at}/rules", {"rules": [
        {"id": "trip", "name": "답사", "if": {"any": True, "of": [{"field": "any", "op": "some", "value": "답사\n현장"}]}},
        {"id": "bills", "name": "", "if": {"any": False, "of": [{"field": "subject", "op": "some", "value": "청구서"}, {"field": "from", "op": "none", "value": "광고"}]}}]})
    sora.put(f"{at}/rules", {"rules": [{"id": "news", "name": "소식", "if": {"any": False, "of": [{"field": "subject", "op": "re", "value": "^\\[소식\\]"}]}}]})
    bed.python(MADE, f"/var/lib/{bed.name}-mail/mail.db")

    had = mina.get(prefs)
    mina.put(prefs, {**had, "apps": [*had["apps"], "mail"]})  # their bar was chosen before it: it stands under '⋯'
    sora.put(prefs, {"apps": ["mail", "calendar", "photos"], "bar": ["mail", "photos"]})
    mina.put("/auth/api/v1/acting/mail", {"read": "no"})
