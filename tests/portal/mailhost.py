"""A mail server for the tests: IMAP4rev1 as RFC 3501 has it, over TLS, with messages that are nobody's. It says no to all that
would change a mailbox and writes down that it was asked (`wrong`); `said` is every command that came."""
from __future__ import annotations

import base64
import datetime
import email
import email.policy
import ipaddress
import re
import socket
import socketserver
import ssl
import tempfile
import threading
from dataclasses import dataclass, field
from email.message import EmailMessage
from pathlib import Path

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


@dataclass
class Message:
    raw: bytes
    came: datetime.datetime
    flags: set[str] = field(default_factory=set)


@dataclass
class Folder:
    flags: str = "\\HasNoChildren"
    validity: int = 7
    next: int = 1
    mails: dict[int, Message] = field(default_factory=dict)


def letter(subject: str, text: str = "안녕하세요.", sender: str = "누군가 <a@example.org>", to: str = "나 <me@example.com>", key: str = "", page: str = "", files: tuple = (), when: str = "Mon, 28 Dec 2026 09:00:00 +0900", **more: str) -> bytes:  # noqa: ANN001
    m = EmailMessage(policy=email.policy.SMTP)
    m["Subject"], m["From"], m["To"], m["Date"], m["Message-ID"] = subject, sender, to, when, f"<{key or abs(hash((subject, text)))}@example.org>"
    for k, v in more.items():
        m[k.replace("_", "-")] = v
    m.set_content(text)
    if page:
        m.add_alternative(page, subtype="html")
    for name, type_, data in files:
        m.add_attachment(data, *type_.split("/"), filename=name)
    return m.as_bytes()


def _q(x: str | None) -> str:
    return "NIL" if x is None else '"' + x.replace("\\", "\\\\").replace('"', '\\"') + '"'


def structure(m: email.message.Message) -> str:
    if m.is_multipart() and m.get_content_maintype() == "multipart":
        return "(" + "".join(structure(p) for p in m.get_payload()) + f" {_q(m.get_content_subtype().upper())} NIL NIL NIL)"
    raw = m.get_payload()
    raw = raw if isinstance(raw, str) else "".join(x.as_string() for x in raw)
    body = raw.encode("utf-8", "surrogateescape")
    given = [x for k, v in (m.get_params(failobj=[], unquote=True)[1:]) for x in (k.upper(), v if isinstance(v, str) else email.utils.collapse_rfc2231_value(v))]
    shown = m.get_content_disposition()
    name = m.get_filename()
    disp = "NIL" if not shown else f"({_q(shown.upper())} " + (f'("FILENAME*" {_q("utf-8" + chr(39) * 2 + "".join(f"%{b:02X}" for b in name.encode()))})' if name else "NIL") + ")"
    main, sub = m.get_content_maintype(), m.get_content_subtype()
    out = f"({_q(main.upper())} {_q(sub.upper())} " + ("(" + " ".join(_q(x) for x in given if x.isascii()) + ")" if given and all(x.isascii() for x in given) else "NIL")
    out += f" {_q(m.get('Content-ID'))} NIL {_q((m.get('Content-Transfer-Encoding') or '7BIT').upper())} {len(body)}"
    if main == "text":
        out += f" {body.count(b'\n')}"
    return out + f" NIL {disp} NIL NIL)"


def part_of(m: email.message.Message, at: str) -> bytes:
    if m.is_multipart():
        for i in at.split("."):
            m = m.get_payload()[int(i) - 1]
    return m.get_payload().encode("utf-8", "surrogateescape")


