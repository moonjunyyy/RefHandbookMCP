"""What a message says, out of how it was sent (RFC 5322, 2045 to 2047, 2231): its head, its parts, their letters (docs/mail.md).

A message is never taken whole: the server is asked for its head and for the list of its parts (BODYSTRUCTURE), and then only for
the parts that are to be read. Nothing here fails for how a message is made; what cannot be read is left as it can be.
"""

from __future__ import annotations

import base64
import binascii
import email.message
import email.utils
import quopri
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import timezone
from email.header import decode_header
from email.parser import BytesHeaderParser
from email.policy import compat32
from html.parser import HTMLParser
from typing import Any
from urllib.parse import unquote_to_bytes

from .variables import composed

HEAD = "SUBJECT FROM TO CC DATE MESSAGE-ID"  # the lines of a head that are asked for
KOREAN = {"euc-kr": "cp949", "euc_kr": "cp949", "ks_c_5601-1987": "cp949", "ksc5601": "cp949", "ks_c_5601": "cp949", "korean": "cp949"}  # what is sent under these names has the later letters in it too
LONG = 500  # letters of a line of the head


# ── letters ───────────────────────────────────────────────────────────────


def letters(raw: bytes, charset: str = "") -> str:
    """Bytes as text: by the name it was sent under, else by those it is likely to be."""
    name = charset.strip().strip("\"'").lower()
    for one in dict.fromkeys(x for x in (KOREAN.get(name, name), "utf-8", "cp949") if x):
        try:
            return raw.decode(one)
        except (LookupError, UnicodeDecodeError):
            continue
    try:
        return raw.decode(KOREAN.get(name, name) or "utf-8", "replace")  # cut in the middle of a letter, or a few wrong ones
    except LookupError:
        return raw.decode("utf-8", "replace")


