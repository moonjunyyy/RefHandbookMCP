"""Regular expressions a person wrote, held to texts in a process of its own (portal/blockflow.py, docs/blocks.md).

    {"patterns": […], "texts": [[which, text], …], "every": false, "case": false} on stdin  ->  [[[from, to, {"1": …, "title": …}], …], …] on stdout

What a pattern costs is not to be seen in it: one of ten letters can take longer than anybody waits, and the interpreter would
hold up all else in the service while it does. Here it has SECONDS, and the memory ROOM says, and is over then. It takes
nothing but Python's own library, so that it is up in an instant (run by its path, with -I -S)."""
import json
import re
import resource
import subprocess
import sys
import warnings
from collections.abc import Iterable

SECONDS, ROOM = 3, 512 << 20
MOST = 100  # places of one text a pattern is looked for in

Match = tuple[int, int, dict[str, str]]  # from, to, and what the brackets caught, by number and by name


def compiled(pattern: str, case: bool = False) -> re.Pattern[str]:
    """Large letters and small ones are the same, or with `case` they are not."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return re.compile(pattern, 0 if case else re.IGNORECASE)


def _said(m: re.Match[str]) -> Match:
    return m.start(), m.end(), {k: v for k, v in [*((str(i), g) for i, g in enumerate(m.groups(), 1)), *m.groupdict().items()] if v}


def _held(p: re.Pattern[str], text: str, every: bool) -> list[Match]:
    if not every:
        m = p.search(text)
        return [_said(m)] if m else []
    out = []
    for m in p.finditer(text):
        out.append(_said(m))
        if len(out) == MOST:
            break
    return out


def matches(pairs: Iterable[tuple[str, str]], every: bool = False, case: bool = False) -> list[list[Match]]:
    """Where each pattern is found in its text (`every`: all the places, not the first alone). The same pair is asked once.
    TimeoutError: it takes too long, or more room than it is given."""
    pairs = list(pairs)
    if not pairs:
        return []
    once = {x: i for i, x in enumerate(dict.fromkeys(pairs))}
    patterns = {p: i for i, p in enumerate(dict.fromkeys(p for p, _ in once))}
    said = json.dumps({"patterns": list(patterns), "texts": [[patterns[p], x] for p, x in once], "every": every, "case": case}).encode()
    try:
        r = subprocess.run([sys.executable, "-I", "-S", __file__], input=said, capture_output=True, timeout=SECONDS)
    except subprocess.TimeoutExpired as e:
        raise TimeoutError(pairs[0][0]) from e
    if r.returncode:
        raise TimeoutError(pairs[0][0])
    out = json.loads(r.stdout)
    return [out[once[x]] for x in pairs]


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_AS, (ROOM, ROOM))
    d = json.load(sys.stdin)
    ps = [compiled(p, d["case"]) for p in d["patterns"]]
    json.dump([_held(ps[i], x, d["every"]) for i, x in d["texts"]], sys.stdout)
