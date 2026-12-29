"""VoxCPM2 on an NVIDIA GPU, with an AI-generated mark in every file. Not thread-safe."""

import gc
import io
import os
import random
from typing import Any

import numpy as np

from cueline_voice import SAMPLE_RATE, models, shims, tempo
from cueline_voice.speech import SpeechRequest

WATERMARK_RATE = 16000
WATERMARK_BLOCK = 30 * WATERMARK_RATE
WATERMARK_FULL_LEVEL = 0.003  # -50 dBFS
AI_GENERATED = (
    "AI-generated audio. DigitalSourceType: "
    "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"
)
# The model can stop a short sentence early; min_len rules out what even fast speech cannot fit.
# With a lower limit a fast speaker ends too soon, and the model fills the time with new words.
MAX_LETTERS_PER_SECOND = 20.0
# A take with a loud ending was cut mid-sound: retry with the next seed, keep the cleanest.
TAIL_SECONDS = 0.16
TRUNCATED_TAIL_RATIO = 0.35
MAX_TAKES = 3
FADE_SECONDS = 0.01
END_PAD_SECONDS = 0.15


class VoxCpmEngine:
    """The model and the watermark, loaded with the first request."""

    def __init__(self, gpu_uuid: str) -> None:
        self._gpu_uuid = gpu_uuid
        self._model: Any = None
        self._watermark: Any = None

    @property
    def loaded(self) -> bool:
        """Tell whether the model is on the graphics card."""
        return self._model is not None

    def unload(self) -> None:
        """Free the graphics card, also after a failed load."""
        import torch

        self._model = self._watermark = None
        gc.collect()
        torch.cuda.empty_cache()

    def speak(self, request: SpeechRequest) -> bytes:
        """Return a WAV or FLAC file. Raises MemoryError when the video memory runs out."""
        with shims.quiet():
            return self._speak(request)

    def _speak(self, request: SpeechRequest) -> bytes:
        import torch

        try:
            if not self.loaded:
                self._load()
            parts = [_finish(self._take(request, piece), pause) for piece, pause in request.pieces]
            audio = tempo.change(np.clip(np.concatenate(parts), -1.0, 1.0), request.speed)
            return _write(self._mark(audio), request.file_format)
        except torch.cuda.OutOfMemoryError as error:
            raise MemoryError from error

    def _load(self) -> None:
        os.environ["CUDA_VISIBLE_DEVICES"] = self._gpu_uuid  # the card that passed the check
        # The same seed must give the same audio; cuBLAS reads this when CUDA starts.
        os.environ["CUBLAS_WORKSPACE_CONFIG"] = ":4096:8"
        os.environ["HF_HUB_OFFLINE"] = os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        os.environ["NO_TORCH_COMPILE"] = "1"  # audioseal would need triton or a C compiler
        # audioseal lets torch.load run what the file says, so its checksum comes first.
        weights = models.checked_file("audioseal", "generator_base.pth")
        shims.install()
        import torch
        from audioseal.loader import AudioSeal
        from voxcpm import VoxCPM
        from voxcpm.model import voxcpm2

        voxcpm2.load_file = shims.map_weights
        torch.backends.cudnn.benchmark = False
        torch.backends.cudnn.deterministic = True
        torch.use_deterministic_algorithms(True, warn_only=True)

        # Create layers in bfloat16 on the GPU right away: no float32 copy of the weights in RAM.
        linear: Any = torch.nn.Linear
        linear_init = linear.__init__

        def lean_init(self: Any, *args: Any, **kwargs: Any) -> None:
            with torch.no_grad():
                linear_init(self, *args, **{"dtype": torch.bfloat16, "device": "cuda"} | kwargs)

        linear.__init__ = lean_init
        try:
            model = VoxCPM.from_pretrained(
                str(models.folder("voxcpm2")),
                load_denoiser=False,
                optimize=False,
                local_files_only=True,
                device="cuda",
            )
        finally:
            linear.__init__ = linear_init
        # The first synthesis sounds different from later ones with the same seed;
        # a short warm-up evens that out.
        model.generate(text="Tak.", inference_timesteps=2)
        self._watermark = AudioSeal.load_generator(str(weights), nbits=16).cuda().eval()
        self._model = model

    def _take(self, request: SpeechRequest, piece: str) -> np.ndarray:
        import torch

        sample = request.voice.samples[request.language]
        tts = self._model.tts_model
        token_seconds = tts.patch_size * tts.chunk_size / tts._encode_sample_rate
        letters = sum(c.isalpha() for c in piece)
        min_len = max(2, int(letters / MAX_LETTERS_PER_SECOND / token_seconds))
        best, best_ratio = np.zeros(0, dtype=np.float32), float("inf")
        for take in range(MAX_TAKES):
            for set_seed in (random.seed, np.random.seed, torch.manual_seed):
                set_seed(request.seed + take)
            wav = np.array(
                self._model.generate(
                    text=piece,
                    min_len=min_len,
                    cfg_value=request.cfg,
                    inference_timesteps=request.steps,
                    reference_wav_path=str(sample.path),
                    prompt_wav_path=str(sample.path),
                    prompt_text=sample.transcript,
                ),
                dtype=np.float32,
            )
            ratio = _level(wav[-int(TAIL_SECONDS * SAMPLE_RATE) :]) / (_level(wav) + 1e-9)
            if ratio < best_ratio:
                best, best_ratio = wav, ratio
            if ratio < TRUNCATED_TAIL_RATIO:
                break
        return best

    def _mark(self, audio: np.ndarray) -> np.ndarray:
        """Adds the AI-generated watermark; the band above 8 kHz stays as it was."""
        import soxr
        import torch

        low = torch.from_numpy(soxr.resample(audio, SAMPLE_RATE, WATERMARK_RATE)).cuda()[
            None, None
        ]
        message = torch.zeros(1, 16, device=low.device)  # without a fixed one it would be random
        with torch.inference_mode():  # in blocks: video memory grows with the length
            mark = torch.cat(
                [
                    self._watermark.get_watermark(block, message=message)
                    for block in torch.split(low, WATERMARK_BLOCK, -1)
                ],
                -1,
            )
            # The mark follows the level of the speech, so pauses stay silent.
            level = torch.nn.functional.avg_pool1d(low**2, 321, 1, 160).sqrt()
            shaped = (mark * (level / WATERMARK_FULL_LEVEL).clamp(max=1)).cpu().numpy()[0, 0]
        added = np.resize(soxr.resample(shaped, WATERMARK_RATE, SAMPLE_RATE), len(audio))
        if not (np.isfinite(added).all() and added.any()):
            raise RuntimeError("the watermark is empty")  # audio without a mark is never returned
        marked: np.ndarray = np.clip(audio + added, -1.0, 1.0)
        return marked


def _level(wav: np.ndarray) -> float:
    return float(np.sqrt(np.mean(wav**2)))


def _finish(wav: np.ndarray, pause: float) -> np.ndarray:
    fade = min(len(wav) // 2, int(FADE_SECONDS * SAMPLE_RATE))
    if fade > 0:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        wav[:fade] *= ramp
        wav[-fade:] *= ramp[::-1]
    return np.pad(wav, (0, int(END_PAD_SECONDS * SAMPLE_RATE) + int(pause * SAMPLE_RATE)))


def _write(samples: np.ndarray, file_format: str) -> bytes:
    import soundfile

    file = io.BytesIO()
    with soundfile.SoundFile(
        file, "w", SAMPLE_RATE, 1, "PCM_16", format=file_format.upper()
    ) as audio:
        audio.comment = AI_GENERATED  # WAV: LIST/INFO ICMT, FLAC: Vorbis COMMENT
        audio.write(samples)
    return file.getvalue()
