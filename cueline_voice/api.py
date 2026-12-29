"""The local HTTP API and the web page, only for this computer and /v1 only with the token."""

import contextlib
import hashlib
import hmac
import io
import json
import logging
import re
import secrets
import select
import shutil
import socket
import socketserver
import threading
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from cueline_voice import SAMPLE_RATE, VERSION, connection, splitter
from cueline_voice.check import Gpu
from cueline_voice.speech import BusyError, Speaker, SpeechError, SpeechRequest
from cueline_voice.voices import DEFAULT_LANGUAGE, Voice

MAX_CHARACTERS = 4096
MAX_BODY = 64 * 1024
MAX_PIECES = 100
MAX_HEADERS = 32 * 1024
MAX_CONNECTIONS = 32
READ_SECONDS = 15
CODE_SECONDS = 60
STATUS = {
    "invalid_request": 400,
    "input_too_long": 400,
    "unauthorized": 401,
    "origin_not_allowed": 403,
    "not_found": 404,
    "voice_not_found": 404,
    "method_not_allowed": 405,
    "length_required": 411,
    "body_too_large": 413,
    "host_not_allowed": 421,
    "engine_failed": 500,
    "busy": 503,
    "model_not_ready": 503,
    "unsupported_device": 503,
}
log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Limits:
    """The range of one setting; a whole default means that only whole numbers fit."""

    min: float
    max: float
    step: float
    default: float


SETTINGS = {
    "speed": Limits(0.7, 1.3, 0.05, 1.0),
    "cfg": Limits(1.0, 3.0, 0.1, 2.0),
    "steps": Limits(5, 30, 1, 10),
    "seed": Limits(0, 2**31 - 1, 1, 7000),
}


