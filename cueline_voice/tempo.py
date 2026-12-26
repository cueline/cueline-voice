"""Changes speech tempo without changing pitch.

WSOLA: overlapping windows, each aligned with the previous one.
"""

import numpy as np

HOP = 960  # 20 ms at 48 kHz
WINDOW = 2 * HOP
SEARCH = 480  # +-10 ms, together more than one period of a low voice
FFT = 4096


def change(samples: np.ndarray, speed: float) -> np.ndarray:
    """Return the samples spoken faster (speed above 1) or slower."""
    if speed == 1.0:
        return samples
    length = round(len(samples) / speed)
    frames = length // HOP + 2
    pad = HOP + SEARCH
    source = np.pad(samples, (pad, pad + 2 * WINDOW + int(HOP * speed)))
    window = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(WINDOW) / WINDOW)
    out = np.zeros((frames + 1) * HOP)
    position = SEARCH
    for frame in range(frames):
        if frame:
            # Of all nearby positions take the one most similar to what would naturally come next.
            target = source[position + HOP :][:WINDOW]
            start = int(frame * HOP * speed)
            region = source[start : start + WINDOW + 2 * SEARCH].astype(np.float64)
            match = np.fft.irfft(
                np.fft.rfft(region, FFT) * np.conj(np.fft.rfft(target, FFT)), FFT
            )[: 2 * SEARCH + 1]
            energy = np.cumsum(np.concatenate(([0.0], region**2)))
            position = start + int(
                np.argmax(match / np.sqrt(energy[WINDOW:] - energy[:-WINDOW] + 1e-3))
            )
        out[frame * HOP :][:WINDOW] += window * source[position : position + WINDOW]
    return out[HOP : HOP + length].astype(np.float32)
