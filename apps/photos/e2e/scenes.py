"""Photos for the screen tests, made up: a few places and days, each drawn a little differently every time, with what a
camera writes beside them. Nobody's photos are in the repository."""
from __future__ import annotations

import io
import math
import unicodedata
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from PIL.ExifTags import GPS, IFD, Base

W, H = 960, 720


def sky(rng, top, low, w=W, h=H) -> Image.Image:
    y = np.linspace(0, 1, h)[:, None, None] ** (0.7 + 0.5 * rng.random())
    a = np.array(top) * (1 - y) + np.array(low) * y
    return Image.fromarray(np.clip(np.broadcast_to(a, (h, w, 3)) + rng.normal(0, 2, (h, w, 1)), 0, 255).astype(np.uint8))


def ridge(rng, d, base, height, colour, rough=5) -> None:
    x, y = np.arange(0, W + 8, 8), 0.0
    for k in range(1, rough + 1):
        y = y + math.sin(rng.random() * 9) * 0 + np.sin(x / W * k * 6.3 + rng.random() * 6.3) * height / k
    d.polygon([(0, H), *zip(x.tolist(), (base - np.abs(y)).tolist()), (W, H)], fill=colour)


def sea(rng):
    im = sky(rng, (92, 160, 214), (214, 232, 240))
    d, at = ImageDraw.Draw(im), int(H * rng.uniform(.42, .56))
    for y in range(at, H):
        k = (y - at) / (H - at)
        d.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * k) for a, b in zip((38, 110, 160), (98, 196, 196))))
    for _ in range(90):
        x, y = rng.integers(0, W), at + int((H - at) * rng.random() ** 1.6)
        d.line([(x, y), (x + int(20 + 60 * (y - at) / H), y)], fill=(226, 244, 246), width=1 + (y - at) // 160)
    if rng.random() < .7:
        d.polygon([(0, H), (0, int(H * .9)), (int(W * rng.uniform(.5, 1)), H)], fill=(232, 214, 176))
    return im


def hill(rng):
    im = sky(rng, (120, 170, 214), (240, 236, 220))
    d = ImageDraw.Draw(im)
    for i, c in enumerate([(150, 176, 190), (104, 142, 134), (62, 110, 84), (36, 78, 52)]):
        ridge(rng, d, H * (.5 + .16 * i), H * (.2 - .03 * i), c)
    return im


def blossom(rng):
    im = sky(rng, (176, 208, 236), (236, 240, 244))
    d = ImageDraw.Draw(im)
    for _ in range(3):
        x = int(rng.integers(0, W))
        d.line([(x, H), (x + int(rng.integers(-80, 80)), int(H * .35))], fill=(74, 54, 48), width=int(rng.integers(12, 26)))
    for _ in range(1500):
        x, y, r = rng.integers(0, W), int(H * abs(rng.normal(.32, .2))), rng.integers(4, 15)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(250 - int(rng.integers(0, 18)), 200 + int(rng.integers(-14, 34)), 216 + int(rng.integers(-10, 24))))
    return im


def night(rng):
    im = sky(rng, (10, 14, 34), (52, 44, 84))
    d, x = ImageDraw.Draw(im), 0
    while x < W:
        w, top = int(rng.integers(50, 130)), int(H * rng.uniform(.25, .7))
        d.rectangle([x, top, x + w, H], fill=(18, 20, 36))
        for wy in range(top + 12, H - 10, 22):
            for wx in range(x + 8, x + w - 10, 18):
                if rng.random() < .45:
                    d.rectangle([wx, wy, wx + 8, wy + 11], fill=(250, 214 - int(rng.integers(0, 40)), 130))
        x += w + int(rng.integers(0, 14))
    return im


def table(rng):
    im = Image.fromarray(np.clip(np.array([150, 104, 70]) + rng.normal(0, 7, (H, 1, 1)) + rng.normal(0, 2, (H, W, 1)), 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    for _ in range(int(rng.integers(2, 5))):
        x, y, r = int(rng.uniform(.2, .8) * W), int(rng.uniform(.25, .75) * H), int(rng.integers(110, 190))
        d.ellipse([x - r, y - r, x + r, y + r], fill=(246, 244, 238))
        d.ellipse([x - r * .72, y - r * .72, x + r * .72, y + r * .72], fill=[(204, 62, 38), (236, 176, 60), (96, 142, 62), (242, 226, 198)][int(rng.integers(0, 4))])
        for _ in range(26):
            a, b = rng.uniform(0, 6.3), rng.uniform(0, r * .62)
            q, z = x + b * math.cos(a), y + b * math.sin(a)
            d.ellipse([q - 9, z - 7, q + 9, z + 7], fill=[(120, 168, 70), (250, 236, 200), (180, 44, 30)][int(rng.integers(0, 3))])
    return im


def screen(rng):
    im = Image.new("RGB", (540, 1170), (250, 250, 252))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 540, 120], fill=(52, 92, 200))
    y = 160
    while y < 1080:
        h, mine = int(rng.integers(44, 120)), rng.random() < .4
        x = 190 if mine else 30
        d.rounded_rectangle([x, y, x + 320, y + h], 22, fill=(206, 224, 255) if mine else (232, 233, 238))
        for k in range(y + 18, y + h - 12, 22):
            d.line([(x + 22, k), (x + int(rng.integers(120, 290)), k)], fill=(120, 124, 136), width=5)
        y += h + 22
    return im


