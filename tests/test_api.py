import contextlib
import hashlib
import hmac
import http.client
import json
import logging
import re
import socket
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from cueline_voice import api
from cueline_voice.check import Gpu
from cueline_voice.speech import BusyError, SpeechError, SpeechRequest
from cueline_voice.voices import Sample, Voice

SPEECH, VOICES, EVIL = "/v1/audio/speech", "/v1/audio/voices", "https://evil.example"
GPU = Gpu("Test GPU", 12227, "616.87", "8.9", "GPU-1")
SAMPLE = Sample(Path("cv-f1.wav"), "A purple badger values silence.")
VOICE = Voice("cv-f1", "Justyna", {"pl": SAMPLE, "de": SAMPLE, "en-US": SAMPLE}, "r1")


class FakeSpeaker:
    loaded = False

    def __init__(self):
        self.calls, self.error, self.delay, self.left = [], None, 0, []

    def speak(self, request, client_left):
        self.calls.append(request)
        time.sleep(self.delay)
        self.left.append(client_left())
        if self.error:
            raise self.error
        return b"audio"

    def unload_if_idle(self):
        self.asked_to_unload = True


class ApiCase(unittest.TestCase):
    def setUp(self):
        self.gpus, self.installed = [GPU], True
        self.speaker = FakeSpeaker()
        self.server = api.Server(
            0,
            {VOICE.id: VOICE},
            self.speaker,
            lambda: self.gpus.pop(0) if self.gpus else None,
            lambda: self.installed,
        )
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        api.log.setLevel(logging.CRITICAL)

    def request(self, method, path, body=None, headers=None, token=True):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        headers = ({"Authorization": f"Bearer {self.server.token}"} if token else {}) | (
            headers or {}
        )
        if isinstance(body, dict):
            body, headers = json.dumps(body), {"Content-Type": "application/json"} | headers
        try:
            connection.request(method, path, body, headers)
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def raw(self, data):
        with socket.create_connection(("127.0.0.1", self.port), 10) as connection:
            connection.sendall(data)
            return b"".join(iter(lambda: connection.recv(65536), b""))

    def speak(self, **fields):
        return self.request("POST", SPEECH, {"input": "Hello there.", "voice": "cv-f1"} | fields)

    def code(self, answer):
        return answer[0], json.loads(answer[2])["error"]["code"]


