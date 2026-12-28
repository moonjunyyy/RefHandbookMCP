"""Where the front's sources are (docs/frame.md §1.10): the site's own under web/, and each app that has moved to a folder of
its own, apps/<id>/src. The rules of the front are the same in both places, so what reads the sources asks here."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
STATIC = ROOT / "src" / "portal" / "static"


def ours(p: Path) -> bool:
    """Not a macOS AppleDouble file (._name), which a synced share writes beside each file it touches."""
    return not p.name.startswith("._")


def _all(*places: tuple[Path, str]) -> list[Path]:
    return [p for top, what in places for p in sorted(top.rglob(what)) if ours(p)]


def folders() -> dict[str, Path]:
    """The apps the site's builder builds in their own folder (web/app.mjs): {id: folder}. One with a builder of its own
    (글타래, the equations) keeps to the contract, not to how these are written."""
    return {p.parent.name: p.parent for p in sorted((ROOT / "apps").glob("*/package.json")) if "web/app.mjs" in p.read_text()}


def sources() -> list[Path]:
    return _all(*((WEB / top, "*.ts") for top in ("src", "shared", "widgets", "parts", "frame")), *((a / "src", "*.ts") for a in folders().values()))


def apps_sources() -> list[Path]:
    """What draws the apps, and nothing of the frame or the shared modules."""
    return _all(*((WEB / top, "*.ts") for top in ("src", "widgets", "parts")), *((a / "src", "*.ts") for a in folders().values()))


def pages() -> list[Path]:
    """The files that draw a page."""
    return [*filter(ours, sorted((WEB / "src" / "pages").glob("*.ts"))),
            *(p for a in folders().values() for p in sorted((a / "src").glob("*.ts")) if ours(p) and p.name not in ("app.ts", "widgets.ts", "parts.ts"))]


def sheets() -> list[Path]:
    """The style sheets: the site's, and each app's own."""
    return [*filter(ours, sorted(STATIC.glob("*.css"))), *_all(*((a / "src", "*.css") for a in folders().values()))]