class Host:
    """`folders`: by name; `password`: of the one login."""

    def __init__(self, login: str = "me@example.com", password: str = "app pass word", starttls: bool = False, names: tuple[str, ...] = ()):
        self.login, self.password, self.starttls = login, password, starttls
        self.folders: dict[str, Folder] = {"INBOX": Folder()}
        self.said: list[str] = []
        self.wrong: list[str] = []
        self.plain_only = False
        self.dead = False
        d = Path(tempfile.mkdtemp(prefix="mailhost-"))
        self.cert = d / "cert.pem"
        _certificate(self.cert, names)
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(self.cert)
        self.trust = ssl.create_default_context(cafile=str(self.cert))
        host = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                try:
                    _Talk(host, self.request).go()
                except (OSError, ssl.SSLError, ValueError):
                    pass

        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = daemon_threads = True
        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def add(self, raw: bytes, folder: str = "INBOX", came: str = "2026-12-28", flags: tuple[str, ...] = ()) -> int:
        f = self.folders[folder]
        n = f.next
        f.mails[n] = Message(raw, datetime.datetime.fromisoformat(came).replace(hour=9, tzinfo=datetime.timezone.utc), set(flags))
        f.next += 1
        return n


def _certificate(to: Path, names: tuple[str, ...]) -> None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(x509.oid.NameOID.COMMON_NAME, "mail.example.com")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=3650)).add_extension(x509.SubjectAlternativeName([*map(x509.DNSName, ("mail.example.com", *names)), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
            .add_extension(x509.BasicConstraints(True, None), True).sign(key, hashes.SHA256()))
    to.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()) + cert.public_bytes(serialization.Encoding.PEM))