def unpacked(raw: bytes, how: str) -> bytes:
    """A part as it was before it was packed to be sent; of one that was cut, what is whole."""
    how = how.lower()
    if how == "base64":
        clean = re.sub(rb"[^A-Za-z0-9+/]", b"", raw)
        try:
            return base64.b64decode(clean[:len(clean) // 4 * 4] if len(clean) % 4 == 1 else clean + b"=" * (-len(clean) % 4))
        except (binascii.Error, ValueError):
            return b""
    return quopri.decodestring(raw) if how == "quoted-printable" else raw


def unpacking(pieces: Iterable[bytes], how: str) -> Iterator[bytes]:
    """The same, a piece at a time as it comes."""
    how = how.lower()
    if how != "base64":
        yield unpacked(b"".join(pieces), how)
        return
    left = b""
    for piece in pieces:
        left += re.sub(rb"[^A-Za-z0-9+/]", b"", piece)
        whole = len(left) // 4 * 4
        yield base64.b64decode(left[:whole])
        left = left[whole:]
    if left:
        yield unpacked(left, how)


def weighs(size: int, how: str) -> int:
    """About how large a file is, of how large it is as it is sent: base64 is 4 letters for 3, in lines of 76 and an end of 2."""
    return size * 57 // 78 if how == "base64" else size


def words(value: Any) -> str:
    """A line of a head as it reads: =?utf-8?B?…?= and letters sent as they are, whichever they were."""
    if value is None:
        return ""
    raw = value if isinstance(value, bytes) else str(value).encode("utf-8", "surrogateescape")
    try:
        said = decode_header(raw.decode("ascii", "surrogateescape"))
    except (ValueError, binascii.Error):
        said = [(raw, None)]
    out = "".join(letters(x, name or "") if isinstance(x, bytes) else letters(x.encode("ascii", "surrogateescape")) for x, name in said)
    return re.sub(r"\s+", " ", composed(out)).strip()[:LONG]


def people(value: Any) -> list[tuple[str, str]]:
    """(name, address), of a line that has several."""
    raw = "" if value is None else value.decode("ascii", "surrogateescape") if isinstance(value, bytes) else str(value)
    return [(words(name.encode("utf-8", "surrogateescape")), addr[:254]) for name, addr in email.utils.getaddresses([re.sub(r"\r?\n", "", raw)], strict=False) if name or addr]


# ── the head ──────────────────────────────────────────────────────────────


@dataclass
class Head:
    subject: str = ""
    sender: tuple[str, str] = ("", "")
    to: list[tuple[str, str]] = field(default_factory=list)
    sent: float = 0.0  # 0: it does not say, or nothing one can read
    key: str = ""  # its Message-ID


def head(raw: bytes) -> Head:
    said: dict[str, str] = {}
    for k, v in BytesHeaderParser(policy=compat32).parsebytes(raw).raw_items():  # as they came: `get` gives up letters that were sent as they are
        said.setdefault(k.lower(), str(v))
    try:
        d = email.utils.parsedate_to_datetime(said.get("date", ""))
        sent = (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, TypeError, OverflowError, IndexError):
        sent = 0.0
    who = people(said.get("from"))
    return Head(words(said.get("subject")), who[0] if who else ("", ""), [*people(said.get("to")), *people(said.get("cc"))][:100], sent,
                next(iter(re.findall(r"<([^<>\s]{1,400})>", said.get("message-id", ""))), ""))


# ── its parts ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Part:
    at: str  # its number: "1.2"
    type: str  # text/plain
    size: int  # bytes, as it is sent
    how: str  # how it is packed to be sent
    charset: str = ""
    name: str = ""
    cid: str = ""
    file: bool = False  # it is to be kept as a file, not read where it stands


def _said(x: Any) -> str:
    return x.decode("utf-8", "surrogateescape") if isinstance(x, bytes) else str(x or "")


def _pairs(x: Any) -> dict[str, str]:
    """NAME value …, with what RFC 2231 split or named the letters of put together again."""
    if not isinstance(x, list):
        return {}
    out: dict[str, str] = {}
    split: dict[str, dict[int, tuple[str, bool]]] = {}
    for k, v in zip(x[::2], x[1::2]):
        m = re.fullmatch(r"([^*]+)(?:\*(\d+))?(\*)?", _said(k).lower())
        if m and (m[2] or m[3]):
            split.setdefault(m[1], {})[int(m[2] or 0)] = (_said(v), bool(m[3]))
        else:
            out[_said(k).lower()] = words(_said(v).encode("utf-8", "surrogateescape"))
    for k, some in split.items():
        charset, raw = "", b""
        for i, (v, coded) in sorted(some.items()):
            if coded and not i and v.count("'") >= 2:
                charset, _, v = v.split("'", 2)
            raw += unquote_to_bytes(v) if coded else v.encode("utf-8", "surrogateescape")
        out[k] = re.sub(r"\s+", " ", composed(letters(raw, charset))).strip()[:LONG]
    return out


def _shown(x: Any) -> tuple[str, dict[str, str]]:
    """How a part asks to be shown: (attachment, {filename: …}). Some servers give the line as it was sent (pymap)."""
    if isinstance(x, list):
        return _said(x[0]).lower() if x else "", _pairs(x[1] if len(x) > 1 else None)
    line = email.message.Message()
    line["Content-Disposition"] = letters(x) if isinstance(x, bytes) else str(x or "")
    return line.get_content_disposition() or "", {"filename": words(line.get_filename() or "")}


def parts(tree: Any, at: str = "") -> Iterator[Part]:
    """The parts of a message that hold something, out of its BODYSTRUCTURE."""
    if not isinstance(tree, list) or not tree:
        return
    if isinstance(tree[0], list):
        for i, x in enumerate((x for x in tree if isinstance(x, list) and x and (isinstance(x[0], list) or len(x) >= 7)), 1):
            yield from parts(x, f"{at}.{i}" if at else str(i))
        return
    if len(tree) < 7:
        return
    kind, sub, given, cid, _, how, size, *rest = tree
    type_ = f"{_said(kind)}/{_said(sub)}".lower()
    skip = 1 if type_.startswith("text/") else 3 if type_ == "message/rfc822" else 0  # its lines; its own head, its own parts and its lines
    more = rest[skip + 1:]  # past the digest
    (how_shown, shown), own = _shown(more[0] if more else None), _pairs(given)
    name = shown.get("filename") or own.get("name") or ""
    away = how_shown == "attachment"
    text = type_ in ("text/plain", "text/html")
    yield Part(at or "1", type_, int(_said(size)) if _said(size).isdigit() else 0, _said(how).lower(), own.get("charset", ""), name or (f"{sub_name(type_)}" if away or not text else ""),
               _said(cid).strip("<>"), away or not text or bool(name))


def sub_name(type_: str) -> str:
    """A name for a file that has none."""
    return {"message/rfc822": "message.eml", "text/calendar": "invite.ics"}.get(type_, f"{type_.partition('/')[0]}.{re.sub(r'[^a-z0-9]', '', type_.partition('/')[2]) or 'bin'}")


def readable(all_: Iterable[Part]) -> tuple[list[Part], list[Part]]:
    """Of a message's parts those that say what it says, as plain text and as a page."""
    some = [p for p in all_ if not p.file and p.size]
    return [p for p in some if p.type == "text/plain"][:10], [p for p in some if p.type == "text/html"][:10]


# ── a page as text ────────────────────────────────────────────────────────

_LINE = frozenset("address article blockquote br dd div dl dt fieldset figure footer form h1 h2 h3 h4 h5 h6 header hr li main nav ol p pre section table tr ul".split())
_NOT = frozenset("head script style template title noscript svg".split())  # what is in these is not read
_ALONE = frozenset("area base br col embed hr img input link meta source track wbr".split())


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.links: list[list[str]] = []
        self.deep = 0
        self.link: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _NOT:
            self.deep += 1
        elif tag in _LINE:
            self.out.append("\n")
        elif tag in ("td", "th"):
            self.out.append(" ")
        if tag == "a" and not self.deep:
            to = (dict(attrs).get("href") or "").strip()
            self.link = ["", to] if re.match(r"https?://", to, re.I) else None
            if self.link:
                self.links.append(self.link)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _LINE:
            self.out.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _NOT and tag not in _ALONE:
            self.deep = max(0, self.deep - 1)
        elif tag in _LINE:
            self.out.append("\n")
        if tag == "a":
            self.link = None

    def handle_data(self, data: str) -> None:
        if not self.deep:
            said = re.sub(r"\s+", " ", data)
            self.out.append(said)
            if self.link:
                self.link[0] += said


def _read(page: str) -> _Reader:
    r = _Reader()
    try:
        r.feed(page)
        r.close()
    except (AssertionError, ValueError, RecursionError):
        pass  # what was read up to there
    return r


def text_of(page: str) -> str:
    """What a page says, line by line, without its markup."""
    return tidy("".join(_read(page).out))


def links_of(page: str, most: int = 40) -> list[dict[str, str]]:
    """Where a page leads, by the words that lead there; each place once."""
    out: dict[str, str] = {}
    for said, to in _read(page).links:
        out.setdefault(to[:2000], re.sub(r"\s+", " ", said).strip()[:200])
    return [{"text": v, "href": k} for k, v in list(out.items())[:most]]


def tidy(text: str) -> str:
    """Without the letters nobody sees, the spaces at the ends of lines and more than one empty line together."""
    text = re.sub("[\u200b-\u200f\u2028-\u202e\u2060\ufeff\u00ad\u034f]", "", text.replace("\r\n", "\n").replace("\r", "\n")).replace("\u00a0", " ")
    return composed(re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t\f\v]+(?=\n|$)", "", text))).strip().replace("\0", "")
