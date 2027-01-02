"""What a Python process touches of a tree, written down as it goes (tests/touched): each function it enters, once; each file it
reads or writes; each folder it lists. It is loaded by the interpreter itself, as this folder stands in PYTHONPATH, so a process
that a test starts is of it too, unless it is given an environment of its own: of such a one, the files its command names are."""

import os
import sys

OUT, ROOT = os.environ.get("TOUCHED_OUT", ""), os.environ.get("TOUCHED_ROOT", "")
BETWEEN = ("/pathlib/__init__.py", "/pathlib/_local.py", "/pathlib/_abc.py", "/pathlib.py", "/os.py", "/glob.py", "/codecs.py", "/linecache.py", "/inspect.py", "/tokenize.py")  # who asked is behind these
TOOL = 4  # of sys.monitoring's six, one that no known tool asks for


def start() -> None:
    root, seen, monitoring = ROOT.rstrip("/") + "/", set(), sys.monitoring
    also = tuple(x for x in os.environ.get("TOUCHED_ALSO", "").split(os.pathsep) if x)
    fd = os.open(f"{OUT}/{os.getpid()}", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)

    def put(kind: str, name: str, more: str = "") -> None:
        line = f"{kind}\t{name}{more}\n"
        if line not in seen:
            seen.add(line)
            os.write(fd, line.encode(errors="replace"))  # at once: a process may be killed

    def within(path: object) -> str:
        if isinstance(path, bytes):
            path = os.fsdecode(path)
        if not isinstance(path, (str, os.PathLike)):
            return ""
        full = os.path.abspath(path)
        return full[len(root):] if full.startswith(root) else full if full.startswith(also) and also else ""

    def enter(code, _offset):
        if (name := within(code.co_filename) if code.co_filename[:1] != "<" else "").endswith(".py"):
            put("f", name, f"\t{code.co_qualname}")
        return monitoring.DISABLE

    def asked(name: str) -> bool:
        """Whether a test asked for it, or the code it tries: not the interpreter, to import, nor pytest, to find its tests, nor a
        library that looks a function's source up to name it. What is run of a module is known by its functions."""
        frame = sys._getframe().f_back
        frame = frame and frame.f_back  # none: the interpreter opens the program itself
        while frame and frame.f_code.co_filename.endswith(BETWEEN):
            frame = frame.f_back
        by = frame.f_code.co_filename if frame else "<frozen "
        return by.startswith(root) if name.endswith((".py", ".pyc")) else not (by.startswith("<frozen ") or "/_pytest/" in by or "/importlib/" in by)

    def audit(event: str, args: tuple) -> None:
        if event == "open":
            path, mode, flags = args
            if mode is None and isinstance(path, (str, bytes)) and not os.path.isabs(path):
                return  # os.open, maybe of a folder that is open: which, is not said
            if name := within(path):
                writes = any(x in mode for x in "wax+") if isinstance(mode, str) else bool((flags or 0) & (os.O_WRONLY | os.O_RDWR))
                if writes or asked(name):
                    put("w" if writes else "r", name)
        elif event in ("os.listdir", "os.scandir"):
            if (name := within("." if args[0] is None else args[0])) and asked(name):
                put("d", name)
        elif event == "subprocess.Popen":
            for x in args[1] if isinstance(args[1], (list, tuple)) else [args[1]]:
                if isinstance(x, (str, os.PathLike)) and os.path.isfile(x) and (name := within(x)):
                    put("r", name)

    monitoring.use_tool_id(TOOL, "touched")
    monitoring.register_callback(TOOL, monitoring.events.PY_START, enter)
    monitoring.set_events(TOOL, monitoring.events.PY_START)
    sys.addaudithook(audit)


if OUT and ROOT:
    start()
