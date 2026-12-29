"""The tests run as the m00nny site (the realm the fakes use); every other fact derives from it."""
import os
import shutil
import tempfile
from pathlib import Path

os.environ.setdefault("PORTAL_REALM", "M00NNY.KR")

# The repository's site file and look, copied apart: a host's deploy/site.local.toml must not change the tests. An app that
# lives in a repository of its own has a stand-in for its declaration here, so the tests ask for no other repository.
REPO = Path(__file__).resolve().parents[2]
SITE = Path(tempfile.mkdtemp(prefix="site-")) / "site.toml"
for name in ("site.toml", "look.toml"):
    shutil.copy(REPO / "deploy" / name, SITE.with_name(name))
SITE.with_name("apps").mkdir()
SITE.with_name("apps").joinpath("eq-sandbox.toml").write_text("""
id = "eq-sandbox"
icon = "🧮"
tags = ["연구", "도구"]
storage = true
module = "app.js"
build = "dist"
widgets = "widget.js"
open = true
opens = { "board.json" = "?from={file}" }
[widget]
boards = { size = "1x1" }
[ko]
title = "수학 샌드박스"
description = "식의 꼴을 손으로 바꾸는 작업판"
about = "식의 부분을 끌어 옮깁니다. 작업판은 계정에 남습니다."
[ko.widget]
boards = { title = "최근 작업판", description = "최근에 연 작업판으로 바로" }
[en]
title = "Math Sandbox"
description = "Reshape equations by hand"
about = "Drag parts of an expression. Boards stay with your account."
[en.widget]
boards = { title = "Recent boards", description = "Straight to the boards you opened last" }
""")
