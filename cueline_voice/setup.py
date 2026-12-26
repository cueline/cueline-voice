"""Second half of the installation, started by bootstrap.ps1: packages and models."""

import hashlib
import http.client
import os
import subprocess
import sys
from pathlib import Path

from cueline_voice import check, launcher, models
from cueline_voice.data import DataInUseError, data_dir, lock_data, venv_dir

PACKAGES_SECONDS = 4 * 3600  # about 2.2 GB, also on a slow connection

DOWNLOADS = """\
Setup downloads about 7 GB. These sites see your IP address:
  download.pytorch.org  PyTorch (BSD-3-Clause and others), with NVIDIA libraries under
                        https://docs.nvidia.com/cuda/eula/index.html
                        https://docs.nvidia.com/cudnn/reference/eula
  pypi.org              Python packages (open-source licenses, some LGPL and MPL)
  huggingface.co        VoxCPM2 speech model (Apache-2.0), AudioSeal watermark (MIT)
THIRD-PARTY-NOTICES.md lists every part. Files already present are kept."""


def setup(yes: bool) -> int:
    """Check, ask and install.

    Return 0 = installed, 1 = failed, 4 = not suitable or the user said no.
    """
    if not _started_by_bootstrap():
        print("Run bootstrap.ps1 to install Cueline Voice.", file=sys.stderr)
        return 1
    try:
        launcher.create()  # before the download: the check and MCP already work with it
    except OSError as error:
        print(f"cueline-voice.exe could not be written ({type(error).__name__}).", file=sys.stderr)
        return 1
    result = check.check()
    print(check.report(result))
    if not result["canRun"]:
        return 4
    print(DOWNLOADS)
    if not yes:
        print("Continue? [y/N] ", end="", flush=True)
        if sys.stdin.readline().strip().lower() not in ("y", "yes"):
            return 4
    try:
        with lock_data():
            _install_packages()
            models.download_all()
    except (DataInUseError, models.DamagedFileError) as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, http.client.HTTPException, subprocess.SubprocessError) as error:
        print(
            f"Setup did not finish ({type(error).__name__}). "
            "Check the internet connection and free disk space, "
            "then double-click cueline-voice.cmd or run bootstrap.ps1 again to resume.",
            file=sys.stderr,
        )
        return 1
    print(f"Setup finished. Start Cueline Voice with {launcher.PROGRAM / 'cueline-voice.cmd'}")
    return 0


def installed() -> bool:
    """Tell whether setup finished for this version of the program and the models are there."""
    marker = _marker()
    return marker.is_file() and marker.read_text("utf-8") == _packages() and models.complete()


def _started_by_bootstrap() -> bool:
    # In any other folder uv would change the packages of another program.
    environment = os.environ.get("UV_PROJECT_ENVIRONMENT", "")
    return Path(environment).resolve() == venv_dir().resolve()


def _marker() -> Path:
    return data_dir() / "runtime" / "packages"


def _packages() -> str:
    return hashlib.sha256((launcher.PROGRAM / "uv.lock").read_bytes()).hexdigest()


def _install_packages() -> None:
    _marker().unlink(missing_ok=True)  # a half-done update must not look ready
    # bootstrap.ps1 set the UV_ variables, so everything stays in the data folder.
    uv = data_dir() / "runtime" / "uv" / "uv.exe"
    subprocess.run(
        [uv, "sync", "--frozen", "--no-dev", "--project", launcher.PROGRAM],
        check=True,
        timeout=PACKAGES_SECONDS,
    )
    _marker().write_text(_packages(), "utf-8")
    subprocess.run([uv, "cache", "clean"], check=False, timeout=600)