class AccessTests(ApiCase):
    def test_listens_only_on_loopback_and_keeps_the_port_for_itself(self):
        self.assertEqual(self.server.server_address, ("127.0.0.1", self.port))
        with socket.socket() as other:
            other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            with self.assertRaises(OSError):
                other.bind(("127.0.0.1", self.port))

    def test_host_must_be_exactly_the_local_address(self):
        port = self.port
        for host, allowed in (
            (f"127.0.0.1:{port}", True),
            (f"localhost:{port}", False),  # another program may listen on [::1]
            ("127.0.0.1", False),
            (f"127.0.0.1:{port + 1}", False),
            (f"[::1]:{port}", False),
            (f"127.0.0.1.evil.example:{port}", False),
            ("", False),
        ):
            with self.subTest(host=host):
                self.assertEqual(
                    self.request("GET", "/health", headers={"Host": host})[0],
                    200 if allowed else 421,
                )

    def test_missing_or_repeated_host_is_rejected(self):
        host = f"Host: 127.0.0.1:{self.port}\r\n"
        for headers in ("", host + "Host: evil.example\r\n"):
            self.assertIn(
                b" 421 ",
                self.raw(f"GET /health HTTP/1.1\r\n{headers}\r\n".encode()).splitlines()[0],
            )

    def test_foreign_host_and_origin_are_rejected_on_every_path_and_method(self):
        for path in ("/", "/no-such-page", "/health", VOICES, SPEECH):
            for method in ("GET", "POST", "OPTIONS"):
                with self.subTest(path=path, method=method):
                    self.assertEqual(
                        self.code(self.request(method, path, headers={"Host": "evil.example"})),
                        (421, "host_not_allowed"),
                    )
                    for origin in (
                        EVIL,
                        "null",
                        "",
                        f"https://127.0.0.1:{self.port}",
                        "http://localhost",
                    ):
                        self.assertEqual(
                            self.code(self.request(method, path, headers={"Origin": origin})),
                            (403, "origin_not_allowed"),
                        )
        self.assertEqual(
            self.request("GET", "/health", headers={"Origin": self.server.url})[0], 200
        )

    def test_api_requires_the_exact_token(self):
        token = self.server.token
        for header in (
            None,
            "",
            "Bearer ",
            f"Bearer {token.swapcase()}",
            f"Basic {token}",
            token,
            f"Bearer {token}x",
            "Bearer \u00e9",
        ):
            for method, path in (
                ("GET", "/v1/health"),
                ("GET", VOICES),
                ("POST", SPEECH),
                ("GET", "/v1/other"),
            ):
                with self.subTest(header=header, path=path):
                    headers = {} if header is None else {"Authorization": header}
                    self.assertEqual(
                        self.code(self.request(method, path, token=False, headers=headers)),
                        (401, "unauthorized"),
                    )

    def exchange(self, code, **headers):
        digest = hashlib.sha256(code.encode()).hexdigest() if isinstance(code, str) else code
        return self.request("POST", "/token", {"codeHash": digest}, headers, token=False)

    def test_page_code_gives_the_token_once(self):
        code = json.loads(self.request("POST", "/v1/page-code")[2])["code"]
        self.assertNotIn(self.server.token, code)
        status, _, body = self.exchange(code)
        # The proof comes from the code itself, which another program on this port never gets.
        proof = hmac.new(code.encode(), self.server.token.encode(), "sha256").hexdigest()
        self.assertEqual(
            (status, json.loads(body)), (200, {"token": self.server.token, "proof": proof})
        )
        for wrong in (code, "", "x" * 43, None, 5, ["x"]):
            with self.subTest(code=wrong):
                self.assertEqual(self.code(self.exchange(wrong)), (401, "unauthorized"))

    def test_page_code_expires(self):
        with mock.patch.object(api, "CODE_SECONDS", -1):
            code = self.server.new_code()
        self.assertEqual(self.code(self.exchange(code)), (401, "unauthorized"))

    def test_other_site_or_a_caller_without_the_token_gets_no_code(self):
        code = self.server.new_code()
        self.assertEqual(self.exchange(code, Origin=EVIL)[0], 403)
        self.assertEqual(self.exchange(code, Host="evil.example")[0], 421)
        self.assertEqual(self.request("POST", "/v1/page-code", token=False)[0], 401)
        self.assertEqual(self.exchange(code, Origin=self.server.url)[0], 200)  # still unused

    def test_no_other_site_is_ever_allowed_by_cors(self):
        for origin in ({}, {"Origin": EVIL}, {"Origin": self.server.url}):
            _, headers, _ = self.request(
                "OPTIONS", SPEECH, headers=origin | {"Access-Control-Request-Method": "POST"}
            )
            self.assertFalse(
                [name for name in headers if name.lower().startswith("access-control-")]
            )

    def test_page_allows_only_its_own_script_and_holds_no_token(self):
        _, headers, page = self.request("GET", "/", token=False)
        policy, nonce = (
            headers["Content-Security-Policy"],
            re.search(rb'<script nonce="([^"]+)"', page)[1].decode(),
        )
        for rule in (
            "default-src 'none'",
            f"script-src 'nonce-{nonce}'",
            f"style-src 'nonce-{nonce}'",
            "media-src blob:",
            "frame-ancestors 'none'",
        ):
            self.assertIn(rule, policy)
        self.assertNotIn("unsafe", policy)
        self.assertEqual(
            (headers["Cache-Control"], headers["X-Content-Type-Options"]), ("no-store", "nosniff")
        )
        self.assertNotIn(self.server.token.encode(), page)
        self.assertEqual(page.count(nonce.encode()), 2)  # nothing else in the page was replaced


