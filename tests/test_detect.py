"""The rule is tested on numbers; the real detector runs where the program is installed."""

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from cueline_voice import detect, engine, models, shims


class RuleTests(unittest.TestCase):
    def test_mark_needs_enough_marked_audio_and_our_message(self):
        ours, other = [0.3] * 15 + [0.5001], [0.3] * 8 + [0.7] * 8
        for share, message, expected in (
            (0.21, ours, True),  # speech with long pauses, or a part of another recording
            (0.07, ours, False),  # the highest result of speech without the mark
            (0.99, other, False),  # a pure tone looks marked, but holds no message
        ):
            with self.subTest(share=share):
                self.assertEqual(detect.is_ours(share, message), expected)


SAMPLE = Path(__file__).parents[1] / "voices" / "cv-f1.wav"
INSTALLED = importlib.util.find_spec("audioseal") and models.complete()


@unittest.skipUnless(INSTALLED, "the program is not installed")
class DetectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # As the engine sets it. audioseal reads it only once, when the first test imports it.
        cls.enterClassContext(mock.patch.dict(os.environ, {"NO_TORCH_COMPILE": "1"}))

    def test_file_without_a_mark(self):
        import soundfile

        with tempfile.TemporaryDirectory() as folder:
            for seconds in (0.01, 31):  # shorter than one block, and more than one
                path = Path(folder) / "noise.wav"
                noise = np.random.default_rng(1).normal(0, 0.1, int(seconds * 48000))
                soundfile.write(path, noise, 48000)
                self.assertFalse(detect.has_mark(path))

    def test_mark_of_the_engine_is_found(self):
        import soundfile
        import torch
        from audioseal.loader import AudioSeal

        speech, _ = soundfile.read(SAMPLE, dtype="float32")
        voxcpm = engine.VoxCpmEngine("")
        weights = models.checked_file("audioseal", "generator_base.pth")
        with shims.quiet(), mock.patch.object(torch.Tensor, "cuda", lambda tensor: tensor):
            voxcpm._watermark = AudioSeal.load_generator(str(weights), nbits=16).eval()
            marked = voxcpm._mark(speech)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "speech.wav"
            for audio, expected in ((speech, False), (marked, True)):
                path.write_bytes(engine._write(audio, "wav"))
                self.assertEqual(detect.has_mark(path), expected)

    def test_file_that_is_not_audio(self):
        with tempfile.TemporaryDirectory() as folder:
            raw = Path(folder) / "speech.raw"  # soundfile wants to be told what is in it
            raw.write_bytes(bytes(1000))
            for path in (Path(__file__), raw):
                with self.subTest(path=path.name), self.assertRaises(detect.NotAudioError):
                    detect.has_mark(path)


if __name__ == "__main__":
    unittest.main()
