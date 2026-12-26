import contextlib
import http.client
import io
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
import venv
from pathlib import Path
from unittest import mock

from cueline_voice import data, models, setup

ROOT = Path(__file__).resolve().parent.parent
POWERSHELL = Path(
    os.environ["SYSTEMROOT"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe"
)


def run_program(command, **environment):
    """Runs a program without a keyboard; cmd does not write UTF-8, so other letters are lost."""
    return subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        env=os.environ | environment,
        timeout=60,
    )


def unusable_modules(folder):
    """Stands for the modules of PowerShell 7, which Windows PowerShell cannot load."""
    module = Path(folder, "modules", "Microsoft.PowerShell.Security")
    module.mkdir(parents=True)
    (module / f"{module.name}.psm1").write_text("function Get-Acl { throw 'wrong' }\n", "utf-8")
    return str(module.parent)


class SetupTests(unittest.TestCase):
    def run_setup(self, can_run=True, yes=True, install=None, download=None, environment=None):
        install, download, out = install or mock.Mock(), download or mock.Mock(), io.StringIO()
        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.dict(
                os.environ,
                {"CUELINE_VOICE_DATA": folder}
                | {"UV_PROJECT_ENVIRONMENT": environment or str(Path(folder, "runtime", "venv"))},
            ),
            mock.patch.object(setup.check, "check", lambda: {"canRun": can_run}),
            mock.patch.object(setup.check, "report", lambda _: "report"),
            mock.patch.object(setup, "_install_packages", install),
            mock.patch.object(setup.models, "download_all", download),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(out),
        ):
            return setup.setup(yes), out.getvalue(), install.called or download.called

    def test_nothing_is_downloaded_without_a_suitable_computer_and_consent(self):
        self.assertEqual(self.run_setup(can_run=False)[::2], (4, False))
        self.assertEqual(self.run_setup(environment="C:/other/venv")[::2], (1, False))
        with mock.patch("sys.stdin", io.StringIO("n\n")):
            self.assertEqual(self.run_setup(yes=False)[::2], (4, False))
        self.assertEqual(self.run_setup()[::2], (0, True))

    def test_sources_and_licenses_are_shown_before_any_download(self):
        for yes in (False, True):
            with (
                self.subTest(yes=yes),
                mock.patch("sys.stdin", io.StringIO("n\n")),
            ):
                # The download fails at once, so everything printed came before it.
                _, text, _ = self.run_setup(yes=yes, install=mock.Mock(side_effect=OSError))
                for part in (
                    "download.pytorch.org",
                    "https://docs.nvidia.com/cuda/eula/index.html",
                    "https://docs.nvidia.com/cudnn/reference/eula",
                    "pypi.org",
                    "huggingface.co",
                    "Apache-2.0",
                    "IP address",
                ):
                    self.assertIn(part, text)

    def test_data_folder_behind_a_link_is_the_same_folder(self):
        link = os.environ["SYSTEMDRIVE"] + r"\Users\All Users"  # Windows links it to ProgramData
        with mock.patch.dict(
            os.environ,
            {"CUELINE_VOICE_DATA": link, "UV_PROJECT_ENVIRONMENT": link + r"\runtime\venv"},
        ):
            self.assertTrue(setup._started_by_bootstrap())

    def test_errors_are_clear_and_show_no_paths(self):
        for error in (
            FileNotFoundError("C:/secret"),
            http.client.IncompleteRead(b"secret"),
            subprocess.CalledProcessError(1, "secret"),
            subprocess.TimeoutExpired("secret", 1),
        ):
            code, text, _ = self.run_setup(install=mock.Mock(side_effect=error))
            self.assertEqual((code, "again to resume" in text, "secret" in text), (1, True, False))
        damaged = mock.Mock(
            side_effect=setup.models.DamagedFileError("x failed the SHA-256 check")
        )
        self.assertIn("SHA-256", self.run_setup(download=damaged)[1])

    def test_only_one_setup_or_server_at_a_time(self):
        def second():
            with self.assertRaises(data.DataInUseError):
                data.lock_data()

        self.assertEqual(self.run_setup(download=second)[0], 0)


