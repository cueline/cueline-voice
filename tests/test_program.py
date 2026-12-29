"""The real command line and the real server together; only the engine is fake."""

import argparse
import contextlib
import hashlib
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from http.client import BadStatusLine
from pathlib import Path
from unittest import mock

from cueline_voice import cli, connection, data, detect, models
from cueline_voice.check import Gpu

GPU = Gpu("Test GPU", 12227, "616.87", "8.9", "GPU-1")


class FakeEngine:
    loaded = False

    def __init__(self, gpu_uuid):
        assert gpu_uuid == GPU.uuid

    def speak(self, request):
        settings = [request.speed, request.cfg, request.steps, request.seed]
        return json.dumps(
            [request.voice.id, request.language, request.pieces, request.file_format, settings]
        ).encode()


class ProgramCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="ż ó ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for patch in (
            mock.patch.dict(os.environ, {"CUELINE_VOICE_DATA": str(self.root)}),
            mock.patch.dict(
                sys.modules,
                {"cueline_voice.engine": types.SimpleNamespace(VoxCpmEngine=FakeEngine)},
            ),
            mock.patch.object(cli.check, "usable_gpu", lambda: GPU),
            mock.patch.object(cli.setup, "installed", lambda: True),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]

    def start(self, no_browser=True):
        """Runs the real serve command; returns its address and token."""
        servers, real = [], cli.api.Server

        def remember(*args):
            servers.append(real(*args))
            return servers[0]

        args = argparse.Namespace(port=self.port, no_browser=no_browser)
        thread = threading.Thread(target=cli.serve, args=(args,), daemon=True)
        with (
            mock.patch.object(cli.api, "Server", remember),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            thread.start()
            end = time.monotonic() + 10
            while not (found := connection.find_server()):
                self.assertLess(time.monotonic(), end, "the server did not start")
                time.sleep(0.02)
        self.addCleanup(thread.join, 5)
        self.addCleanup(servers[0].shutdown)
        return found

    def run_cli(self, *args, text=""):
        out, stdin = io.StringIO(), types.SimpleNamespace(buffer=io.BytesIO(text.encode()))
        with (
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(out),
            mock.patch("sys.stdin", stdin),
        ):
            try:
                return cli.main(list(args)), out.getvalue()
            except SystemExit as error:
                return error.code, out.getvalue()

    def answer(self, *blocks, pause=0.0):
        """Another program that answers one request with these blocks."""
        other = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(other.close)

        def run():
            with contextlib.suppress(OSError), other.accept()[0] as client:
                client.recv(65536)
                for block in blocks:
                    client.sendall(block)
                    time.sleep(pause)

        threading.Thread(target=run, daemon=True).start()
        return f"http://127.0.0.1:{other.getsockname()[1]}"


class CommandTests(ProgramCase):
    def test_voices_lists_all_twelve_with_the_calm_default_first(self):
        self.start()
        code, text = self.run_cli("voices")
        self.assertEqual(
            (code, len(text.splitlines()), text.splitlines()[0].split()[0]), (0, 12, "cv-f1")
        )

    def test_say_sends_text_and_settings_and_takes_the_format_from_the_name(self):
        self.start()
        target = self.root / "out.FLAC"
        code, _ = self.run_cli(
            "say",
            "--voice",
            "cv-m1",
            "--out",
            str(target),
            "--speed",
            "1.1",
            text="\ufeffZa\u017c\u00f3\u0142\u0107.",
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(target.read_bytes()),
            ["cv-m1", "pl", [["Za\u017c\u00f3\u0142\u0107.", 0]], "flac", [1.1, 2.0, 10, 7000]],
        )

    def test_say_sends_the_language(self):
        self.start()
        target = self.root / "out.wav"
        code, _ = self.run_cli(
            "say", "--voice", "cv-f1", "--language", "en-GB", "--out", str(target), text="Hi."
        )
        self.assertEqual((code, json.loads(target.read_bytes())[1]), (0, "en-GB"))

    def test_exit_codes(self):
        target, folder = str(self.root / "out.wav"), self.root / "folder.wav"
        folder.mkdir()
        self.assertEqual(self.run_cli("voices")[0], 3)
        self.start()
        code, text = self.run_cli("say", "--voice", "x", "--out", target, text="Hi.")
        self.assertEqual((code, text.partition(":")[0]), (1, "voice_not_found"))
        for wrong in (
            ["say"],
            ["nonsense"],
            ["say", "--voice", "cv-f1", "--out", "out.mp3"],
            ["say", "--voice", "cv-f1", "--language", "xx", "--out", str(target)],
            ["check", "--characters", "0"],
            ["say", "--voice", "cv-f1", "--out", str(self.root / "missing" / "out.wav")],
            ["say", "--voice", "cv-f1", "--out", str(folder)],
            ["serve", "--port", "0"],
            ["serve", "--port", "70000"],
        ):
            self.assertEqual(self.run_cli(*wrong)[0], 2, wrong)

    def test_answer_that_breaks_off_is_a_clear_error(self):
        broken = b"HTTP/1.1 200 OK\r\nContent-Length: 99\r\n\r\n{"
        for command in (["voices"], ["say", "--voice", "x", "--out", str(self.root / "a.wav")]):
            server = (self.answer(broken), "x")
            with mock.patch.object(cli.connection, "find_server", return_value=server):
                code, text = self.run_cli(*command, text="Hi.")
            self.assertEqual((code, "did not answer" in text), (1, True), command)
        self.assertFalse((self.root / "a.wav").exists())

    def test_detect_exit_code_follows_the_answer(self):
        for answer, expected in ((True, 0), (False, 1), (detect.NotAudioError(), 2)):
            with mock.patch.object(cli.detect, "has_mark", side_effect=[answer]):
                self.assertEqual(self.run_cli("detect", __file__)[0], expected)
        self.assertEqual(self.run_cli("detect", str(self.root / "missing.wav"))[0], 2)
        with mock.patch.object(cli.setup, "installed", lambda: False):
            self.assertEqual(self.run_cli("detect", __file__)[0], 4)
        with mock.patch.object(cli.detect, "has_mark", side_effect=models.DamagedFileError):
            self.assertEqual(self.run_cli("detect", __file__)[0], 4)

    def test_error_inside_the_program_does_not_look_like_wrong_usage(self):
        with (
            mock.patch.object(cli.check, "read_hardware", side_effect=ValueError),
            self.assertRaises(ValueError),
        ):
            self.run_cli("check")
        # Exit code 1 would tell a script that the file has no mark.
        for error in (ValueError, MemoryError):
            with mock.patch.object(cli.detect, "has_mark", side_effect=error):
                self.assertEqual(self.run_cli("detect", __file__)[0], 4)

    def test_serve_needs_a_finished_installation(self):
        with (
            mock.patch.object(cli.setup, "installed", lambda: False),
            mock.patch.object(cli, "lock_data") as lock,
            mock.patch.object(cli.api, "Server") as server,
        ):
            self.assertEqual(self.run_cli("serve", "--no-browser")[0], 4)
        self.assertEqual((lock.called, server.called), (False, False))

    def test_check_exit_code_follows_the_answer(self):
        for can_run, expected in ((True, 0), (False, 1)):
            with mock.patch.object(cli.check, "check", return_value={"canRun": can_run}):
                self.assertEqual(self.run_cli("check", "--json")[0], expected)

    def test_second_start_shows_the_page_of_the_first(self):
        url, token = self.start()
        with mock.patch.object(cli.webbrowser, "open") as opened:
            code, text = self.run_cli("serve", "--port", "8799")
        self.assertEqual((code, "already running" in text), (0, True))
        self.assert_opened_without_the_token(opened, url, token)

    def assert_opened_without_the_token(self, opened, url, token):
        opened.assert_called_once()
        address, _, code = opened.call_args.args[0].partition("/#")
        self.assertEqual(address, url)
        self.assertNotIn(token, code)
        digest = hashlib.sha256(code.encode()).hexdigest()
        with connection.request((url, ""), "/token", {"codeHash": digest}) as response:
            self.assertEqual(json.load(response)["token"], token)

    def test_first_start_opens_the_page_without_the_token(self):
        with mock.patch.object(cli.webbrowser, "open") as opened:
            url, token = self.start(no_browser=False)
            end = time.monotonic() + 5
            while not opened.called and time.monotonic() < end:
                time.sleep(0.02)
        self.assert_opened_without_the_token(opened, url, token)

    def test_start_problems_are_clear_errors(self):
        with data.lock_data():  # another start or a setup
            code, text = self.run_cli("serve", "--no-browser")
        self.assertEqual((code, "already running" in text), (1, True))
        for error in (OSError("secret"), subprocess.TimeoutExpired("secret", 30)):
            with mock.patch.object(cli.connection, "publish", side_effect=error):
                code, text = self.run_cli("serve", "--no-browser")
            self.assertEqual((code, "could not start" in text, "secret" in text), (1, True, False))
        with socket.create_server(("127.0.0.1", self.port)):
            code, text = self.run_cli("serve", "--no-browser", "--port", str(self.port))
        self.assertEqual((code, "may be taken" in text), (1, True))

    def test_failure_while_running_is_not_reported_as_a_failed_start(self):
        with (
            mock.patch.object(cli.api.Server, "serve_forever", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            self.run_cli("serve", "--no-browser")
        data.lock_data().close()  # the next start is possible


class ConnectionTests(ProgramCase):
    def test_token_file_is_readable_only_by_its_owner(self):
        old = self.root / "server.json"
        old.touch()
        subprocess.run(
            ["icacls", str(old), "/grant", "*S-1-1-0:F"],  # everyone
            capture_output=True,
            check=True,
            timeout=30,
        )
        self.start()
        listing = self.root / "acl"
        subprocess.run(
            ["icacls", str(self.root / "server.json"), "/save", str(listing)],
            capture_output=True,
            check=True,
            timeout=30,
        )
        self.assertRegex(listing.read_text("utf-16-le"), r"D:P(AI)?\(A;;FA;;;OW\)\s*$")

    def test_program_without_the_token_is_not_trusted(self):
        url, _ = self.start()
        connection.publish(url, "x" * 43)
        self.assertIsNone(connection.find_server())

    def test_only_an_address_on_this_computer_is_used(self):
        url, token = self.start()
        for other in (
            url.replace("127.0.0.1", "localhost"),
            url.replace("127.0.0.1", "127.0.0.1@localhost"),
            url + "/",
            "http://192.0.2.1:8701",
        ):
            connection.publish(other, token)
            self.assertIsNone(connection.find_server(), other)

    def test_token_does_not_follow_a_redirect(self):
        url, token = self.start()
        moved = f"HTTP/1.1 302 Found\r\nLocation: {url}/v1/health\r\nContent-Length: 0\r\n\r\n"
        server = self.answer(moved.encode()), token
        with connection.request(server, "/v1/health") as response:
            self.assertEqual(response.status, 302)

    def test_failed_request_closes_its_connection(self):
        opened = connection._connect(self.answer(b"hello\r\n"), 5)
        with (
            mock.patch.object(connection, "_connect", return_value=opened),
            self.assertRaises(BadStatusLine),
        ):
            connection.request(("", "x"), "/v1/health")
        self.assertIsNone(opened.sock)

    def test_program_that_answers_forever_is_given_up(self):
        head = b"HTTP/1.1 200 OK\r\n\r\n"
        with mock.patch.object(connection, "FIND_SECONDS", 0.5):
            connection.publish(self.answer(head, *[b" "] * 40, pause=0.1), "x" * 43)
            start = time.monotonic()
            self.assertIsNone(connection.find_server())
        self.assertLess(time.monotonic() - start, 2)

    def test_program_that_answers_nonsense_is_not_trusted(self):
        nested = b"HTTP/1.1 200 OK\r\n\r\n" + b"[" * 4096  # too deep for the JSON reader
        for answer in (b"hello\r\n", nested):
            connection.publish(self.answer(answer), "x" * 43)
            self.assertIsNone(connection.find_server())


if __name__ == "__main__":
    unittest.main()