class _Talk:
    def __init__(self, host: Host, sock: socket.socket):
        self.h, self.sock = host, sock
        if not host.starttls:
            self.sock = host.tls.wrap_socket(sock, server_side=True)
        self.f = self.sock.makefile("rb")
        self.folder: Folder | None = None

    def put(self, *lines: str | bytes) -> None:
        self.sock.sendall(b"".join((x.encode() if isinstance(x, str) else x) + b"\r\n" for x in lines))

    def go(self) -> None:
        self.put("* OK here")
        while line := self.f.readline():
            if self.h.dead:
                return
            tag, _, rest = line.decode().rstrip("\r\n").partition(" ")
            self.h.said.append(rest)
            name, _, rest = rest.partition(" ")
            how = getattr(self, "do_" + name.lower(), None)
            if name.upper() == "UID":
                sub, _, rest = rest.partition(" ")
                how = getattr(self, "uid_" + sub.lower(), None)
            if not how:
                self.h.wrong.append(line.decode().strip())
                self.put(f"{tag} BAD that is no reading")
                continue
            if how(tag, rest) is False:
                return

    def caps(self) -> str:
        return "IMAP4rev1" + (" STARTTLS LOGINDISABLED" if self.h.starttls and not isinstance(self.sock, ssl.SSLSocket) else " AUTH=PLAIN") + (" LOGINDISABLED" if self.h.plain_only else "")

    def do_capability(self, tag: str, rest: str) -> None:
        self.put(f"* CAPABILITY {self.caps()}", f"{tag} OK done")

    def do_starttls(self, tag: str, rest: str) -> None:
        self.put(f"{tag} OK go on")
        self.sock = self.h.tls.wrap_socket(self.sock, server_side=True)
        self.f = self.sock.makefile("rb")

    def _in(self, tag: str, login: str, password: str) -> None:
        self.put(f"{tag} OK in" if (login, password) == (self.h.login, self.h.password) else f"{tag} NO [AUTHENTICATIONFAILED] Invalid credentials (Failure)")

    def do_login(self, tag: str, rest: str) -> None:
        login, password = (re.sub(r"\\(.)", r"\1", x) for x in re.findall(r'"((?:[^"\\]|\\.)*)"', rest))
        self._in(tag, login, password)

    def do_authenticate(self, tag: str, rest: str) -> None:
        self.put("+ ")
        _, login, password = base64.b64decode(self.f.readline()).decode().split("\0")
        self._in(tag, login, password)

    def do_list(self, tag: str, rest: str) -> None:
        self.put(*(f'* LIST ({f.flags}) "/" "{name}"' for name, f in self.h.folders.items()), f"{tag} OK done")

    def do_examine(self, tag: str, rest: str) -> None:
        self.folder = self.h.folders.get(rest.strip('"'))
        if not self.folder:
            self.put(f"{tag} NO there is none")
            return
        self.put(f"* {len(self.folder.mails)} EXISTS", "* 0 RECENT", "* FLAGS (\\Seen \\Flagged)", f"* OK [UIDVALIDITY {self.folder.validity}] valid", f"* OK [UIDNEXT {self.folder.next}] next", f"{tag} OK [READ-ONLY] open")

    def _numbers(self, said: str) -> list[int]:
        assert self.folder
        last, out = max(self.folder.mails, default=0), []
        for x in said.split(","):
            a, _, b = x.partition(":")
            lo, hi = (int(last if y == "*" else y) for y in (a, b or a))
            out += [n for n in self.folder.mails if min(lo, hi) <= n <= max(lo, hi)]
        return sorted(set(out))

    def uid_search(self, tag: str, rest: str) -> None:
        m = re.fullmatch(r"UID (\S+)(?: SINCE (\d+)-(\w{3})-(\d{4}))?", rest)
        assert m and self.folder, rest
        some = self._numbers(m[1])
        if m[2]:
            day = datetime.date(int(m[4]), MONTHS.index(m[3]) + 1, int(m[2]))
            some = [n for n in some if self.folder.mails[n].came.date() >= day]
        self.put(f"* SEARCH {' '.join(map(str, some))}".rstrip(), f"{tag} OK done")

    def uid_fetch(self, tag: str, rest: str) -> None:
        assert self.folder
        said, _, what = rest.partition(" ")
        asked = re.findall(r"[A-Z0-9.]+(?:\[[^\]]*\](?:<\d+\.\d+>)?)?", what.strip("()"))
        for i, n in enumerate(self.folder.mails, 1):
            if n not in self._numbers(said):
                continue
            x = self.folder.mails[n]
            m = email.message_from_bytes(x.raw, policy=email.policy.compat32)
            out = b""
            for a in asked:
                if a == "UID":
                    out += f" UID {n}".encode()
                elif a == "FLAGS":
                    out += f" FLAGS ({' '.join(sorted(x.flags))})".encode()
                elif a == "INTERNALDATE":
                    out += f' INTERNALDATE "{x.came.day:2d}-{MONTHS[x.came.month - 1]}-{x.came:%Y %H:%M:%S} +0000"'.encode()
                elif a == "RFC822.SIZE":
                    out += f" RFC822.SIZE {len(x.raw)}".encode()
                elif a == "BODYSTRUCTURE":
                    out += f" BODYSTRUCTURE {structure(m)}".encode()
                elif g := re.fullmatch(r"BODY\.PEEK\[HEADER\.FIELDS \(([^)]*)\)\]", a):
                    names = g[1].split()
                    head = b"".join(x + b"\r\n" for x in re.split(rb"\r\n(?![ \t])", x.raw.partition(b"\r\n\r\n")[0]) if x.partition(b":")[0].decode("latin-1").upper() in names) + b"\r\n"
                    out += f" BODY[HEADER.FIELDS ({g[1]})] {{{len(head)}}}\r\n".encode() + head
                elif g := re.fullmatch(r"BODY\.PEEK\[([\d.]+)\]<(\d+)\.(\d+)>", a):
                    body = part_of(m, g[1])[int(g[2]):int(g[2]) + int(g[3])]
                    out += f" BODY[{g[1]}]<{g[2]}> {{{len(body)}}}\r\n".encode() + body
                else:
                    self.h.wrong.append(rest)
            self.put(f"* {i} FETCH (".encode() + out[1:] + b")")
        self.put(f"{tag} OK done")

    def do_logout(self, tag: str, rest: str) -> bool:
        self.put("* BYE", f"{tag} OK bye")
        return False
