"""The web server of the dashboard. Answers only this PC, and only a browser that has the key."""

from __future__ import annotations

import logging
import secrets
import socket
import socketserver
from collections.abc import Callable, Mapping
from contextlib import suppress
from email.parser import BytesParser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Protocol
from urllib.parse import parse_qsl

from harness.api.dashboard.app import Dashboard, Response
from harness.api.dashboard.demo import Demo
from harness.storage import Database

logger = logging.getLogger(__name__)

_OPEN = "/open/"
_HEADERS = {
    # The pages quote emails, so nothing in them may run or load, even if escaping has a mistake.
    "Content-Security-Policy": "default-src 'none'; style-src 'self'; font-src 'self'; form-action 'self'; "
    "base-uri 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",  # no copy of the pages on the disk
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


def _new_address() -> str:
    """All of 127.x.x.x is this PC. Browsers send cookies to every port of an address, so on 127.0.0.1 any
    other local program with a web page could get the key."""
    return ".".join(["127", *(str(1 + secrets.randbelow(254)) for _ in range(3))])


class App(Protocol):
    """What the server shows. It gets only requests of a browser that has the key."""

    max_form_bytes: int

    def get(self, target: str) -> Response: ...

    def takes(self, target: str) -> bool:
        """Whether a form can be sent there."""
        ...

    def post(self, target: str, form: Mapping[str, str]) -> Response: ...

    def message(self, title: str, text: str) -> str:
        """A page that says why there is no other one."""
        ...


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, reuse would let another program listen on the same port.
    allow_reuse_address = False

    def __init__(self, app: App) -> None:
        self.app = app
        self.key = secrets.token_urlsafe(32)
        super().__init__((_new_address(), 0), _Handler)  # 0: any free port

    @property
    def url(self) -> str:
        """The link that lets a browser in. Holds the key, so never log it."""
        return f"http://{self.host}{_OPEN}{self.key}"

    @property
    def host(self) -> str:
        """Address and port, as browsers send them in the Host header."""
        return f"{self.server_name}:{self.server_port}"

    @property
    def cookie(self) -> str:
        return f"harness_{self.server_port}"

    def server_bind(self) -> None:
        if exclusive := getattr(socket, "SO_EXCLUSIVEADDRUSE", None):  # Windows only
            self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        socketserver.TCPServer.server_bind(self)  # HTTPServer would look the host name up first
        self.server_name, self.server_port = str(self.server_address[0]), self.server_address[1]

    def handle_error(self, request: Any, client_address: Any) -> None:
        """A closed browser tab ends here. The default prints a traceback."""
        logger.debug("dashboard connection ended early")


class DashboardServer(LocalServer):
    def __init__(self, database: Database, demo: Demo | None = None) -> None:
        super().__init__(Dashboard(database, demo))


class _Handler(BaseHTTPRequestHandler):
    server: LocalServer
    timeout = 10  # seconds, so a silent connection does not keep its thread

    def do_GET(self) -> None:
        if not self._host_is_ours():
            return
        if self.path.startswith(_OPEN) and self._is_key(self.path.removeprefix(_OPEN)):
            cookie = f"{self.server.cookie}={self.server.key}; Path=/; HttpOnly; SameSite=Strict"
            self._send(Response(303, location="/"), cookie)
        elif self._has_key():
            self._send(self.server.app.get(self.path))

    def do_POST(self) -> None:
        if not self._host_is_ours() or not self._has_key():
            self._drop_form()
            return
        app, length = self.server.app, self.headers.get("Content-Length", "0")
        if not app.takes(self.path) or not length.isascii() or not length.isdigit():
            self._refuse(400, "The harness does not know this request.")
            self._drop_form()
        elif len(length) > 9 or int(length) > app.max_form_bytes:
            self._refuse(413, "That text is too long.")
            self._drop_form()
        else:
            kind = self.headers.get("Content-Type", "")
            self._send(app.post(self.path, _read_form(kind, self.rfile.read(int(length)))))

    def _drop_form(self) -> None:
        """Reads what the browser still sends after a refusal. Closing with unread text in the connection makes
        Windows drop it, together with the answer. At most as much as a real form."""
        length = self.headers.get("Content-Length", "0")
        if length.isascii() and length.isdigit() and len(length) <= 9:
            with suppress(OSError):  # the browser has gone, or sends nothing
                self.rfile.read(min(int(length), self.server.app.max_form_bytes))

    def _host_is_ours(self) -> bool:
        """A website can point its own name at this PC, and would then count as the same site."""
        if self.headers.get("Host") == self.server.host:
            return True
        self._refuse(403, "Use the link that the harness printed.")
        return False

    def _has_key(self) -> bool:
        # Not `SimpleCookie`: it gives up on all cookies if one from another program is odd.
        for cookie in self.headers.get("Cookie", "").split(";"):
            name, _, value = cookie.strip().partition("=")
            if name == self.server.cookie and self._is_key(value):
                return True
        self._refuse(403, "Use the link that the harness printed. It changes at every start.")
        return False

    def _is_key(self, text: str) -> bool:
        return secrets.compare_digest(text.encode(errors="replace"), self.server.key.encode())

    def _refuse(self, status: int, text: str) -> None:
        self._send(Response(status, self.server.app.message("Not available", text)))

    def _send(self, response: Response, cookie: str | None = None) -> None:
        body = response.body
        if isinstance(body, str):
            body = body.encode(errors="replace")
        self.send_response(response.status)
        for name, value in _HEADERS.items():
            self.send_header(name, value)
        self.send_header("Content-Type", response.content_type)
        self.send_header("Content-Length", str(len(body)))
        if response.location:
            self.send_header("Location", response.location)
        if response.save_as:
            self.send_header("Content-Disposition", f'attachment; filename="{response.save_as}"')
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def version_string(self) -> str:
        return "local-harness"

    def log_message(self, format: str, *args: object) -> None:
        """No log lines: an address holds the key or a run ID."""


def _read_form(content_type: str, body: bytes) -> dict[str, str]:
    """Browsers send a form with a file in parts. A file counts as the text in it."""
    if not content_type.startswith("multipart/form-data"):
        return dict(parse_qsl(body.decode(errors="replace")))
    head = f"Content-Type: {content_type}\r\n\r\n".encode(errors="replace")
    form = dict[str, str]()
    for part in BytesParser(policy=HTTP).parsebytes(head + body).iter_parts():
        name = part.get_param("name", header="content-disposition")
        content = part.get_payload(decode=True)
        if isinstance(name, str) and isinstance(content, bytes):
            form[name] = content.decode(errors="replace")
    return form


def serve(database: Database, opened: Callable[[str], None], *, demo: bool = False) -> None:
    """Run until Ctrl+C. `opened` gets the link once the server listens. `demo` first replaces all records
    in the database with made-up ones."""
    samples = Demo(database) if demo else None
    if samples:
        samples.fill()
    with DashboardServer(database, samples) as server:
        opened(server.url)
        server.serve_forever()
