"""A mailbox read over IMAP (RFC 3501, 9051), and never written to (docs/mail.md).

    with Mailbox(host, port, login, password) as m:
        m.folders()                          [Folder(raw, name, special)]: what there is; `special`: all, junk, trash … (RFC 6154)
        m.open(raw)                          Opened(validity, next, many): a folder, to be read
        m.found(low, high, since)            the numbers (UIDs) of the messages there from a day on
        m.asked("1,5:9", "UID FLAGS")        {number: {"FLAGS": […], …}}: what is asked of them
        m.pieces(number, "2", size)          a part of one, a piece at a time

Nothing here can change a mailbox. A folder is opened with EXAMINE, which has the server refuse any change; what is not in
READS is not sent, whoever asks; and a message is asked for with PEEK, so that it stays as unread as it was.

A connection is always encrypted, to a server whose certificate is its name's: port 993, or 143 with STARTTLS before anything
is said. What the person wrote as the server leads out of this host, never into it or to its neighbours, unless the site names
such a server itself (`may`).
"""

from __future__ import annotations

import base64
import imaplib
import ipaddress
import re
import socket
import ssl
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from typing import Any

PORTS = {993: "tls", 143: "starttls"}
READS = {"CAPABILITY", "STARTTLS", "LOGIN", "AUTHENTICATE", "LIST", "EXAMINE", "UID", "LOGOUT"}
OF_UID = {"SEARCH", "FETCH"}
MARKS = re.compile(r"\bBODY\[|\bRFC822(?!\.(?:SIZE|HEADER))|\bBINARY\[", re.I)  # what would mark a message as read, were it not only looked at
WAIT = 30.0  # seconds for an answer
LINE = 10_000_000  # letters one line of an answer may have: a folder's numbers come on one
SPECIAL = {"\\all": "all", "\\junk": "junk", "\\trash": "trash", "\\drafts": "drafts", "\\sent": "sent", "\\flagged": "flagged", "\\important": "important", "\\archive": "archive"}
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
PIECE = 1 << 20
ANSWER = 128 << 20  # bytes a server may say to one command: a server is whatever a person names, and says how much it is about to say

imaplib._MAXLINE = max(imaplib._MAXLINE, LINE)  # type: ignore[attr-defined]


class ImapError(RuntimeError):
    """The mailbox was not read. `kind`: refused (the name or the password) · away (the server, or the way to it) · odd (what it
    said) — the first is the person's to mend, the second passes."""

    def __init__(self, kind: str, why: str = ""):
        super().__init__(why or kind)
        self.kind = kind


class ReadOnly(RuntimeError):
    """A command that is not one of reading. It was not sent."""


# ── where a server is ─────────────────────────────────────────────────────


def _outside(address: str) -> bool:
    ip = ipaddress.ip_address(address.partition("%")[0])
    return ip.is_global and not ip.is_multicast


def reached(host: str, port: int, may: Callable[[str], bool] = lambda host: False) -> list[tuple[Any, ...]]:
    """Where a name leads, of the addresses that are outside (or of any, for a server the site itself names)."""
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as e:
        raise ImapError("away", f"{host}: {e}") from e
    out = [(family, to) for family, _, _, _, to in found if may(host) or _outside(str(to[0]))]
    if not out:
        raise ImapError("inside", host)
    return out


class _Client(imaplib.IMAP4):
    """imaplib's, which goes where it is told, and says nothing that is not a reading."""

    def __init__(self, host: str, port: int, to: list[tuple[Any, ...]], tls: ssl.SSLContext):
        self._to, self._tls, self._came = to, tls, 0
        super().__init__(host, port, WAIT)

    def _create_socket(self, timeout: float | None) -> socket.socket:
        last: OSError | None = None
        for family, to in self._to:
            sock = socket.socket(family, socket.SOCK_STREAM)
            try:
                sock.settimeout(timeout)
                sock.connect(to)
                return self._tls.wrap_socket(sock, server_hostname=self.host) if PORTS[self.port] == "tls" else sock
            except OSError as e:
                sock.close()
                last = e
        raise last or OSError(f"{self.host}: nowhere to go")

    def _command(self, name: str, *args: Any) -> Any:
        said = " ".join(a if isinstance(a, str) else bytes(a).decode("latin-1") for a in args if a is not None) if name == "UID" else ""
        if name not in READS or (name == "UID" and (said.split(" ", 1)[0].upper() not in OF_UID or MARKS.search(said))):
            raise ReadOnly(f"{name} {said}"[:80])
        self._came = 0
        return super()._command(name, *args)

    def _weigh(self, n: int) -> None:
        self._came += n
        if self._came > ANSWER:
            raise self.abort(f"an answer of more than {ANSWER >> 20} MB")

    def read(self, size: int) -> bytes:
        self._weigh(size)
        return super().read(size)

    def readline(self) -> bytes:
        line = super().readline()
        self._weigh(len(line))
        return line


