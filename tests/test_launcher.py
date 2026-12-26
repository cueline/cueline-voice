"""The real cueline-voice.exe in a folder with a difficult name, against a real server."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from cueline_voice import launcher
from tests.test_program import ProgramCase


class LauncherTests(ProgramCase):
    def setUp(self):
        super().setUp()
        self.data = self.root / "\u017c & ^ %PATH% ! [1]"
        self.data.mkdir()
        os.environ["CUELINE_VOICE_DATA"] = str(self.data)
        launcher.create()
        self.work = self.root / "work"
        self.work.mkdir()

    def run_exe(self, *args, text="", **variables):
        environment = {k: v for k, v in os.environ.items() if k != "CUELINE_VOICE_DATA"}
        return subprocess.run(
            [self.data / "cueline-voice.exe", *args],
            input=text.encode(),
            capture_output=True,
            cwd=self.work,
            env=environment | variables,
            timeout=30,
        )

    def say(self, name):
        return self.run_exe("say", "--voice", "cv-f1", "--out", name, text="Hi.").returncode

    def test_file_name_is_never_a_command(self):
        self.start()
        names = ["a & copy nul canary & .wav", "%PATH% ^ !x! \u017c.wav", "&calc.wav"]
        self.assertEqual([self.say(name) for name in names], [0, 0, 0])
        # Windows allows no file with > or | in its name.
        self.assertEqual([self.say("b>canary.wav"), self.say("c|more.wav")], [1, 1])
        self.assertEqual(sorted(os.listdir(self.work)), sorted(names))

    def test_python_stays_isolated(self):
        planted = "raise SystemExit(99)"
        for name in ("argparse.py", "sitecustomize.py", "cueline_voice.py"):
            (self.work / name).write_text(planted, "utf-8")
        variables = {"PYTHONPATH": str(self.work), "PYTHONHOME": str(self.work)}
        run = self.run_exe("check", "--json", PYTHONSTARTUP="x", **variables)
        self.assertIn("canRun", json.loads(run.stdout))

    def test_wrong_usage_keeps_its_exit_code(self):
        self.assertEqual(self.run_exe("nonsense").returncode, 2)
        self.assertEqual(self.run_exe("voices").returncode, 3)

    def test_file_that_is_up_to_date_stays(self):
        before = (self.data / "cueline-voice.exe").stat().st_mtime_ns
        launcher.create()
        self.assertEqual((self.data / "cueline-voice.exe").stat().st_mtime_ns, before)

    def test_start_from_another_folder_updates_the_launcher(self):
        # An update may come in a folder with another name and bring no new packages.
        with mock.patch.object(launcher, "PROGRAM", self.root / "moved"):
            self.start()
        self.assertIn(
            repr(str(self.root / "moved")).encode(), (self.data / "cueline-voice.exe").read_bytes()
        )

    def test_launcher_is_the_same_from_the_installer_and_from_the_program(self):
        before = (self.data / "cueline-voice.exe").read_bytes()
        with mock.patch.object(sys, "executable", "venv-python.exe"):
            launcher.create()
        self.assertEqual((self.data / "cueline-voice.exe").read_bytes(), before)

    def test_failed_change_keeps_the_old_launcher(self):
        exe, replace = self.data / "cueline-voice.exe", Path.replace
        before = exe.read_bytes()

        def locked(path, target):  # as when an antivirus program holds the new file
            if path.suffix == ".new":
                raise PermissionError
            return replace(path, target)

        with (
            mock.patch.object(launcher, "PROGRAM", self.root / "moved"),
            mock.patch.object(Path, "replace", locked),
            self.assertRaises(PermissionError),
        ):
            launcher.create()
        self.assertEqual(exe.read_bytes(), before)

    def test_launcher_that_is_running_can_be_replaced(self):
        exe = self.data / "cueline-voice.exe"
        command = [exe, "mcp"]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as running:
            running.stdin.write(b'{"jsonrpc": "2.0", "id": 1, "method": "ping"}\n')
            running.stdin.flush()
            self.assertIn(b"result", running.stdout.readline())
            for folder in ("moved", "moved again"):  # the first old file is still in use
                with mock.patch.object(launcher, "PROGRAM", self.root / folder):
                    launcher.create()
            running.stdin.close()
            running.wait(30)
        self.assertIn(b"moved again", exe.read_bytes())
        with mock.patch.object(launcher, "PROGRAM", self.root / "last"):
            launcher.create()
        self.assertEqual(list(self.data.glob("*.old")), [])  # nothing runs any more


if __name__ == "__main__":
    unittest.main()
