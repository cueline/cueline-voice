"""Does an audio file carry the AI-generated mark of this program. Runs without a graphics card."""

from collections.abc import Sequence
from pathlib import Path

from cueline_voice import models, shims

RATE = 16000  # of the detector
BLOCK, SHORTEST = 10 * RATE, RATE
# Pauses are not marked, so speech with long ones has little. Without the mark: 0.07 at most.
MIN_SHARE = 0.15
# The engine hides 16 zeros. Other sounds can look marked, but their message is random.
MAX_WRONG_BITS = 2


class NotAudioError(Exception):
    """The file is not audio that can be read."""


def has_mark(path: Path) -> bool:
    """Tell whether any part of the file is marked. Raises NotAudioError."""
    import numpy as np
    import soundfile
    import soxr

    try:
        audio, rate = soundfile.read(path, dtype="float32", always_2d=True)
    except (soundfile.LibsndfileError, TypeError) as error:  # TypeError: a .raw file
        raise NotAudioError("The file is not audio that can be read.") from error
    # audioseal lets torch.load run what the file says, so its checksum comes first.
    weights = models.checked_file("audioseal", "detector_base.pth")
    with shims.quiet():
        import torch
        from audioseal.loader import AudioSeal

        detector = AudioSeal.load_detector(str(weights), nbits=16).eval()
        samples = soxr.resample(audio.mean(axis=1), rate, RATE)
        samples = np.pad(samples, (0, max(0, SHORTEST - len(samples))))
        for block in torch.split(torch.from_numpy(samples), BLOCK):
            if len(block) < SHORTEST:  # the last moment of a long file says nothing
                continue
            with torch.inference_mode():
                marked, message = detector(block[None, None])
            if is_ours((marked[0, 1] > 0.5).float().mean().item(), message[0].tolist()):
                return True
    return False


def is_ours(share: float, message: Sequence[float]) -> bool:
    """Judge the share of marked audio and the probability of a one in each bit."""
    return share > MIN_SHARE and sum(bit > 0.5 for bit in message) <= MAX_WRONG_BITS
