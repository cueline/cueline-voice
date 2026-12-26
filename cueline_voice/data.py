"""The data folder: where it is, and who may use it."""

import os
from pathlib import Path
from typing import BinaryIO


class DataInUseError(Exception):
    """Another server or setup holds the lock."""


def data_dir() -> Path:
    override = os.environ.get("CUELINE_VOICE_DATA", "").strip()
    return (
        Path(override).resolve() if override else Path(os.environ["LOCALAPPDATA"]) / "CuelineVoice"
    )


def venv_dir() -> Path:
    return data_dir() / "runtime" / "venv"


def lock_data() -> BinaryIO:
    """Let one server or one setup run at a time, until the returned file is closed."""
    import msvcrt  # not at the top: the computer check must be able to say NO on other systems

    data_dir().mkdir(parents=True, exist_ok=True)
    file = open(data_dir() / "lock", "ab")  # noqa: SIM115 - the caller holds it open
    try:
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        file.close()
        raise DataInUseError(
            "Cueline Voice or its setup is already running. Close it and try again."
        ) from None
    return file