# ── what a server says ────────────────────────────────────────────────────

_WORDS = re.compile(rb'\s*(?:([()])|"((?:[^"\\]|\\.)*)"|((?:[^\s()"\[\]]|\[[^\]]*\])+))', re.S)


def _tokens(said: Iterable[Any]) -> Iterator[Any]:
    """The words of an answer: "(", ")", None for NIL, bytes for a text, str for a name. imaplib gives an answer in the pieces it came
    in, a text that was counted out ({12}) beside the words before it."""
    for piece in said:
        words, counted = piece if isinstance(piece, tuple) else (piece, None)
        if words is None:
            continue
        if counted is not None:
            words = re.sub(rb"~?\{\d+\+?\}\s*$", b"", words)
        at = 0
        while at < len(words):
            m = _WORDS.match(words, at)
            if not m:
                if not words[at:].strip():
                    break
                raise ImapError("odd", words[at:at + 80].decode("latin-1"))
            at = m.end()
            if m[1]:
                yield m[1].decode()
            elif m[2] is not None:
                yield re.sub(rb"\\(.)", rb"\1", m[2], flags=re.S)
            else:
                yield None if m[3].upper() == b"NIL" else m[3].decode("latin-1")
        if counted is not None:
            yield bytes(counted)


def _lists(tokens: Iterable[Any]) -> list[Any]:
    """Words with their brackets, as lists in lists."""
    out: list[Any] = []
    deep = [out]
    for x in tokens:
        if x == "(":
            deep[-1].append([])
            deep.append(deep[-1][-1])
        elif x == ")":
            if len(deep) == 1:
                raise ImapError("odd", "a bracket that was not opened")
            deep.pop()
        else:
            deep[-1].append(x)
    if len(deep) > 1:
        raise ImapError("odd", "a bracket that was not closed")
    return out


def answers(said: Iterable[Any]) -> dict[int, dict[str, Any]]:
    """Of a FETCH: by each message's number (its UID), what was asked. What a server says of others unasked is passed over."""
    out: dict[int, dict[str, Any]] = {}
    for x in _lists(_tokens(said)):
        if not isinstance(x, list) or len(x) % 2:
            continue
        one = {str(k).upper(): v for k, v in zip(x[::2], x[1::2]) if isinstance(k, str)}
        if str(one.get("UID", "")).isdigit():
            out.setdefault(int(one["UID"]), {}).update(one)
    return out


def plain(name: bytes | str) -> str:
    """A folder's name as a person reads it: on the wire it is in the UTF-7 of RFC 3501 §5.1.3 (or, in newer servers, UTF-8)."""
    text = name.decode("utf-8", "replace") if isinstance(name, bytes) else name

    def one(m: re.Match[str]) -> str:
        if not m[1]:
            return "&"
        coded = m[1].replace(",", "/")
        try:
            return base64.b64decode(coded + "=" * (-len(coded) % 4)).decode("utf-16-be")
        except (ValueError, UnicodeDecodeError):
            return m[0]
    return re.sub(r"&([A-Za-z0-9+,]*)-", one, text)


@dataclass(frozen=True)
class Folder:
    raw: str  # as the server calls it
    name: str
    special: str = ""


@dataclass(frozen=True)
class Opened:
    validity: int  # its numbers hold while this stays the same
    next: int  # the number the next message will have, or one below which all are; 0: it did not say
    many: int