class ApiError(Exception):
    """An answer other than 200: a stable code and a message."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


def require(valid: object, message: str, code: str = "invalid_request") -> None:
    """Raise ApiError unless the condition holds."""
    if not valid:
        raise ApiError(code, message)


class HeaderReader(io.BufferedReader):
    """Ends a connection that sends more lines than any valid request has."""

    left = MAX_HEADERS

    def readline(self, size: int | None = -1, /) -> bytes:
        line = super().readline(size)
        self.left -= len(line)
        if self.left < 0:
            raise ConnectionError
        return line


class Server(ThreadingHTTPServer):
    """Holds what every request needs."""

    daemon_threads = True
    allow_reuse_address = False  # on Windows it would let another program share the port

    def __init__(
        self,
        port: int,
        voices: dict[str, Voice],
        speaker: Speaker,
        find_gpu: Callable[[], Gpu | None],
        installed: Callable[[], bool],
    ) -> None:
        super().__init__(("127.0.0.1", port), Handler)
        # Not localhost: it can also mean [::1], where another program may listen.
        self.host = f"127.0.0.1:{self.server_address[1]}"  # port 0 means any free one
        self.url = f"http://{self.host}"
        self._places = threading.BoundedSemaphore(MAX_CONNECTIONS)
        self.token = secrets.token_urlsafe(32)
        self._codes: dict[str, tuple[str, float]] = {}  # by hash: a one-time code and its end
        self.voices, self.speaker, self.installed = voices, speaker, installed
        self._find_gpu = find_gpu
        self._gpu: Gpu | None = None

    @property
    def gpu(self) -> Gpu | None:
        """The card that will speak, or None."""
        self._gpu = self._gpu or self._find_gpu()  # one that did not answer now may answer later
        return self._gpu

    def new_code(self) -> str:
        """Return a code that the page exchanges for the token, once and soon.

        The address of the page stays in the browser history, so it must not hold the token.
        """
        now = time.monotonic()
        for digest, (_, end) in list(self._codes.items()):
            if end < now:
                self._codes.pop(digest, None)
        code = secrets.token_urlsafe(32)
        self._codes[hashlib.sha256(code.encode()).hexdigest()] = code, now + CODE_SECONDS
        return code

    def use_code(self, digest: str) -> str | None:
        """Return the code with this SHA-256 if it is valid; it never is again."""
        code, end = self._codes.pop(digest, ("", 0.0))
        return code if end > time.monotonic() else None

    def server_bind(self) -> None:
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        socketserver.TCPServer.server_bind(self)  # without the slow host name lookup of HTTPServer

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self._places.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except RuntimeError:  # no memory for one more thread
            self._places.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._places.release()

    def handle_error(self, request: object, client_address: object) -> None:
        pass  # the default prints a traceback with paths; the handler logs what matters

    def service_actions(self) -> None:
        self.speaker.unload_if_idle()  # serve_forever calls this twice a second


class Handler(BaseHTTPRequestHandler):
    """One request on one connection."""

    server: Server
    protocol_version = "HTTP/1.1"
    timeout = READ_SECONDS

    def setup(self) -> None:
        super().setup()
        self.rfile: io.BufferedReader = HeaderReader(self.rfile.detach())
        # The socket timeout restarts with every byte; this limits the whole request.
        self.deadline = threading.Timer(READ_SECONDS, self._cut_off)
        self.deadline.daemon = True
        self.deadline.start()

    def finish(self) -> None:
        self.deadline.cancel()
        super().finish()

    def _cut_off(self) -> None:
        with contextlib.suppress(OSError):  # it may be closed already
            self.connection.shutdown(socket.SHUT_RDWR)

    def version_string(self) -> str:
        return "cueline-voice"

    def log_message(self, *_: object) -> None:
        pass  # request lines can hold anything, and a pipe that nobody reads would fill up

    def send_error(
        self, code: int, message: str | None = None, explain: str | None = None
    ) -> None:
        """Called by the standard library for requests that it cannot read."""
        self._send_error("invalid_request", "Bad request.", code)

    def handle_request(self) -> None:
        """Answer every method, also those that no route has."""
        try:
            self._route()
        except ApiError as error:
            self._send_error(error.code, error.message)
        except (ConnectionError, TimeoutError):  # any other OSError is ours and needs an answer
            pass
        except Exception as error:  # noqa: BLE001 - its message could hold a path or the text
            log.error("unexpected %s", type(error).__name__)
            self._send_error("engine_failed", "Internal error.")

    do_GET = do_POST = do_HEAD = handle_request  # noqa: N815 - names from the standard library
    do_OPTIONS = do_PUT = do_PATCH = do_DELETE = handle_request  # noqa: N815

    def _route(self) -> None:
        hosts = self.headers.get_all("Host", [])
        require(
            len(hosts) == 1 and hosts[0].strip() == self.server.host,
            "The Host header is not the address of this server.",
            "host_not_allowed",
        )
        origins = {origin.strip() for origin in self.headers.get_all("Origin", [])}
        require(
            origins <= {self.server.url},
            "Requests from other sites are not allowed.",
            "origin_not_allowed",
        )
        path, _, query = self.path.partition("?")
        require(
            not path.startswith("/v1") or self._authorized(),
            "A valid Authorization: Bearer token is required.",
            "unauthorized",
        )
        require(path in ROUTES, "There is nothing at this address.", "not_found")
        method, action = ROUTES[path]
        require(self.command == method, f"Use {method}.", "method_not_allowed")
        action(self, dict(urllib.parse.parse_qsl(query, keep_blank_values=True)))

    def _authorized(self) -> bool:
        scheme, _, token = self.headers.get("Authorization", "").partition(" ")
        same = hmac.compare_digest(token.encode("utf-8", "replace"), self.server.token.encode())
        return scheme.lower() == "bearer" and same

    def _page(self, _: dict[str, str]) -> None:
        # The one-time nonce allows only the script and the style of this page.
        nonce = secrets.token_urlsafe(16)
        page = Path(__file__).with_name("page.html").read_bytes()
        page = page.replace(b"CSP-NONCE", nonce.encode())
        policy = (
            f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
            "connect-src 'self'; "
            "img-src data:; media-src blob:; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        )
        self._send(
            page,
            "text/html; charset=utf-8",
            headers={"Content-Security-Policy": policy, "Referrer-Policy": "no-referrer"},
        )

    def _page_code(self, _: dict[str, str]) -> None:
        self._send_json({"code": self.server.new_code()})

    def _token(self, _: dict[str, str]) -> None:
        digest = self._read_json().get("codeHash")
        code = self.server.use_code(digest) if isinstance(digest, str) else None
        if code is None:
            raise ApiError("unauthorized", "The code is wrong, used or too old.")
        # The page sent only a hash, so a program that took over the port cannot make this proof.
        token = self.server.token
        self._send_json({"token": token, "proof": connection.prove(code, token)})

    def _identity(self, query: dict[str, str]) -> None:
        body = {"status": "ok", "version": VERSION}
        if "nonce" in query:
            nonce = query["nonce"]
            require(
                re.fullmatch(r"[A-Za-z0-9_-]{16,128}", nonce),
                "nonce must be 16 to 128 letters, digits, - or _.",
            )
            body["proof"] = connection.prove(self.server.token, nonce)
        self._send_json(body)

    def _state(self, _: dict[str, str]) -> None:
        gpu = self.server.gpu
        self._send_json(
            {
                "device": gpu and gpu.name,
                "ready": gpu is not None and self.server.installed(),
                "loaded": self.server.speaker.loaded,
                "maxCharacters": MAX_CHARACTERS,
                "settings": {name: asdict(limits) for name, limits in SETTINGS.items()},
            }
        )

    def _voices(self, _: dict[str, str]) -> None:
        self._send_json(
            {
                "voices": [
                    {
                        "id": voice.id,
                        "name": voice.name,
                        "languages": list(voice.samples),
                        "revision": voice.revision,
                        "sampleRate": SAMPLE_RATE,
                    }
                    for voice in self.server.voices.values()
                ]
            }
        )

    def _speech(self, _: dict[str, str]) -> None:
        body = self._read_json()
        text, voice_id = _text(body, "input"), _text(body, "voice")
        file_format = body.get("response_format") or "wav"
        require(
            len(text) <= MAX_CHARACTERS,
            f"input may have at most {MAX_CHARACTERS} characters.",
            "input_too_long",
        )
        pieces = splitter.chunks(text)
        require(pieces, "input has nothing to speak.")
        require(len(pieces) <= MAX_PIECES, "input splits into too many parts.", "input_too_long")
        require(file_format in ("wav", "flac"), "response_format must be wav or flac.")
        settings: Any = {name: _setting(name, body.get(name)) for name in SETTINGS}
        require(voice_id in self.server.voices, "No voice with this id.", "voice_not_found")
        voice = self.server.voices[voice_id]
        language = body.get("language")
        if language is None:
            language = DEFAULT_LANGUAGE
        elif language == "en":  # as in the voice list of 0.1.0
            language = "en-US"
        require(
            isinstance(language, str) and language in voice.samples,
            f"language must be one of {', '.join(voice.samples)}.",
        )
        require(self.server.gpu, "No supported NVIDIA GPU was found.", "unsupported_device")
        require(
            self.server.installed(),
            "The speech model is not installed. Run bootstrap.ps1.",
            "model_not_ready",
        )

        request = SpeechRequest(voice, language, tuple(pieces), file_format, **settings)
        try:
            audio = self.server.speaker.speak(request, self._client_left)
        except BusyError:
            raise ApiError(
                "busy", "Too many requests are waiting. Try again in a moment."
            ) from None
        except SpeechError as error:
            raise ApiError("engine_failed", str(error)) from None
        if audio is not None:
            self._send(audio, f"audio/{file_format}", headers={"X-Voice-Revision": voice.revision})

    def _read_json(self) -> dict[str, Any]:
        lengths = self.headers.get_all("Content-Length", [])
        valid = len(lengths) == 1 and re.fullmatch(r"[0-9]{1,18}", lengths[0])
        require(
            valid and "Transfer-Encoding" not in self.headers,
            "One Content-Length header is required.",
            "length_required",
        )
        length = int(lengths[0])
        require(
            length <= MAX_BODY, f"The body may have at most {MAX_BODY} bytes.", "body_too_large"
        )
        raw = self.rfile.read(length)
        self.deadline.cancel()
        if len(raw) < length:
            raise ConnectionError
        try:
            body = json.loads(raw)
            json.dumps(body, ensure_ascii=False).encode()  # rejects broken Unicode
        except (ValueError, RecursionError):
            body = None
        if not isinstance(body, dict) or self.headers.get_content_type() != "application/json":
            raise ApiError("invalid_request", "The body must be a JSON object.")
        return body

    def _client_left(self) -> bool:
        try:
            readable = select.select([self.connection], [], [], 0)[0]
            return bool(readable) and not self.connection.recv(1, socket.MSG_PEEK)
        except OSError:
            return True

    def _send_error(self, code: str, message: str, status: int | None = None) -> None:
        headers = {
            "busy": {"Retry-After": "5"},
            "unauthorized": {"WWW-Authenticate": "Bearer"},
        }.get(code, {})
        self._send_json(
            {"error": {"code": code, "message": message}}, status or STATUS[code], headers
        )

    def _send_json(
        self, body: dict[str, Any], status: int = 200, headers: dict[str, str] | None = None
    ) -> None:
        self._send(
            json.dumps(body, ensure_ascii=False).encode(), "application/json", status, headers
        )

    def _send(
        self,
        data: bytes,
        content_type: str,
        status: int = 200,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        common = {
            "Content-Type": content_type,
            "Content-Length": str(len(data)),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Connection": "close",
        }
        for name, value in (common | (headers or {})).items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":  # in blocks: the socket timeout counts for each one
            shutil.copyfileobj(io.BytesIO(data), self.wfile, 65536)
        # Closing with unread input resets the connection and the client could lose the answer.
        with contextlib.suppress(OSError):  # the client may have gone
            self.connection.shutdown(socket.SHUT_WR)
            self.connection.settimeout(1)
            for _ in range(64):
                if not self.connection.recv(65536):
                    break


def _text(body: dict[str, Any], name: str) -> str:
    value = body.get(name)
    if not isinstance(value, str):
        raise ApiError("invalid_request", f"{name} must be text.")
    return value


def _setting(name: str, value: Any) -> float:
    limits = SETTINGS[name]
    if value is None:
        return limits.default
    kinds = {int, type(limits.default)}  # bool is neither
    if type(value) not in kinds or not limits.min <= value <= limits.max:
        raise ApiError("invalid_request", f"{name} must be from {limits.min} to {limits.max}.")
    return float(value) if isinstance(limits.default, float) else int(value)


ROUTES = {
    "/": ("GET", Handler._page),
    "/health": ("GET", Handler._identity),
    "/token": ("POST", Handler._token),
    "/v1/page-code": ("POST", Handler._page_code),
    "/v1/health": ("GET", Handler._state),
    "/v1/audio/voices": ("GET", Handler._voices),
    "/v1/audio/speech": ("POST", Handler._speech),
}