PLACES = {  # folder -> (scene, the first day, where, how many, waiting)
    "20240406_벚꽃": (blossom, "2024-04-06T14:10", (37.52, 126.93), 9, 2),
    "20240501_제주": (sea, "2024-05-01T10:20", (33.45, 126.56), 14, 5),
    "20240712_지리산": (hill, "2024-07-12T08:40", (35.33, 127.73), 11, 3),
    "20241019_야경": (night, "2024-10-19T20:05", (37.55, 126.99), 8, 0),
    "음식": (table, "2024-02-11T12:30", None, 10, 2),
    "화면": (screen, "2024-03-02T09:00", None, 9, 2),
}


def save(at: Path, im: Image.Image, when: datetime, where, camera: str) -> None:
    exif = Image.Exif()
    if camera:
        exif[Base.Make], exif[Base.Model] = "Google", camera
        exif.get_ifd(IFD.Exif)[Base.DateTimeOriginal] = f"{when:%Y:%m:%d %H:%M:%S}"
    if where:
        g = exif.get_ifd(IFD.GPSInfo)
        for ref, key, v, side in ((GPS.GPSLatitudeRef, GPS.GPSLatitude, where[0], "N"), (GPS.GPSLongitudeRef, GPS.GPSLongitude, where[1], "E")):
            g[ref], g[key] = side, (int(v), (v % 1) * 60 // 1, ((v % 1) * 60 % 1) * 60)
    at.parent.mkdir(parents=True, exist_ok=True)
    im.filter(ImageFilter.GaussianBlur(.6)).save(at, quality=88, exif=exif)


def make(top: Path) -> None:
    n = 1000
    for k, (folder, (scene, first, where, many, waiting)) in enumerate(PLACES.items()):
        rng = np.random.default_rng(100 + k)
        for i in range(many + waiting):
            spread = timedelta(minutes=int(rng.integers(2, 40)) * i) if where else timedelta(days=17 * i, minutes=i * 7)
            when = datetime.fromisoformat(first) + spread
            shot = scene is screen
            name = f"Screenshot_{when:%Y%m%d-%H%M%S}.jpg" if shot else f"PXL_{(n := n + 1)}.jpg"
            save(top / ("" if i >= many else folder) / name, scene(rng), when, where, "" if shot else "Pixel 9")


# ── books: pages of comics and of a scan, made up as well ──

PAGE = (720, 1040)


def comic(rng, n: int, of: int, tint) -> Image.Image:
    """A page of panels, with its number at the foot: a few shapes in each, a word or two in a balloon."""
    im = Image.new("RGB", PAGE, (250, 248, 243))
    d, y, W_, H_ = ImageDraw.Draw(im), 36, *PAGE
    if n == 1:
        d.rectangle([0, 0, W_, H_], fill=tint)
        for r in range(260, 40, -36):
            d.ellipse([W_ / 2 - r, 430 - r, W_ / 2 + r, 430 + r], fill=tuple(min(255, int(c + (260 - r) * .55)) for c in tint))
        d.rectangle([80, 780, W_ - 80, 850], fill=(250, 248, 243))
        d.rectangle([180, 880, W_ - 180, 900], fill=(250, 248, 243))
        return im
    while y < H_ - 150:
        h, x, k = int(rng.integers(200, 330)), 36, int(rng.integers(1, 4))
        h = min(h, H_ - 70 - y)
        for i in range(k):
            w = (W_ - 72 - 14 * (k - 1)) // k
            shade = int(rng.integers(196, 246))
            d.rectangle([x, y, x + w, y + h], fill=(shade, shade, shade), outline=(24, 24, 28), width=4)
            cx, cy, r = x + int(w * rng.uniform(.3, .7)), y + int(h * .72), int(min(w, h) * .2)
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=tint, outline=(24, 24, 28), width=4)
            d.polygon([(cx - r, y + h - 3), (cx, cy + r - 8), (cx + r, y + h - 3)], fill=(70, 74, 86))
            d.ellipse([x + 14, y + 12, x + 14 + w * .55, y + 12 + h * .26], fill="white", outline=(24, 24, 28), width=3)
            for q in range(2):
                d.line([(x + 14 + w * .12, y + 12 + h * (.09 + .07 * q)), (x + 14 + w * .42, y + 12 + h * (.09 + .07 * q))], fill=(60, 60, 66), width=5)
            x += w + 14
        y += h + 14
    d.text((W_ / 2, H_ - 34), f"{n} / {of}", fill=(60, 60, 66), anchor="mm", font_size=26)
    return im


