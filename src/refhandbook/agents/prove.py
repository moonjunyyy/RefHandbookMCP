"""One Lean file, checked for a page of the site.

An app of the site holds a statement and what should prove it, written as one Lean file; whether it holds is for Lean to
say. The person's development container has Lean when a layer brings it (`/opt/<layer>/LEAN_BIN` names the program,
`LEAN_PATH` beside it the library), so the file is checked there, as a job of theirs — apart: with its own empty /work,
none of the folders the container mounts, and no way out (workspace.Runner._spec), since a Lean file runs what it says.

The answer is a report, the same as the one `scripts/lean-check.sh` of the equations writes by hand: the first line says
which file was checked (its sha256) and how Lean ended, then the lines that refuse something. The page reads it against
the file it sent, so a report of another file proves nothing.
"""

from __future__ import annotations

import base64
import hashlib
import re
from typing import Any

from portal.i18n import t

from .workspace import JOB_STATES, Workspace, WorkspaceError

MAX_TEXT = 256 << 10  # bytes of the file
TIMEOUT = 120.0  # seconds Lean may take (Mathlib read from a cold disk is about seven)
WAIT = 150.0  # seconds the page waits, the queue before it among them
STEP = 0.3  # seconds between two looks at the job
ENDED = tuple(s for s, classes in JOB_STATES.items() if "finished" in classes)
NO_LEAN = 97  # what the command ends with where the container has none
FILE = "ask.lean"
# a line that refuses: an error (Lean 4.26 on names its kind: `error(lean.unknownIdentifier):`), or a proof left open
_REFUSES = re.compile(r"^[^\s:]*\.lean:\d+:\d+: (?:error(?:\([^)]*\))?:|warning: declaration uses\b.*\bsorry\b)")

COMMAND = """# Lean: one file, asked by a page of the site
base64 -d > {file} <<'EOF'
{data}
EOF
bin=$(cat /opt/*/LEAN_BIN 2>/dev/null | head -n 1)
if [ -n "$bin" ]; then LEAN_PATH=$(cat /opt/*/LEAN_PATH 2>/dev/null | head -n 1); export LEAN_PATH
else bin=$(command -v lean) || exit {none}; fi
"$bin" {file}
"""


def ask(ws: Workspace, text: str) -> str:
    """Queue the check of one file in the person's usual container, apart from their files. → the job."""
    raw = text.encode()
    if not text.strip():
        raise WorkspaceError("text: the Lean file")
    if len(raw) > MAX_TEXT:
        raise WorkspaceError(f"text: at most {MAX_TEXT} bytes")
    data = base64.encodebytes(raw).decode().strip()
    jid = ws.submit_command(COMMAND.format(file=FILE, data=data, none=NO_LEAN), actor="user", timeout=TIMEOUT,
                            apart=True, asks=hashlib.sha256(raw).hexdigest())
    ws.kick()
    return jid


def report(ws: Workspace, j: dict[str, Any]) -> str:
    """What Lean said of the file a job checked. Raises when it said nothing: no Lean there, or it was stopped."""
    a = j["attrs"]
    code = a.get("exit")
    if code == NO_LEAN:
        raise WorkspaceError(t("개발 컨테이너에 Lean 이 없습니다 — Lean 이 든 레이어를 올리면 여기서 검사합니다"))
    if a.get("error") or a.get("cancelled") or code not in (0, 1):  # 1: Lean refused something, and says what
        raise WorkspaceError(t("Lean 이 끝까지 돌지 못했습니다 ({why})", why=a.get("error") or f"exit {code}"))
    refused = [line for line in ws.output(j).splitlines() if _REFUSES.match(line)]
    if code and not refused:  # refused without a line that says where: said as of the file, never left out
        refused = [f"{FILE}:1:0: error: Lean ended with {code} and named no line"]
    return "\n".join([f"# checked {a['asks']} exit={code}", *refused]) + "\n"
