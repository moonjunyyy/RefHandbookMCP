"""The site's mark, as the pictures a phone and a notification want (src/portal/static/icon-*.png, badge-96.png): the main page's
grid, a tall widget and two small ones, in the theme's amber. Run it after changing the mark: python3 web/scripts/icons.py"""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[2] / "src/portal/static"
GROUND, INK, LIT = "#92400e", "#fffbeb", "#fbbf24"  # theme.css: --light-accent, --accent-text, the dark theme's hover
FINE = 8  # drawn this many times larger, and made smaller


def draw(size: int, ground: str | None, round_: float, mark: float, ink: str = INK, lit: str = LIT) -> Image.Image:
    """`round_`: the corner, and `mark`: the mark's side, both as parts of the side."""
    s = size * FINE
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if ground:
        d.rounded_rectangle((0, 0, s - 1, s - 1), s * round_, fill=ground)
    a, w = s * (1 - mark) / 2, s * mark
    gap, r = w * .12, w * .11
    half = (w - gap) / 2
    d.rounded_rectangle((a, a, a + half, a + w), r, fill=ink)
    d.rounded_rectangle((a + half + gap, a, a + w, a + half), r, fill=lit)
    d.rounded_rectangle((a + half + gap, a + half + gap, a + w, a + w), r, fill=ink)
    return im.resize((size, size), Image.Resampling.LANCZOS)


for name, im in {
    "icon-192": draw(192, GROUND, .22, .54), "icon-512": draw(512, GROUND, .22, .54),
    "icon-mask-512": draw(512, GROUND, 0, .42),  # the system cuts its own shape out of it
    "icon-180": draw(180, GROUND, 0, .5),        # a phone rounds it
    "badge-96": draw(96, None, 0, .84, "#fff", "#fff"),  # its outline alone is used
}.items():
    (im.convert("RGB") if name in ("icon-180", "icon-mask-512") else im).save(OUT / f"{name}.png", optimize=True)
