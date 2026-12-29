"""0.23.0: a person's model is let into their notes, asks before it writes, and is answered."""

import re

from person import Model


def day(bed):
    mina = bed.person("mina").sign_in()
    asked(mina)


def asked(mina):
    claude = Model(mina)
    note = re.search(r"note:\S+집\.md", claude.use("app_read", what="note"))[0]
    rev = re.search(r'"?rev"?[:=\s]+"?([0-9a-f]{8,})', claude.use("app_read", what=note))[1]
    waits = [re.search(r"act:\w+", claude.use("app_write", **said))[0] for said in (
        {"what": note, "rev": rev, "value": {"append": "- 겨울에 다시"}, "why": "어제 한 말"},
        {"what": "note", "value": {"path": "일/옮길 것.md", "vault": note[5:].split("/")[0], "text": "# 옮길 것\n\n[[표]]\n"}, "why": "정리"},
        {"what": "task", "value": {"text": "표 옮겨 적기"}, "why": "회의에서 정한 일"})]
    at = "/approvals/api/v1"
    mina.sign_in()  # what lets a model write asks for the password just before
    mina.post(f"{at}/acts/{waits[0]}", {"decision": "approve"})
    mina.post(f"{at}/acts/{waits[1]}", {"decision": "reject"})
    assert "겨울에 다시" in claude.use("app_read", what=note)
