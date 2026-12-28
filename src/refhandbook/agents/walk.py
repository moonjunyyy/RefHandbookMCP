"""What a folder holds, name by name: a program of its own (agents/usage.py starts it), so that the walk of a million files
takes no turn of the threads that answer pages and look after jobs. Standard library only; it prints one JSON value.

`du --time` says as much with GNU's du, and less with the one Ubuntu ships since 25.10: there a folder's time is its own,
not that of the newest thing in it."""

import json
import os
import sys

NAMED = 200  # names said one by one, the largest first; the rest are one sum


def walk(root: str) -> dict:
    """{size, files, names: [{name, dir, size, files, last}], more: {n, size}}: bytes as the workspace's limit counts them
    (what a file says it holds; one with two names once), `last` the newest change of anything in it. A change is the
    inode's time: what an archive or a package was unpacked with is as old as whoever packed it."""
    device, seen, out = os.stat(root).st_dev, set(), []

    def count(path: str) -> tuple[bool, int, int, float]:
        size, files, last, folder, stack = 0, 0, 0.0, False, [path]
        while stack:
            at = stack.pop()
            try:
                st = os.lstat(at)
                if st.st_dev != device:
                    continue
                last = max(last, st.st_ctime)
                if is_dir := (st.st_mode & 0o170000 == 0o040000):
                    folder = folder or at is path
                    stack += [e.path for e in os.scandir(at)]
                elif st.st_nlink > 1:
                    if (st.st_dev, st.st_ino) in seen:
                        continue
                    seen.add((st.st_dev, st.st_ino))
                size, files = size + st.st_size, files + (not is_dir)
            except OSError:  # gone meanwhile, or not to be read
                continue
        return folder, size, files, last

    for e in os.scandir(root):
        folder, size, files, last = count(e.path)
        out.append({"name": e.name, "dir": folder, "size": size, "files": files, "last": last})
    out.sort(key=lambda x: (-x["size"], x["name"]))
    rest = out[NAMED:]
    return {"size": sum(x["size"] for x in out), "files": sum(x["files"] for x in out), "names": out[:NAMED],
            "more": {"n": len(rest), "size": sum(x["size"] for x in rest)}}


if __name__ == "__main__":
    os.nice(10)
    print(json.dumps(walk(sys.argv[1])))