class LimitTests(ApiCase):
    def test_body_size_and_length_rules(self):
        kind = {"Content-Type": "application/json"}
        self.assertEqual(
            self.code(self.request("POST", SPEECH, b"x" * 2_000_000, kind)),
            (413, "body_too_large"),
        )
        self.assertEqual(
            self.code(self.request("POST", SPEECH, b" " * api.MAX_BODY, kind)),
            (400, "invalid_request"),
        )
        head = (
            f"POST {SPEECH} HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
            f"Authorization: Bearer {self.server.token}\r\n"
        )
        for headers in (
            "",
            "Content-Length: -1\r\n",
            "Content-Length: 2\r\nContent-Length: 3\r\n",
            "Transfer-Encoding: chunked\r\nContent-Length: 2\r\n",
        ):
            with self.subTest(headers=headers):
                self.assertIn(
                    b" 411 ", self.raw(f"{head}{headers}\r\n{{}}".encode()).splitlines()[0]
                )

    def test_time_limit_covers_reading_but_not_the_synthesis(self):
        with mock.patch.object(api, "READ_SECONDS", 0.5):
            self.speaker.delay = 1
            self.assertEqual(self.speak()[0], 200)
            with socket.create_connection(("127.0.0.1", self.port), 5) as slow:
                start = time.monotonic()
                with self.assertRaises(OSError):
                    while time.monotonic() - start < 4:
                        slow.sendall(b"G")
                        time.sleep(0.1)
                self.assertLess(time.monotonic() - start, 3)

    def test_requests_without_a_token_cannot_fill_the_memory(self):
        big = b"".join(b"X-%d: %s\r\n" % (i, b"a" * 8000) for i in range(20))
        with contextlib.suppress(ConnectionError):  # the server may close before all is sent
            self.assertEqual(self.raw(b"GET /health HTTP/1.1\r\n" + big + b"\r\n"), b"")
        with contextlib.ExitStack() as stack:
            for _ in range(api.MAX_CONNECTIONS):
                stack.enter_context(socket.create_connection(("127.0.0.1", self.port), 5))
            time.sleep(0.3)
            with self.assertRaises(OSError):
                self.request("GET", "/health")
        time.sleep(0.3)
        self.assertEqual(self.request("GET", "/health")[0], 200)

    def test_thread_that_cannot_run_does_not_take_a_place_for_good(self):
        with mock.patch.object(api.threading.Thread, "start", side_effect=RuntimeError):
            for _ in range(api.MAX_CONNECTIONS + 1):
                with contextlib.suppress(OSError):
                    self.request("GET", "/health")
        self.assertEqual(self.request("GET", "/health")[0], 200)

    def test_free_port_is_chosen_when_none_is_given(self):
        with api.Server(0, {}, self.speaker, lambda: None, lambda: True) as server:
            port = server.server_address[1]
            self.assertGreater(port, 1023)
            self.assertEqual(server.url, f"http://127.0.0.1:{port}")
            self.assertEqual(server.host, f"127.0.0.1:{port}")


