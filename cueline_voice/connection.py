"""How local programs find the running server, and make sure that it is the real one."""

import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import subprocess
import threading
from http.client import HTTPConnection, HTTPException, HTTPResponse
from typing import Any

from cueline_voice.data import data_dir

API_VERSION = "1"
FIND_SECONDS = 5
REQUEST_SECONDS = 1800  # a long text behind three others


def publish(url: str, token: str) -> None:
    """Write server.json for local programs of this user."""
    # A new file each time: an old one could give access to other accounts,
    # and readers never see half of it.
    path = data_dir() / "server.json"
    new = path.with_name("server.json.new")
    new.unlink(missing_ok=True)
    new.touch()
    # Only the owner may read it; set before the token is written.
    icacls = os.path.join(os.environ["SYSTEMROOT"], "System32", "icacls.exe")
    subprocess.run(
        [icacls, new, "/inheritance:r", "/grant:r", "*S-1-3-4:F"],
        check=True,
        capture_output=True,
        timeout=30,
    )
    new.write_text(
        json.dumps({"url": url, "token": token, "apiVersion": API_VERSION}), encoding="utf-8"
    )
    new.replace(path)


def prove(token: str, nonce: str) -> str:
    """Show that the server knows the token without sending it."""
    return hmac.new(token.encode(), nonce.encode(), hashlib.sha256).hexdigest()


def find_server() -> tuple[str, str] | None:
    """Return address and token of the running server, or None.

    The token is sent only after the server proves that it knows it.
    """
    try:
        info = json.loads((data_dir() / "server.json").read_text(encoding="utf-8"))
        url, token, nonce = info["url"], info["token"], secrets.token_urlsafe(24)
        proof = json.loads(_ask_identity(url, nonce))["proof"]
        return (url, token) if hmac.compare_digest(proof, prove(token, nonce)) else None
    except (OSError, HTTPException, ValueError, KeyError, TypeError, RecursionError):
        return None  # nothing listens there, or another program answered


def request(
    server: tuple[str, str], path: str, body: dict[str, Any] | None = None
) -> HTTPResponse:
    """Open a request to a server from find_server; the caller reads the response."""
    url, token = server
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    connection = _connect(url, REQUEST_SECONDS)
    try:
        connection.request(
            "GET" if body is None else "POST",
            path,
            None if body is None else json.dumps(body).encode(),
            headers,
        )
        return connection.getresponse()
    except BaseException:
        connection.close()
        raise


def _ask_identity(url: str, nonce: str) -> bytes:
    connection = _connect(url, FIND_SECONDS)
    connection.connect()
    # The socket timeout restarts with every byte; this limits the whole answer.
    deadline = threading.Timer(FIND_SECONDS, _cut_off, [connection.sock])
    deadline.start()
    try:
        connection.request("GET", f"/health?nonce={nonce}")
        return connection.getresponse().read(4096)
    finally:
        deadline.cancel()
        connection.close()


def _cut_off(connection: socket.socket) -> None:
    with contextlib.suppress(OSError):  # it may be closed already
        connection.shutdown(socket.SHUT_RDWR)


def _connect(url: str, timeout: float) -> HTTPConnection:
    # Straight to this computer: no proxy, no redirects and no other address from server.json.
    address = re.fullmatch(r"http://127\.0\.0\.1:([0-9]{1,5})", url)
    if not address:
        raise ValueError("not a local address")
    return HTTPConnection("127.0.0.1", int(address[1]), timeout=timeout)