class PackageTests(unittest.TestCase):
    def test_ready_only_after_setup_finished_for_this_version(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.dict(os.environ, {"CUELINE_VOICE_DATA": folder}),
            mock.patch.object(setup.models, "complete", lambda: True),
        ):
            (Path(folder) / "runtime").mkdir()
            self.assertFalse(setup.installed())
            with mock.patch.object(setup.subprocess, "run"):
                setup._install_packages()
            self.assertTrue(setup.installed())
            with (
                mock.patch.object(setup.subprocess, "run", side_effect=OSError),
                self.assertRaises(OSError),
            ):
                setup._install_packages()
            self.assertFalse(setup.installed())  # a half-done update is not ready

    def test_project_in_a_parent_folder_does_not_change_the_packages(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
        self.assertEqual(project["tool"]["uv"]["workspace"], {"members": []})

    def test_notices_name_every_installed_package_and_model(self):
        lock = tomllib.loads((ROOT / "uv.lock").read_text("utf-8"))["package"]
        packages = {package["name"]: package for package in lock}
        needed, todo = set(), ["cueline-voice"]  # without the tools for development
        while todo:
            for dependency in packages[todo.pop()].get("dependencies", []):
                if dependency["name"] not in needed:
                    needed.add(dependency["name"])
                    todo.append(dependency["name"])
        notices = (ROOT / "THIRD-PARTY-NOTICES.md").read_text("utf-8")
        for name in needed:
            self.assertIn(f"| {name} | {packages[name]['version']} |", notices)
        for model in models.MODELS.values():
            self.assertIn(model.commit, notices)

    def test_packages_come_only_from_the_lock_file(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.dict(os.environ, {"CUELINE_VOICE_DATA": folder}),
            mock.patch.object(setup.subprocess, "run") as run,
        ):
            (Path(folder) / "runtime").mkdir()
            setup._install_packages()
        self.assertEqual(run.call_args_list[0].args[0][1:3], ["sync", "--frozen"])
        self.assertTrue(run.call_args_list[0].kwargs["check"])


class LauncherTests(unittest.TestCase):
    def test_missing_installation_is_a_clear_error(self):
        with tempfile.TemporaryDirectory(prefix="ż ó ") as folder:
            run = run_program([ROOT / "cueline-voice.cmd", "check"], CUELINE_VOICE_DATA=folder)
        self.assertEqual((run.returncode, "cueline-voice.cmd" in run.stderr), (4, True))

    def test_launcher_alone_asks_to_extract_the_zip_file(self):
        with tempfile.TemporaryDirectory(prefix="ż ó ") as folder:
            launcher = shutil.copy(ROOT / "cueline-voice.cmd", folder)
            for arguments in ([], ["check"]):
                run = run_program([launcher, *arguments], CUELINE_VOICE_DATA=folder)
                self.assertEqual(run.returncode, 1)
                self.assertEqual(
                    run.stderr.strip(),
                    "Extract the whole zip file first, then double-click cueline-voice.cmd "
                    "in the extracted folder.",
                )
                # Only pause writes here: the window stays open after a double-click.
                self.assertEqual(run.stdout.strip() == "", bool(arguments))

    def launch(self, *args, installer=4, python=False, modules=None):
        """Double-clicks a copy of the launcher next to a fake installer."""
        with tempfile.TemporaryDirectory(prefix="ż ó ") as folder:
            program, data_folder = Path(folder, "program"), Path(folder, "data")
            program.mkdir()
            data_folder.mkdir()
            shutil.copy(ROOT / "cueline-voice.cmd", program)
            (program / "bootstrap.ps1").write_text(
                "$ErrorActionPreference = 'Stop'\n"
                "Get-Acl -LiteralPath $PSScriptRoot | Out-Null\n"
                f"Set-Content -LiteralPath (Join-Path $PSScriptRoot 'ran') ''\nexit {installer}\n",
                "utf-8",
            )
            # Stands for the installed program: without arguments it ends with exit code 2.
            findstr = Path(os.environ["SYSTEMROOT"], "System32", "findstr.exe")
            shutil.copy(findstr, data_folder / "cueline-voice.exe")
            if python:  # an installation that stopped during the large download
                venv.create(data_folder / "runtime" / "venv")
                shutil.copytree(ROOT / "cueline_voice", program / "cueline_voice")
                shutil.copy(ROOT / "uv.lock", program)
            run = run_program(
                [program / "cueline-voice.cmd", *args],
                CUELINE_VOICE_DATA=str(data_folder),
                PSMODULEPATH=modules or os.environ.get("PSMODULEPATH", ""),
            )
            return run.returncode, (program / "ran").exists()

    def test_only_a_double_click_installs(self):
        self.assertEqual(self.launch("check"), (4, False))
        self.assertEqual(self.launch(), (4, True))

    def test_installer_works_when_started_from_powershell_7(self):
        with tempfile.TemporaryDirectory() as folder:
            modules = unusable_modules(folder)
            self.assertEqual(self.launch(modules=modules), (4, True))
            # The real installer, but only the part before the download.
            script = (ROOT / "bootstrap.ps1").read_text("utf-8")
            start, download, _ = script.partition("# .NET calls")
            self.assertTrue(download)
            part = Path(folder, "part.ps1")
            part.write_text(start, "utf-8")
            run = run_program(
                [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", part],
                CUELINE_VOICE_DATA=str(Path(folder, "data")),
                PSMODULEPATH=modules,
            )
        self.assertEqual((run.returncode, run.stderr), (0, ""))

    def test_program_starts_after_a_successful_installation(self):
        self.assertEqual(self.launch(installer=0), (2, True))

    def test_double_click_resumes_an_unfinished_installation(self):
        self.assertEqual(self.launch(python=True), (4, True))

    def test_starts_without_packages_and_without_modules_from_its_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            shutil.copytree(ROOT / "cueline_voice", Path(folder) / "cueline_voice")
            (Path(folder) / "argparse.py").write_text("raise SystemExit(99)", "utf-8")
            start = [
                sys.executable,
                "-I",
                "-S",
                "-B",
                Path(folder) / "cueline_voice" / "__main__.py",
            ]
            run = run_program([*start, "--help"])
        self.assertEqual(run.returncode, 0)


if __name__ == "__main__":
    unittest.main()
