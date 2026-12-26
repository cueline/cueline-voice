"""The pinned model files: where they are, and how they get there."""

import hashlib
import shutil
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from cueline_voice.data import data_dir


@dataclass(frozen=True, slots=True)
class ModelFile:
    """One file and what it must be."""

    path: str
    size: int
    sha256: str


@dataclass(frozen=True, slots=True)
class Model:
    """One Hugging Face repository at a fixed commit."""

    repository: str
    commit: str
    files: tuple[ModelFile, ...]


MODELS = {
    "voxcpm2": Model(
        "openbmb/VoxCPM2",
        "7936080b41163874f38610f46f438e2c0757f9fd",
        (
            ModelFile(
                "model.safetensors",
                4_580_080_592,
                "f7f964cfa9da23653baec6e6f7750719977ad944ed9f95fe52fe3a620506891d",
            ),
            ModelFile(
                "audiovae.pth",
                376_951_122,
                "94b5d51e107e0507d4acc976cfdadb64edd6fd06d1f751dadbf2fd1594274bf1",
            ),
            ModelFile(
                "config.json",
                4_336,
                "405f0dcd92f7feba6011ed4eac5c8d4f74cba9712f07fd5cfa3063bbdd95402c",
            ),
            ModelFile(
                "tokenizer.json",
                3_676_772,
                "f8984687e4a92a3503d521396d454b7d68e9fdaab2a0288eb3536c7c1aa4bc20",
            ),
            ModelFile(
                "tokenizer_config.json",
                5_059,
                "e78a3ebb48a0b9437efd1823b6b726c823da89e49dd8bcc90c02419d9baa772b",
            ),
            ModelFile(
                "special_tokens_map.json",
                1_632,
                "068594063e37662c02b21acf42ebb334ef6a74fb810e68a2368f88f08351de76",
            ),
        ),
    ),
    "audioseal": Model(
        "facebook/audioseal",
        "3c19eba53390776cf2cc9ed5f6c9ac67ce72ecba",
        (
            ModelFile(
                "generator_base.pth",
                58_805_980,
                "7a845b5fbe9364a63a3909d8ab3fe064d13a76ae4c2e983573e08c69b7b51748",
            ),
            ModelFile(
                "detector_base.pth",
                34_667_641,
                "8a78e8a83584113523e161fc599fcab10fd0e94c04d2eb9d2fa1e9ec91ab69d9",
            ),
        ),
    ),
}


class DamagedFileError(Exception):
    """A downloaded file is not the pinned one."""


def folder(model_id: str) -> Path:
    """Return where the pinned version of a model is kept."""
    # The commit is part of the path, so an update never takes an old file for a new one.
    return data_dir() / "models" / model_id / MODELS[model_id].commit


def complete() -> bool:
    """Tell whether every model file is there; setup compares the checksums."""
    return all(
        target.is_file() and target.stat().st_size == size for _, target, size, _ in _files()
    )


def checked_file(model_id: str, name: str) -> Path:
    """Return a model file after comparing its checksum again."""
    path = folder(model_id) / name
    for _, target, _, sha256 in _files():
        if target == path and _digest(path) == sha256:
            return path
    raise DamagedFileError(f"{name} is not the pinned file. Run bootstrap.ps1 again.")


def download_all() -> None:
    """Download what is missing and remove models of an earlier version."""
    for file in _files():
        fetch(*file)
    for model_id in MODELS:  # after an update the previous model would only take up space
        current = folder(model_id)
        for other in current.parent.glob("*"):
            if other != current:
                shutil.rmtree(other)


def present_bytes() -> int:
    """Count what does not have to be downloaded again."""
    return sum(
        path.stat().st_size
        for _, target, _, _ in _files()
        for path in (target, _partial(target))
        if path.is_file()
    )


def fetch(url: str, target: Path, size: int, sha256: str) -> None:
    """Download one file; an interrupted download continues where it stopped."""
    if target.is_file():
        if _digest(target) == sha256:
            return
        target.unlink()
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = _partial(target)
    with open(partial, "a+b") as file:
        done = file.tell()
        if done < size:
            headers = {"User-Agent": "cueline-voice", "Range": f"bytes={done}-"}
            with urllib.request.urlopen(
                urllib.request.Request(url, headers=headers), timeout=60
            ) as response:
                if response.status != 206:  # the server sends the whole file again
                    file.truncate(0)
                    done = 0
                while done <= size and (block := response.read(1 << 20)):
                    file.write(block)
                    done += len(block)
                    print(
                        f"\r{target.name}: {done / 1e6:,.0f} of {size / 1e6:,.0f} MB",
                        end="",
                        flush=True,
                    )
            print()
        if done < size:
            raise ConnectionError("download interrupted")
    if _digest(partial) != sha256:
        partial.unlink()
        raise DamagedFileError(
            f"{target.name} failed the SHA-256 check and was removed. Run bootstrap.ps1 again."
        )
    partial.replace(target)


def _files() -> Iterator[tuple[str, Path, int, str]]:
    for model_id, model in MODELS.items():
        source = f"https://huggingface.co/{model.repository}/resolve/{model.commit}/"
        for file in model.files:
            yield source + file.path, folder(model_id) / file.path, file.size, file.sha256


def _partial(target: Path) -> Path:
    return target.with_name(target.name + ".partial")


def _digest(path: Path) -> str:
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()