def _quoted(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def day(d: date) -> str:
    return f"{d.day}-{MONTHS[d.month - 1]}-{d.year}"


def ranges(numbers: Iterable[int]) -> str:
    """Numbers as the protocol writes many: 1,5:9."""
    out: list[list[int]] = []
    for n in sorted(set(numbers)):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ",".join(str(a) if a == b else f"{a}:{b}" for a, b in out)


class Mailbox:
    """`tls`: whose certificates are believed (the system's, unless a test says otherwise)."""

    def __init__(self, host: str, port: int, login: str, password: str, *, may: Callable[[str], bool] = lambda host: False, tls: ssl.SSLContext | None = None):
        if port not in PORTS:
            raise ImapError("port", str(port))
        if any(ord(c) < 32 or ord(c) == 127 for c in login + password):
            raise ImapError("refused", "a letter that cannot be in a name or a password")
        tls = tls or ssl.create_default_context()
        try:
            self._c = _Client(host, port, reached(host, port, may), tls)
            if PORTS[port] == "starttls":
                self._c.starttls(tls)
        except ssl.SSLCertVerificationError as e:
            raise ImapError("certificate", e.verify_message) from e
        except (OSError, imaplib.IMAP4.error, EOFError) as e:
            raise ImapError("away", f"{host}: {e}") from e
        try:
            self._sign_in(login, password)
        except BaseException:
            self.close()
            raise

    def _sign_in(self, login: str, password: str) -> None:
        c = self._c
        try:
            if "LOGINDISABLED" in c.capabilities or not (login + password).isascii():
                if "AUTH=PLAIN" not in c.capabilities:
                    raise ImapError("way", " ".join(x for x in c.capabilities if x.startswith("AUTH=")))
                c.authenticate("PLAIN", lambda _: f"\0{login}\0{password}".encode())
            else:
                ok, said = c._simple_command("LOGIN", _quoted(login), _quoted(password))  # type: ignore[attr-defined]
                if ok != "OK":
                    raise imaplib.IMAP4.error(said[-1])
                c.state = "AUTH"
        except imaplib.IMAP4.abort as e:
            raise ImapError("away", str(e)) from e
        except imaplib.IMAP4.error as e:
            why = e.args[0] if e.args else ""
            text = why.decode("utf-8", "replace") if isinstance(why, bytes) else str(why)
            raise ImapError("away" if re.search(r"\[(UNAVAILABLE|INUSE|LIMIT|SERVERBUG)\]", text, re.I) else "refused", text[:300]) from e
        except (OSError, EOFError) as e:
            raise ImapError("away", str(e)) from e

    def __enter__(self) -> Mailbox:
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def close(self) -> None:
        try:
            self._c.logout()
        except (OSError, imaplib.IMAP4.error, EOFError, ReadOnly):
            try:
                self._c.shutdown()
            except OSError:
                pass

    def _said(self, ask: Callable[[], tuple[str, list[Any]]]) -> list[Any]:
        try:
            ok, said = ask()
        except (OSError, EOFError, imaplib.IMAP4.abort) as e:
            raise ImapError("away", str(e)) from e
        except imaplib.IMAP4.error as e:
            raise ImapError("odd", str(e)[:300]) from e
        if ok != "OK":
            raise ImapError("odd", b" ".join(x for x in said if isinstance(x, bytes)).decode("utf-8", "replace")[:300])
        return said

    def folders(self) -> list[Folder]:
        """The folders that hold messages."""
        out = []
        for line in self._said(lambda: self._c.list('""', '"*"')):
            if line is None:
                continue
            got = _lists(_tokens([line]))
            if len(got) < 3 or not isinstance(got[0], list):
                continue
            flags = {str(x).lower() for x in got[0]}
            if flags & {"\\noselect", "\\nonexistent"}:
                continue
            raw = got[2].decode("utf-8", "replace") if isinstance(got[2], bytes) else str(got[2])
            out.append(Folder(raw, plain(raw), next((SPECIAL[x] for x in SPECIAL if x in flags), "")))
        return out

    def open(self, raw: str) -> Opened:
        said = self._said(lambda: self._c.select(_quoted(raw).encode(), readonly=True))

        def one(name: str) -> int:
            got = self._c.response(name)[1]
            m = re.search(rb"\d+", got[-1]) if got and got[-1] else None
            return int(m[0]) if m else 0
        return Opened(one("UIDVALIDITY"), one("UIDNEXT"), int(said[0] or 0))

    def found(self, low: int, high: int | None = None, since: date | None = None) -> list[int]:
        """The numbers from `low` to `high` (none: to the last) of the messages that came on that day or after it."""
        asked = f"UID {low}:{high or '*'}" + (f" SINCE {day(since)}" if since else "")
        said = self._said(lambda: self._c.uid("SEARCH", asked))
        got = {int(n) for x in said if x for n in x.split()}
        return sorted(n for n in got if n >= low and (high is None or n <= high))  # `9:*` is the last one too, though it is before 9

    def last(self) -> int:
        """The number of the last message, for a server that did not say the next."""
        return max(self.found(1), default=0)

    def asked(self, numbers: str, what: str) -> dict[int, dict[str, Any]]:
        return answers(self._said(lambda: self._c.uid("FETCH", numbers, f"({what})"))) if numbers else {}

    def pieces(self, number: int, part: str, piece: int = PIECE) -> Iterator[bytes]:
        """A part of a message as it was sent, a piece at a time."""
        at = 0
        while True:
            got = self.asked(str(number), f"UID BODY.PEEK[{part}]<{at}.{piece}>").get(number, {})
            some = next((v for k, v in got.items() if k.startswith("BODY[")), None)
            if some is None and not at:
                raise ImapError("gone")
            if some:
                yield some
            if not some or len(some) < piece:
                return
            at += len(some)
