"""Files with the same content under one folder, whatever their names. Input: folder. Read only: what goes is somebody's decision. Sizes first, then the
first 64 KB, then the whole, so that only what could be the same is read. Two names of one file (hard links) are said apart: removing one frees nothing."""
import collections, hashlib, json, os, sys

IN, OUT = os.environ.get("IN", "/work/in"), os.environ.get("OUT", "/work/out")
ROOT = os.path.join(IN, "folder")


def digest(path, limit=None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(min(1 << 20, limit) if limit else 1 << 20):
            h.update(block)
            if limit:
                break
    return h.hexdigest()


def main():
    by_size, unread, n, links, empty = collections.defaultdict(list), [], 0, 0, 0
    for d, dirs, names in os.walk(ROOT):
        dirs[:] = sorted(x for x in dirs if x != ".git")
        for name in sorted(names):
            p = os.path.join(d, name)
            if os.path.islink(p):
                links += 1
                continue
            try:
                s = os.stat(p)
            except OSError:
                unread.append(p)
                continue
            n += 1
            if s.st_size == 0:
                empty += 1
            else:
                by_size[s.st_size].append((p, (s.st_dev, s.st_ino), s.st_mtime))
    groups = []
    for size, fs in by_size.items():
        for limit in (65536, None):
            parts = []
            for g in ([fs] if limit else parts_):
                seen = collections.defaultdict(list)
                for f in g if len(g) > 1 else []:
                    try:
                        seen[digest(f[0], limit)].append(f)
                    except OSError:
                        unread.append(f[0])
                parts += [(k, v) for k, v in seen.items() if len(v) > 1]
            parts_ = [v for _k, v in parts]
            if size <= 65536:
                break
        groups += [(size, k, v) for k, v in parts]
    spare = lambda g: g[0] * (len({f[1] for f in g[2]}) - 1)  # noqa: E731
    groups.sort(key=lambda g: -spare(g))
    human = lambda b: next(f"{b / 1024**i:.1f} {u}" for i, u in enumerate(("B", "KB", "MB", "GB", "TB")) if b < 1024 ** (i + 1) or u == "TB")  # noqa: E731
    say = [f"{n} files ({empty} empty, {links} links not followed" + (f", {len(unread)} could not be read" if unread else "") + ")",
           f"{len(groups)} contents stand more than once; {human(sum(map(spare, groups)))} is taken by the copies", ""]
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "twins.tsv"), "w", encoding="utf-8") as f:
        f.write("group\tsize\tsha256\tpath\tsame_file_as_first\n")
        for i, (size, k, v) in enumerate(groups, 1):
            v.sort(key=lambda x: (x[2], x[0]))
            f.writelines(f"{i}\t{size}\t{k if size > 65536 or True else ''}\t{os.path.relpath(p, ROOT)}\t{'yes' if j and ino == v[0][1] else ''}\n" for j, (p, ino, _m) in enumerate(v))
            if i <= 40:
                say.append(f"- {human(size)} × {len(v)}: " + " | ".join(os.path.relpath(p, ROOT) for p, _i, _m in v[:5]) + (f" | and {len(v) - 5} more" if len(v) > 5 else ""))
    say.append("\nThe oldest of each comes first. All of them are in twins.tsv.")
    open(os.path.join(OUT, "report.md"), "w", encoding="utf-8").write("\n".join(say) + "\n")
    json.dump({"files": n, "groups": len(groups), "copies": sum(len(g[2]) - 1 for g in groups), "bytes": sum(map(spare, groups)), "unread": len(unread)}, open(os.path.join(OUT, "values.json"), "w"))


if not os.path.isdir(ROOT):
    sys.exit("folder is not a folder")
main()
