"""What the speech packages need around them.

install() puts stand-ins in place of two heavy packages; call it before importing voxcpm.

torchaudio: imported by voxcpm/model/voxcpm.py (the v1 model), never called for VoxCPM2.
librosa: VoxCPM2 calls only librosa.load(path, sr=, mono=True); librosa itself does the same.
Any other attribute raises, so a hidden use cannot pass silently.
"""

import contextlib
import importlib.machinery
import json
import os
import sys
import types
from collections.abc import Iterator
from typing import Any


def _module(name: str, **attrs: object) -> None:
    m = types.ModuleType(name)
    m.__spec__ = importlib.machinery.ModuleSpec(name, None)
    vars(m).update(attrs, __version__="0.0.0")
    sys.modules[name] = m


def _load(path: str, sr: int, mono: bool = True) -> tuple[Any, int]:
    import numpy as np
    import soundfile as sf
    import soxr

    y, rate = sf.read(path, dtype="float32", always_2d=True)
    y = y.mean(axis=1)
    if rate != sr:
        y = soxr.resample(y, rate, sr, quality="HQ")
    return np.ascontiguousarray(y, dtype=np.float32), sr


def map_weights(path: str, device: str = "cpu") -> dict[str, Any]:
    """Read a .safetensors file through a read-only mapping.

    The loader of safetensors maps it for writing, so Windows reserves memory for the whole file
    (4.6 GB), and the program crashes without an error when that much is not free.
    """
    import numpy as np
    import torch

    data = np.memmap(path, mode="r")
    start = 8 + int.from_bytes(data[:8].tobytes(), "little")
    header = json.loads(data[8:start].tobytes())
    header.pop("__metadata__", None)
    types = {"BF16": torch.bfloat16, "F16": torch.float16, "F32": torch.float32}
    return {
        name: torch.frombuffer(
            data[start + item["data_offsets"][0] : start + item["data_offsets"][1]],
            dtype=types[item["dtype"]],
        )
        .reshape(item["shape"])
        .to(device)
        for name, item in header.items()
    }


@contextlib.contextmanager
def quiet() -> Iterator[None]:
    """Discard what the packages print: progress, warnings and paths.

    A program that runs the server may never read its output, and a full pipe would stop it.
    """
    with (
        open(os.devnull, "w", encoding="utf-8") as nowhere,
        contextlib.redirect_stdout(nowhere),
        contextlib.redirect_stderr(nowhere),
    ):
        yield


def install() -> None:
    """Put both stand-ins in place."""
    _module("torchaudio")
    _module("librosa", load=_load)