class SpeechTests(ApiCase):
    def test_request_reaches_the_speaker_with_every_setting(self):
        status, headers, audio = self.speak(speed=None, model="tts-1", instructions="calm")
        self.assertEqual(
            (status, headers["Content-Type"], headers["X-Voice-Revision"], audio),
            (200, "audio/wav", "r1", b"audio"),
        )
        chosen = {"speed": 1.3, "cfg": 1, "steps": 30, "seed": 0}
        self.assertEqual(
            self.speak(response_format="flac", **chosen)[1]["Content-Type"], "audio/flac"
        )
        pieces = (("Hello there.", 0),)
        self.assertEqual(
            self.speaker.calls,
            [
                SpeechRequest(VOICE, "pl", pieces, "wav", speed=1.0, cfg=2.0, steps=10, seed=7000),
                SpeechRequest(VOICE, "pl", pieces, "flac", **chosen),
            ],
        )

    def test_language_reaches_the_speaker_and_is_polish_when_not_given(self):
        for fields in ({"language": "de"}, {"language": "en"}, {"language": None}, {}):
            self.assertEqual(self.speak(**fields)[0], 200)
        languages = [call.language for call in self.speaker.calls]
        self.assertEqual(languages, ["de", "en-US", "pl", "pl"])

    def test_voices_are_listed_with_their_languages(self):
        listed = json.loads(self.request("GET", VOICES)[2])["voices"]
        self.assertEqual([voice["languages"] for voice in listed], [["pl", "de", "en-US"]])

    def test_wrong_fields_are_rejected(self):
        for fields, code in (
            ({"speed": 1.5}, "invalid_request"),
            ({"speed": "1"}, "invalid_request"),
            ({"speed": True}, "invalid_request"),
            ({"speed": float("nan")}, "invalid_request"),
            ({"steps": 10.5}, "invalid_request"),
            ({"seed": -1}, "invalid_request"),
            ({"response_format": "mp3"}, "invalid_request"),
            ({"response_format": ["wav"]}, "invalid_request"),
            ({"input": 5}, "invalid_request"),
            ({"input": "?!"}, "invalid_request"),
            ({"input": "\ud800"}, "invalid_request"),
            ({"voice": None}, "invalid_request"),
            ({"voice": ["cv-f1"]}, "invalid_request"),
            ({"language": "xx"}, "invalid_request"),
            ({"language": "fr"}, "invalid_request"),  # this voice has no French sample
            ({"language": 0}, "invalid_request"),
            ({"language": ["pl"]}, "invalid_request"),
            ({"input": "a" * 4097}, "input_too_long"),
            ({"input": "Hello there my friend.\n\n" * 101}, "input_too_long"),
            ({"voice": "../cv-f1"}, "voice_not_found"),
        ):
            with self.subTest(fields=fields):
                self.assertEqual(self.code(self.speak(**fields))[1], code)
        self.assertEqual(self.speaker.calls, [])

    def test_body_must_be_a_json_object(self):
        for body, kind in (
            (b"[]", "application/json"),
            (b"{", "application/json"),
            (b"\xff", "application/json"),
            (b"[" * 60000, "application/json"),
            (b"{}", "text/plain"),
        ):
            self.assertEqual(
                self.code(self.request("POST", SPEECH, body, {"Content-Type": kind})),
                (400, "invalid_request"),
            )

    def test_missing_model_is_reported(self):
        self.installed = False
        self.assertEqual(self.code(self.speak()), (503, "model_not_ready"))
        self.assertFalse(json.loads(self.request("GET", "/v1/health")[2])["ready"])

    def test_gpu_that_did_not_answer_once_is_asked_again(self):
        self.gpus = [None, GPU]
        self.assertEqual(self.code(self.speak()), (503, "unsupported_device"))
        self.assertEqual((self.speak()[0], self.speak()[0]), (200, 200))

    def test_speaker_errors_have_their_own_codes(self):
        for error, expected in (
            (BusyError(), (503, "busy")),
            (SpeechError("Safe."), (500, "engine_failed")),
            (KeyError("secret"), (500, "engine_failed")),
        ):
            self.speaker.error = error
            answer = self.speak()
            self.assertEqual(self.code(answer), expected)
            self.assertNotIn(b"secret", answer[2])
            self.assertEqual(answer[1]["Retry-After"], "5" if expected[1] == "busy" else None)

    def test_speaker_learns_when_the_client_leaves_and_when_to_unload(self):
        self.speak()
        self.speaker.delay = 0.3
        body = b'{"input": "Hi.", "voice": "cv-f1"}'
        with socket.create_connection(("127.0.0.1", self.port), 5) as leaver:
            leaver.sendall(
                (
                    f"POST {SPEECH} HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
                    f"Authorization: Bearer {self.server.token}\r\n"
                    f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n"
                ).encode()
                + body
            )
        time.sleep(0.6)
        self.assertEqual(self.speaker.left, [False, True])
        self.assertTrue(self.speaker.asked_to_unload)

    def test_only_failures_are_logged_and_without_details(self):
        # A log line for every request would fill a pipe that nobody reads and stop the server.
        with self.assertLogs(api.log, "DEBUG") as logs:
            self.speak(input="A green hippo counts buttons.")
            self.request("GET", "/hippo?token=" + self.server.token)
            self.speaker.error = OSError("C:/hippo")
            self.speak()
        self.assertEqual(logs.output, ["ERROR:cueline_voice.api:unexpected OSError"])


if __name__ == "__main__":
    unittest.main()
