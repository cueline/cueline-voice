"""Can this computer run Cueline Voice, and how long will a text take. Standard library only."""

import ctypes
import os
import platform
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cueline_voice import models
from cueline_voice.data import data_dir

MIN_VRAM_MIB = 11000  # "12 GB" cards report a bit less than 12288 MiB
INSTALL_GB = 11  # with the downloads that setup removes at the end
SPEECH_PER_CHAR = 0.063  # seconds of speech per character
WORK_FACTOR = (
    1.3,
    3.7,
)  # work time / speech time on the reference card: free and busy video memory
REFERENCE_GPU = "NVIDIA GeForce RTX 5070 Ti Laptop GPU, 12 GB"


@dataclass(frozen=True, slots=True)
class Gpu:
    """One NVIDIA graphics card, as nvidia-smi describes it."""

    name: str
    memory_mib: int
    driver: str
    compute: str  # CUDA compute capability
    uuid: str


@dataclass(frozen=True, slots=True)
class Hardware:
    """What the requirements are compared with."""

    system: str
    gpu: Gpu | None
    ram_gib: float | None
    disk_free_gb: float
    disk_needed_gb: float


class CharactersError(Exception):
    """The number of characters cannot be used."""


def check(characters: int = 1800) -> dict[str, Any]:
    """Check this computer. Raises CharactersError."""
    if type(characters) is not int or not 0 < characters <= 1_000_000:
        raise CharactersError("characters must be a whole number from 1 to 1000000")
    return assess(characters, read_hardware())


def assess(characters: int, hardware: Hardware) -> dict[str, Any]:
    """Compare hardware with the requirements, for people, --json and MCP."""
    gpu, speech = hardware.gpu, characters * SPEECH_PER_CHAR
    reasons = [{"code": code, "message": message} for code, message in _reasons(hardware)]
    return {
        "canRun": not reasons,
        "reasons": reasons,
        "hardware": {
            "os": hardware.system,
            "gpu": gpu and {"name": gpu.name, "memoryMiB": gpu.memory_mib, "driver": gpu.driver},
            "ramGiB": hardware.ram_gib,
            "diskFreeGB": hardware.disk_free_gb,
            "diskNeededGB": hardware.disk_needed_gb,
        },
        "characters": characters,
        "speechSeconds": round(speech),
        "workSeconds": {
            "min": round(speech * WORK_FACTOR[0]),
            "max": round(speech * WORK_FACTOR[1]),
        },
        "referenceGpu": REFERENCE_GPU,
    }


def report(result: dict[str, Any]) -> str:
    """Return the answer as text."""
    hardware, work, gpu = result["hardware"], result["workSeconds"], result["hardware"]["gpu"]
    lines = [
        "YES - this computer can run Cueline Voice."
        if result["canRun"]
        else "NO - this computer cannot run Cueline Voice yet.",
        f"  GPU      {gpu['name']}, {gpu['memoryMiB'] / 1024:.1f} GB, driver {gpu['driver']}"
        if gpu
        else "  GPU      none found",
        f"  Memory   {hardware['ramGiB'] or '?'} GB",
        f"  Disk     {hardware['diskFreeGB']} GB free, {hardware['diskNeededGB']} GB needed",
        *(f"  [{reason['code']}] {reason['message']}" for reason in result["reasons"]),
    ]
    if result["canRun"]:
        lines += [
            f"Time for {result['characters']:,} characters: "
            f"{work['min']} to {work['max']} seconds of work "
            f"for {result['speechSeconds']} seconds of speech.",
            f"  This is an ESTIMATE from another computer ({result['referenceGpu']}).",
        ]
    return "\n".join(lines)


def read_hardware() -> Hardware:
    """Look at this computer."""
    kib = ctypes.c_ulonglong()
    if hasattr(ctypes, "windll"):
        ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(kib))
    root = data_dir()
    disk = next((folder for folder in (root, *root.parents) if folder.exists()), None)
    # What is already downloaded does not have to fit again.
    present = (_size(root / "runtime") + models.present_bytes()) / 1e9
    return Hardware(
        system=f"{platform.system()} {platform.machine()}",
        gpu=_best_gpu(),
        ram_gib=round(kib.value / 2**20, 1) or None,
        disk_free_gb=round(shutil.disk_usage(disk).free / 1e9, 1) if disk else 0,
        disk_needed_gb=round(max(1, INSTALL_GB - present), 1),
    )


def usable_gpu() -> Gpu | None:
    """Return the best card if it meets the requirements."""
    gpu = _best_gpu()
    return gpu if gpu and not _gpu_reasons(gpu) else None


def parse_gpus(csv: str) -> list[Gpu]:
    """Read the table that nvidia-smi prints."""
    gpus = []
    for line in csv.splitlines():
        try:
            name, memory, driver, compute, uuid = [cell.strip() for cell in line.split(",")]
            _version(driver), _version(compute)
            gpus.append(Gpu(name, int(memory), driver, compute, uuid))
        except ValueError:  # a card without this data cannot be used
            continue
    return gpus


def _best_gpu() -> Gpu | None:
    # A full path: PATH could offer another program with this name.
    smi = os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "nvidia-smi.exe")
    query = "--query-gpu=name,memory.total,driver_version,compute_cap,uuid"
    try:
        run = subprocess.run(
            [smi, query, "--format=csv,noheader,nounits"],
            capture_output=True,
            check=False,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return max(
        parse_gpus(run.stdout),
        key=lambda gpu: (not _gpu_reasons(gpu), gpu.memory_mib),
        default=None,
    )


def _reasons(hardware: Hardware) -> list[tuple[str, str]]:
    reasons = []
    if hardware.system.lower() != "windows amd64":
        reasons.append(("os_unsupported", "Use 64-bit Windows on an Intel or AMD processor."))
    if hardware.gpu is None:
        reasons.append(
            ("no_gpu", "Use a computer with an NVIDIA GPU and install the NVIDIA driver.")
        )
    if hardware.ram_gib and hardware.ram_gib < 15:
        reasons.append(("ram_too_small", "Use a computer with 16 GB of memory or more."))
    if hardware.disk_free_gb < hardware.disk_needed_gb:
        reasons.append(
            ("disk_full", f"Free up disk space: {hardware.disk_needed_gb} GB is needed.")
        )
    return reasons + (_gpu_reasons(hardware.gpu) if hardware.gpu else [])


def _gpu_reasons(gpu: Gpu) -> list[tuple[str, str]]:
    reasons = []
    if gpu.memory_mib < MIN_VRAM_MIB:
        reasons.append(("vram_too_small", "Use an NVIDIA GPU with 12 GB of video memory or more."))
    if _version(gpu.compute) < (7, 5):
        reasons.append(
            ("gpu_too_old", "Use a newer NVIDIA GPU (compute capability 7.5 or higher).")
        )
    if _version(gpu.driver) < (580,):
        reasons.append(("driver_too_old", "Update the NVIDIA driver to version 580 or newer."))
    return reasons


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


def _size(folder: Path) -> int:
    total = 0
    for parent, _, names in os.walk(folder):
        for name in names:
            try:
                total += os.path.getsize(os.path.join(parent, name))
            except OSError:  # setup may be moving it right now
                continue
    return total
