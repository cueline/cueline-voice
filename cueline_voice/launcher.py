"""cueline-voice.exe in the data folder: starts the program without cmd.

A .cmd file runs a part of an argument that holds & or > as a command. The .exe is the small
launcher that comes with Python (from pip): it reads the line after its own code and starts
Python with it, so the options that keep Python isolated stay, unlike in one made by uv.
"""

import contextlib
import io
import secrets
import sys
import zipfile
from pathlib import Path

from cueline_voice.data import data_dir, venv_dir

PROGRAM = Path(__file__).resolve().parent.parent
MAIN = """import os, site, sys
os.environ.setdefault("CUELINE_VOICE_DATA", {data!r})
site.addsitedir({packages!r})
sys.path.append({program!r})
from cueline_voice.cli import main
sys.exit(main())
"""


def create() -> None:
    """Write the launcher, unless it is up to date."""
    data = data_dir()
    path = data / "cueline-voice.exe"
    content = _content(data)
    if path.is_file() and path.read_bytes() == content:
        return
    new = path.with_suffix(".new")
    new.write_bytes(content)
    moved = path.with_suffix(f".{secrets.token_hex(4)}.old")
    if path.exists():  # an assistant may be running it: such a file can be renamed, not replaced
        path.replace(moved)
    try:
        new.replace(path)
    except OSError:
        if moved.exists():
            moved.replace(path)
        raise
    for old in data.glob("cueline-voice*.old"):
        with contextlib.suppress(OSError):  # still running; the next change removes it
            old.unlink()


def _content(data: Path) -> bytes:
    python = Path(sys.base_prefix)  # also when the program runs in its venv
    starter = (python / "Lib/site-packages/pip/_vendor/distlib/t64.exe").read_bytes()
    main = MAIN.format(
        data=str(data),
        packages=str(venv_dir() / "Lib" / "site-packages"),
        program=str(PROGRAM),
    )
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as file:
        file.writestr(zipfile.ZipInfo("__main__.py"), main)  # without the time: always the same
    options = f'#!"{python / "python.exe"}" -I -B -X utf8\n'
    return starter + options.encode() + archive.getvalue()