def text(rng, n: int, w: int = PAGE[0]) -> Image.Image:
    im = Image.new("RGB", (w, PAGE[1]), (238, 230, 212))
    d = ImageDraw.Draw(im)
    for left in range(0, w, PAGE[0]):
        for k in range(24):
            d.line([(left + 90, 130 + 33 * k), (left + (620 if k % 6 < 5 else int(rng.integers(220, 500))), 130 + 33 * k)], fill=(74, 66, 58), width=9)
        d.text((left + 355, PAGE[1] - 60), str(n + left // PAGE[0]), fill=(74, 66, 58), anchor="mm", font_size=28)
    return im


class Old(zipfile.ZipInfo):
    """A name as a Korean Windows wrote it, without saying so."""

    def _encodeFilenameFlags(self):  # noqa: N802 — zipfile's name for it
        return self.filename.encode("cp949"), self.flag_bits & ~0x800


def bound(at: Path, pages: dict[str, Image.Image], of: type[zipfile.ZipInfo] = zipfile.ZipInfo) -> None:
    at.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(at, "w") as z:
        for name, im in pages.items():
            kept = io.BytesIO()
            im.save(kept, "JPEG", quality=86)
            z.writestr(of(name), kept.getvalue())


def books(top: Path) -> None:
    rng = np.random.default_rng(7)

    def put(at: str, im: Image.Image) -> None:
        (top / at).parent.mkdir(parents=True, exist_ok=True)
        im.save(top / at, quality=86)
    for v, (n, tint) in enumerate(((12, (214, 92, 70)), (9, (66, 128, 190)), (7, (92, 158, 104)), (6, (196, 150, 60))), 1):
        for i in range(1, n + 1):
            put(f"만화/모험/{v if v < 4 else 10}권/{i}.jpg", comic(rng, i, n, tint))
    for i in range(1, 6):
        put(f"만화/고양이/{i}.jpg", comic(rng, i, 5, (150, 110, 170)))
    lead = text(rng, 99)  # a series whose every part begins with the same page
    for v, tint in enumerate(((120, 90, 170), (180, 130, 60), (70, 150, 130)), 1):
        put(f"연재/{v}화/00.jpg", lead)
        for i in range(1, 5):
            put(f"연재/{v}화/{i:02}.jpg", comic(rng, 1 if i == 1 else i, 5, tint))
    for c, name in enumerate(("01 머리말", "02 본문"), 1):
        for i in range(1, 5):
            put(f"스캔/오래된 책/{name}/p{i}.jpg", text(rng, 10 * c + 2 * i, PAGE[0] * (2 if i in (2, 3) else 1)))
    # volumes kept as they were packed: one in a folder of its own, one by the name comics go by, one of two chapters
    pale, green, rose = (96, 150, 160), (110, 160, 90), (190, 110, 130)  # each its own: a wrong cover is seen
    bound(top / "묶음/탐험/1권.zip", {f"탐험 1권/{i}.jpg": comic(rng, i, 11, pale) for i in range(1, 12)}, Old)
    bound(top / "묶음/탐험/2권.cbz", {f"{i:03}.jpg": comic(rng, i, 5, green) for i in range(1, 6)})
    bound(top / "묶음/탐험/10권.zip", {f"{c}화/{i}.jpg": comic(rng, i, 4, (rose, (150, 90, 190))[c - 1]) for c in (1, 2) for i in range(1, 5)})
    (top / "묶음/탐험/받다 만 책.zip").write_bytes((top / "묶음/탐험/2권.cbz").read_bytes()[:-3000])


# ── a place of many folders, some of names without a space in them, and of pictures longer than a window ──

LONG = ("[모음]_아주아주아주긴이름의폴더가띄어쓰기없이이어지는경우_v01-05_(2019)", "Some_Very_Long_Folder_Name_Without_Any_Space_In_It_v01-05_(2019)_complete",
        "20240501_20240512_20240601_20240613_20240701_20240815", "띄어 쓴 이름은 길어도 줄을 바꾸어 가며 다 보이는데 세 줄을 넘으면 거기까지만 보이고 나머지는 올려 두면 보인다")


def odd(top: Path) -> None:
    def put(at: str, w: int, h: int, tint) -> None:
        im = Image.new("RGB", (w, h), (236, 233, 226))
        d = ImageDraw.Draw(im)
        for k in range(0, max(w, h), 40):
            box = (k + 6, 6, k + 34, h - 6) if w > h else (6, k + 6, w - 6, k + 34)
            d.rectangle(box, fill=tuple(int(c * (1 - .5 * k / max(w, h))) for c in tint))
        (top / at).parent.mkdir(parents=True, exist_ok=True)
        im.save(top / at, quality=84)
    for i in range(30):
        put(f"행사_2019_{i + 1:02}/1.jpg", 160, 120, (90 + 5 * i, 120, 200 - 4 * i))
    for i, name in enumerate(LONG):
        put(f"{name}/1.jpg", 160, 120, (180, 90 + 30 * i, 80))
    put(f"{LONG[0]}/{LONG[1]}/1.jpg", 120, 160, (80, 150, 120))
    for name in ("제주", "부산", "강릉"):
        put(f"여행/{name}/1.jpg", 160, 120, (70, 140, 170))
    put("세로로 긴 그림/1.jpg", 80, 2400, (200, 110, 60))
    put("가로로 긴 그림/1.jpg", 2400, 80, (60, 110, 200))


def astray(top: Path, beside: Path) -> None:
    """What a library comes to have with the years (again.js): two photos in a folder that is not theirs, one three times under three
    names; and beside it folders of folders, one with nothing in it but scans in zips, of which one holds only another zip."""
    away = top / "20240712_지리산"
    for p in sorted((top / "20240501_제주").glob("PXL_*.jpg"))[2:4]:
        p.rename(away / p.name)
    one = sorted((top / "음식").glob("*.jpg"))[0]
    for i in (1, 2):
        (one.parent / f"{one.stem} ({i}).jpg").write_bytes(one.read_bytes())
    rng = np.random.default_rng(77)
    for v in (1, 2):
        bound(beside / "스캔" / f"{v}권.zip", {f"{n:03d}.jpg": text(rng, n) for n in (1, 2, 3)})
    with zipfile.ZipFile(beside / "스캔" / "모두.zip", "w") as z:
        z.write(beside / "스캔" / "1권.zip", "1권.zip")
    (beside / "사진들").mkdir()
    (beside / "사진들" / "a.jpg").write_bytes(sorted((top / "음식").glob("*.jpg"))[1].read_bytes())


def shelved(top: Path) -> None:
    """More folders than one draws at once (places.js), by names nobody types: a letter of Chinese each; and one that a Mac wrote down, its
    letters in their parts."""
    for i, name in enumerate([*(f"{chr(0x4E00 + 37 * k)}{chr(0x5B57 + k)}" for k in range(260)), unicodedata.normalize("NFD", "가을 소풍")]):
        (top / "漢字" / name).mkdir(parents=True)
        Image.new("RGB", (64, 48), (60 + i % 180, 110, 220 - i % 200)).save(top / "漢字" / name / "1.jpg", quality=80)


def unsorted(top: Path) -> None:
    """New photos of which the folders know nothing (round.js): five of one evening in a month with no folder, two of nothing in particular;
    and one that is there already, sent back without what the camera wrote in it."""
    rng = np.random.default_rng(300)
    for i in range(5):
        save(top / f"PXL_{2001 + i}.jpg", night(rng), datetime.fromisoformat("2024-12-24T19:00") + timedelta(minutes=9 * i), None, "Pixel 9")
    for i, when in enumerate(("2022-06-03T10:00", "2023-09-10T16:00")):
        save(top / f"PXL_{2011 + i}.jpg", Image.fromarray(rng.integers(0, 255, (30, 40, 3), np.uint8)).resize((W, H), Image.Resampling.NEAREST), datetime.fromisoformat(when), None, "")
    sent = sorted((top / "20240501_제주").glob("*.jpg"))[0].read_bytes()
    at = sent.index(b"\xff\xe1")
    (top / "화면" / "받은 사진.jpg").write_bytes(sent[:at] + sent[at + 2 + int.from_bytes(sent[at + 2:at + 4], "big"):])
