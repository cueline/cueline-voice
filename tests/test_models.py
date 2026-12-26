import contextlib
import hashlib
import io
import os
import re
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from cueline_voice import models

CONTENT = bytes(range(256)) * 40
SHA256 = hashlib.sha256(CONTENT).hexdigest()


class FileServer(BaseHTTPRequestHandler):
    def do_GET(self):
        wanted = self.headers["Range"]
        self.server.ranges.append(wanted)
        start = int(re.fullmatch(r"bytes=(\d+)-", wanted)[1]) if self.server.resumes else 0
        body = self.server.content[start:]
        self.send_response(206 if self.server.resumes else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body[: self.server.cut_after])

    def log_message(self, *_):
        pass


class FetchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.target = Path(folder.name) / "models" / "model.bin"
        self.partial = self.target.with_name("model.bin.partial")
        self.server = HTTPServer(("127.0.0.1", 0), FileServer)
        self.server.content, self.server.resumes, self.server.cut_after, self.server.ranges = (
            CONTENT,
            True,
            None,
            [],
        )
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def fetch(self):
        with contextlib.redirect_stdout(io.StringIO()):
            models.fetch(
                f"http://127.0.0.1:{self.server.server_port}/model.bin",
                self.target,
                len(CONTENT),
                SHA256,
            )

    def leave_partial(self, content):
        self.target.parent.mkdir()
        self.partial.write_bytes(content)

    def assert_complete(self, ranges):
        self.assertEqual(self.target.read_bytes(), CONTENT)
        self.assertFalse(self.partial.exists())
        self.assertEqual(self.server.ranges, ranges)

    def test_complete_file_is_not_downloaded_again(self):
        self.fetch()
        self.fetch()
        self.assert_complete(["bytes=0-"])

    def test_file_that_changed_on_the_disk_is_downloaded_again(self):
        self.fetch()
        self.target.write_bytes(bytes(len(CONTENT)))  # the same size
        self.fetch()
        self.assert_complete(["bytes=0-", "bytes=0-"])

    def test_interrupted_download_resumes_with_the_rest_only(self):
        self.server.cut_after = 4000
        with self.assertRaises(ConnectionError):
            self.fetch()
        self.assertFalse(self.target.exists())
        self.assertEqual(self.partial.stat().st_size, 4000)
        self.server.cut_after = None
        self.fetch()
        self.assert_complete(["bytes=0-", "bytes=4000-"])

    def test_server_without_resuming_starts_from_zero(self):
        self.leave_partial(CONTENT[:4000])
        self.server.resumes = False
        self.fetch()
        self.assert_complete(["bytes=4000-"])

    def test_complete_partial_file_is_only_checked(self):
        self.leave_partial(CONTENT)
        self.fetch()
        self.assert_complete([])

    def test_wrong_content_leaves_no_file(self):
        for content in (CONTENT[:-1] + b"x", CONTENT + b"x"):
            self.server.content = content
            with self.assertRaises(models.DamagedFileError):
                self.fetch()
            self.assertFalse(self.target.exists() or self.partial.exists())

    def test_damaged_partial_file_is_not_accepted(self):
        self.leave_partial(b"x" * 4000)
        with self.assertRaises(models.DamagedFileError):
            self.fetch()
        self.assertFalse(self.target.exists() or self.partial.exists())


class ManifestTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.dict(os.environ, {"CUELINE_VOICE_DATA": folder.name})
        patch.start()
        self.addCleanup(patch.stop)

    def test_update_removes_only_the_old_model(self):
        new = models.folder("voxcpm2")
        old = new.with_name("0" * 40)
        for folder in (new, old):
            folder.mkdir(parents=True)
            (folder / "model.safetensors").write_bytes(b"12345")
        self.assertEqual(models.present_bytes(), 5)  # the old one does not count as downloaded
        with mock.patch.object(models, "fetch"):
            models.download_all()
        self.assertEqual((new.exists(), old.exists()), (True, False))

    def test_interrupted_download_counts_as_downloaded(self):
        # Otherwise setup asks for space that the partial file already takes.
        new = models.folder("voxcpm2")
        for folder in (new, new.with_name("0" * 40)):
            folder.mkdir(parents=True)
            (folder / "model.safetensors.partial").write_bytes(b"123")
        self.assertEqual(models.present_bytes(), 3)

    def test_every_file_is_pinned_and_downloaded(self):
        with mock.patch.object(models, "fetch") as fetch:
            models.download_all()
        self.assertEqual(len(fetch.call_args_list), 8)
        for call in fetch.call_args_list:
            url, target, size, sha256 = call.args
            commit = target.parent.name  # an update goes to a new folder
            self.assertRegex(commit, r"^[0-9a-f]{40}$")
            self.assertIn(f"/resolve/{commit}/{target.name}", url)
            self.assertRegex(target.name, r"^[a-z_]+\.[a-z]+$")
            self.assertRegex(sha256, r"^[0-9a-f]{64}$")
            self.assertGreater(size, 0)

    def test_changed_file_is_never_given_to_the_engine(self):
        # torch.load of the watermark file can run code that is hidden in it.
        path = models.folder("audioseal") / "generator_base.pth"
        path.parent.mkdir(parents=True)
        with open(path, "wb") as file:
            file.truncate(models.MODELS["audioseal"].files[0].size)
        with self.assertRaises(models.DamagedFileError):
            models.checked_file("audioseal", "generator_base.pth")


if __name__ == "__main__":
    unittest.main()
