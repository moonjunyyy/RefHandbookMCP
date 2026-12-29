"""A person's regular expression held to many names, in a process of its own (portal/photorules.py `caught`, docs/photos.md §3).

    {"pattern": …, "texts": […]} on stdin  ->  [null | {"1": …, "title": …}, …] on stdout

What a pattern costs is not to be seen in it: one of ten letters can take longer than anybody waits, and the interpreter would
hold up all else in the service while it does. Here it has SECONDS, and the memory ROOM says, and is over then. It takes
nothing but Python's own library, so that it is up in an instant (run by its path, with -I -S)."""
import json
import re
import resource
import subprocess
import sys
import warnings

SECONDS, ROOM = 3, 512 << 20


def compiled(pattern: str) -> re.Pattern[str]:
    """Large letters and small ones are the same."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return re.compile(pattern, re.IGNORECASE)


def caught(p: re.Pattern[str], text: str) -> dict[str, str] | None:
    """What the brackets caught in it, by number and by name; None: it does not match."""
    m = p.search(text)
    return m and {k: v for k, v in [*((str(i), g) for i, g in enumerate(m.groups(), 1)), *m.groupdict().items()] if v}


def asked(pattern: str, texts: list[str]) -> list[dict[str, str] | None]:
    """The same from outside. TimeoutError: it takes too long, or more room than it is given."""
    try:
        r = subprocess.run([sys.executable, "-I", "-S", __file__], input=json.dumps({"pattern": pattern, "texts": texts}).encode(), capture_output=True, timeout=SECONDS)
    except subprocess.TimeoutExpired as e:
        raise TimeoutError(pattern) from e
    if r.returncode:
        raise TimeoutError(pattern)
    return json.loads(r.stdout)


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_AS, (ROOM, ROOM))
    d = json.load(sys.stdin)
    p = compiled(d["pattern"])
    json.dump([caught(p, x) for x in d["texts"]], sys.stdout)
