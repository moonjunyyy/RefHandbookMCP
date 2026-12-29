"""How a person's folders teach the site to look at their photos (docs/photos.md §3).

What the model sees in a picture is 384 numbers, made to tell any two pictures of the world apart. A person's folders differ in a
few of them, and within a folder photos differ in others that say nothing of where they belong. So the directions in which photos
of one folder scatter are pressed together, and those are kept in which the folders lie apart: Fisher's linear discriminant, over
classes that are the person's folders. It is worked out at once, with no rounds of training, and it is used only where photos it
was not taught by find their folder by it more often.

    teach      an eye made of the folders as they are, when it is the better one; and how the two do
    keep, kept in the library's index, beside what it is made of

As the photos that do not fit are put right the folders become purer, and the eye that is taught by them next sees better."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

CHUNK = 8192  # rows of vectors taken at once
SEEN = 96  # numbers of what it sees
SOFT = 1.0  # how much every direction is taken to scatter besides (a share of the mean): few photos say little of 384 directions
TEACHERS, PUPILS = 60_000, 2000  # photos that teach, and that are asked how well
BETTER = 0.005  # it is used from this much more of them on
NEAREST, SPREAD = 20, 0.06  # as the rule by look asks (portal/photorules.py)


def unit(look: np.ndarray) -> np.ndarray:
    v = look.astype(np.float32)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.where(n > 0, n, 1)


@dataclass
class Eye:
    """How the person's folders taught it to look (`teach`): of what the model saw, the few directions in which photos of one folder
    lie close together and the folders apart. `mid`: the middle of it all, `to`: those directions."""
    mid: np.ndarray
    to: np.ndarray

    def sees(self, look: np.ndarray) -> np.ndarray:
        out = np.zeros((len(look), self.to.shape[1]), np.float32)
        for i in range(0, len(look), CHUNK):
            v = look[i:i + CHUNK].astype(np.float32)
            n = np.linalg.norm(v, axis=1, keepdims=True)
            out[i:i + CHUNK] = np.where(n > 0, unit((v / np.where(n > 0, n, 1) - self.mid) @ self.to), 0)
        return out


def _discriminant(x: np.ndarray, y: np.ndarray, folders: int) -> Eye:
    n = np.bincount(y, minlength=folders).astype(np.float32)
    mean = np.zeros((folders, x.shape[1]), np.float32)
    order = np.argsort(y, kind="stable")
    at = np.concatenate([[0], np.cumsum(n[n > 0]).astype(np.int64)[:-1]])
    mean[n > 0] = np.add.reduceat(x[order], at, axis=0) / n[n > 0][:, None]
    within = np.zeros((x.shape[1], x.shape[1]), np.float64)
    for i in range(0, len(x), CHUNK):
        d = x[i:i + CHUNK] - mean[y[i:i + CHUNK]]
        within += d.T @ d
    within /= max(len(x), 1)
    within += SOFT * np.trace(within) / len(within) * np.eye(len(within))
    much = np.sqrt(n) * (n > 1)  # a large folder counts for more than a small one, not for all of them
    much /= max(much.sum(), 1e-9)
    mid = (much[:, None] * mean).sum(0)
    e, v = np.linalg.eigh(within)
    white = (v / np.sqrt(e)) @ v.T
    between = (mean - mid) * np.sqrt(much)[:, None] @ white
    e, v = np.linalg.eigh(between.T @ between)
    return Eye(mid.astype(np.float32), (white @ v[:, ::-1][:, :min(SEEN, folders - 1)]).astype(np.float32))


def teach(shelf: Any, seed: int = 3) -> tuple[Eye | None, dict[str, Any]]:
    """An eye taught by the folders as they are, when it sees better than the model alone; and how the two do ({raw, taught}: of
    the photos asked, how many have most of their nearest in their own folder)."""
    held = np.bincount(shelf.folder[shelf.examples], minlength=len(shelf.folders)) if len(shelf) else np.zeros(0, np.int64)
    ok = np.flatnonzero(shelf.examples & (shelf.norm > 0) & (held[shelf.folder] > 3)) if len(shelf) else np.zeros(0, np.int64)
    if len(ok) < 200 or len(np.unique(shelf.folder[ok])) < 3:
        return None, {}
    rng = np.random.default_rng(seed)
    if len(ok) > TEACHERS + PUPILS:
        ok = rng.choice(ok, TEACHERS + PUPILS, replace=False)
    ok = rng.permutation(ok)
    ask = ok[:min(PUPILS, len(ok) // 4)]
    x, y = unit(shelf.look[ok]), shelf.folder[ok]
    rest = slice(len(ask), None)
    eye = _discriminant(x[rest], y[rest], len(shelf.folders))

    def right(q: np.ndarray, by: np.ndarray) -> float:
        hits = 0
        for i in range(0, len(q), 256):
            sims = q[i:i + 256] @ by.T
            k = min(NEAREST, sims.shape[1] - 1)
            at = np.argpartition(-sims, k, 1)[:, :k]
            near = np.take_along_axis(sims, at, 1)
            how = np.exp((near - near.max(1, keepdims=True)) / SPREAD)
            row = np.arange(len(at))[:, None]
            votes = np.bincount((row * len(shelf.folders) + y[rest][at]).ravel(), how.ravel(), minlength=len(at) * len(shelf.folders)).reshape(len(at), -1)
            hits += int((votes.argmax(1) == y[i:i + len(at)]).sum())
        return round(hits / len(q), 4)
    z = unit((x - eye.mid) @ eye.to)
    said = {"raw": right(x[:len(ask)], x[rest]), "taught": right(z[:len(ask)], z[rest]), "n": len(ask)}
    if said["taught"] < said["raw"] + BETTER:
        return None, said
    return _discriminant(x, y, len(shelf.folders)), said


def without(shelf: Any, rows: np.ndarray) -> Eye:
    """An eye as `teach` makes it, had these photos not been there."""
    ok = np.flatnonzero(shelf.examples & (shelf.norm > 0))
    ok = np.setdiff1d(ok, rows)
    if len(ok) > TEACHERS:
        ok = np.random.default_rng(3).choice(ok, TEACHERS, replace=False)
    return _discriminant(unit(shelf.look[ok]), shelf.folder[ok], len(shelf.folders))


def keep(folder: Path, eye: Eye | None) -> None:
    at = folder / "eye.npz"
    if eye is None:
        at.unlink(missing_ok=True)
        return
    with open(folder / "eye.new", "wb") as f:
        np.savez(f, mid=eye.mid, to=eye.to)
    os.replace(folder / "eye.new", at)


def kept(folder: Path) -> Eye | None:
    try:
        with np.load(folder / "eye.npz") as z:
            return Eye(z["mid"], z["to"])
    except (OSError, ValueError, KeyError):
        return None
