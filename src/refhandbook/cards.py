"""The cards that come with the server (the folder `cards`): what to do in a situation every store meets.

A card file is short and has one shape:

    # <title>
    WHEN: <the situation, one line>          the card's condition
    KEYS: <cue>; <cue>; …                    what lookup finds it by
    GOAL: <what following it achieves>       optional
    TAGS: signal                             optional; start lists a signal card under SIGNALS, a skill card under CAN
    KIND: reference                          optional; a reference card's text follows the blank line as it is
    SOURCE: <where what it says comes from>  optional; shown as the procedure's last note

    * <what to do at once, before reading on>
    1. <a step>
    2. IF <a condition>: <what follows> >> sys-<card>     a branch: taken, it queues that card (ack branch=2)
    ! <a caution, placed before the step it concerns>

A card is loaded as `sys-<file name>`. The files are the cards' only source: a saved copy is replaced when
the files change, a card whose file is gone is removed, and the cues a user added to one are kept.
What a card may hold is checked when it is loaded (LIMITS): a card that outgrows them is split, not excused."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from .store import Handbook, decomposition

PREFIX = "sys-"
MAX_CARD = 1600   # characters of a card file
MAX_STEPS = 7     # numbered steps of a procedure
MAX_LINE = 280    # one step, caution or immediate item
HEAD = re.compile(r"^(WHEN|KEYS|GOAL|TAGS|KIND|SOURCE):\s*(.*)$")
STEP = re.compile(r"^(\d+)\.\s+(.*)$")
BRANCH = re.compile(r"^IF\s+(.+?):\s*(.*?)(?:\s+>>\s*(\S+))?$")  # IF <when>: <text> >> <card>
GOTO = re.compile(r"^(.*?)\s+>>\s*(\S+)$")  # <text> >> <card>


def step(text: str) -> dict[str, Any]:
    """A step line as an item: a branch (IF …: … >> card) carries its condition and the card it sends to."""
    if m := BRANCH.match(text):
        item: dict[str, Any] = {"when": m.group(1).strip(), "text": m.group(2).strip()}
        if m.group(3):
            item["goto"] = m.group(3)
        return item
    if m := GOTO.match(text):
        return {"text": m.group(1).strip(), "goto": m.group(2)}
    return {"text": text}


class CardError(ValueError):
    """A card file that is not a card: the server does not start with it."""


def parse(name: str, text: str) -> dict[str, Any]:
    lines = text.rstrip().splitlines()
    if not lines or not lines[0].startswith("# "):
        raise CardError(f"{name}: the first line is '# <title>'")
    head: dict[str, str] = {}
    at = 1
    while at < len(lines) and (m := HEAD.match(lines[at])):
        head[m.group(1)] = m.group(2).strip()
        at += 1
    if not head.get("WHEN") or not head.get("KEYS"):
        raise CardError(f"{name}: WHEN and KEYS are required")
    kind = head.get("KIND", "checklist")
    rest = lines[at:]
    items: list[dict[str, Any]] = []
    body = ""
    if kind == "reference":
        body = "\n".join(rest).strip()
    else:
        for line in rest:
            if not line.strip():
                continue
            if line.startswith("* "):
                items.append({"text": line[2:].strip(), "phase": "memory"})
            elif line.startswith("! "):
                items.append({"text": line[2:].strip(), "kind": "caution"})
            elif m := STEP.match(line):
                items.append(step(m.group(2).strip()))
            elif items and line.startswith(" "):
                items[-1]["text"] += " " + line.strip()
            else:
                raise CardError(f"{name}: a procedure's lines begin with '* ', 'N. ' or '! ': {line[:40]!r}")
        if head.get("SOURCE"):
            items.append({"text": f"Source: {head['SOURCE']}", "kind": "note"})
    entry = {"id": PREFIX + name.lower(), "title": lines[0][2:].strip(), "kind": kind, "condition": head["WHEN"],
             "objective": head.get("GOAL", ""), "body": body, "items": items,
             "triggers": [k.strip() for k in head["KEYS"].split(";") if k.strip()],
             "tags": ["system"] + head.get("TAGS", "").split()}
    problems = limits(entry, text)
    if problems:
        raise CardError(f"{name}: " + "; ".join(problems))
    return entry


def limits(entry: dict[str, Any], text: str) -> list[str]:
    """What keeps a card file from being a card; [] when it is one."""
    out = []
    if len(text) > MAX_CARD:
        out.append(f"{len(text)} characters (at most {MAX_CARD})")
    steps = [i for i in entry["items"] if i.get("phase") != "memory" and i.get("kind", "step") == "step"]
    if len(steps) > MAX_STEPS:
        out.append(f"{len(steps)} steps (at most {MAX_STEPS})")
    out += [f"a line of {len(i['text'])} characters (at most {MAX_LINE})" for i in entry["items"] if len(i["text"]) > MAX_LINE]
    if entry["kind"] != "reference" and not steps:
        out.append("a procedure has steps")
    shaped = {**entry, "items": [{"kind": "step", "phase": "action", "ends": False, "goto": None, **i} for i in entry["items"]]}
    return out + [f"more than one topic: {p}" for p in decomposition(shaped)]


def load() -> tuple[str, list[dict[str, Any]]]:
    """(digest of the files, the cards they hold)."""
    from importlib import resources

    folder = resources.files("refhandbook").joinpath("cards")
    texts = {f.name[:-3]: f.read_text() for f in sorted(folder.iterdir(), key=lambda f: f.name)
             if f.name.endswith(".md") and not f.name.startswith("._")}  # (._ : macOS resource forks on a share)
    digest = hashlib.sha1("\0".join(f"{k}\n{v}" for k, v in texts.items()).encode()).hexdigest()
    return digest, [parse(name, text) for name, text in texts.items()]


def _user_cues(hb: Handbook, store: Any, e: dict[str, Any]) -> list[str]:
    """The cues a user added to a loaded card: what the stored card has beyond the cues the file gave it at
    the last load and beyond what the file says now. They survive the reload."""
    if not hb.exists(e["id"]):
        return []
    row = store.meta(f"cues:{e['id']}")
    if row is None:
        return []
    filed = set(json.loads(row)) | set(e["triggers"])
    return [c for c in hb.get_entry(e["id"])["triggers"] if c not in filed]


def ensure(hb: Handbook, store: Any) -> str:
    """Bring the store's sys- cards to the files (runtime.attach): load them when the files changed, remove a
    card whose file is gone, and remove the cards of the research pages (rs-*), which no file holds any more."""
    digest, entries = load()
    ids = [e["id"] for e in entries]
    old = hb._column("SELECT id FROM entries WHERE id LIKE 'rs-%'")
    if store.meta("cards") == digest and not old and all(hb.exists(i) for i in ids):
        return "cards up to date"
    before = json.loads(store.meta("cards:ids") or "[]")
    with hb.quiet():  # one change notification for the whole reload
        for i in old:
            hb.delete_entry(i)
        for e in entries:
            hb.save_entry(**{k: e[k] for k in ("id", "title", "kind", "condition", "objective", "body", "tags", "items")},
                          triggers=e["triggers"] + _user_cues(hb, store, e))
        for i in before:
            if i not in ids and hb.exists(i):
                hb.delete_entry(i)
    with store.g.tx():
        store.set_meta("cards", digest)
        store.set_meta("cards:ids", json.dumps(ids))
        for e in entries:
            store.set_meta(f"cues:{e['id']}", json.dumps(e["triggers"]))
    return f"loaded {len(ids)} cards" + (f", removed {len(old)} research cards" if old else "")
