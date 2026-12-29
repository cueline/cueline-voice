import contextlib
import importlib.util
import io
import sys
import types
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

import numpy as np

from cueline_voice import engine, shims
from cueline_voice.speech import SpeechRequest
from cueline_voice.voices import Sample, Voice

SAMPLES = {
    "pl": Sample(Path("f1.wav"), "Cześć."),
    "de": Sample(Path("f1.de.flac"), "Hallo."),
}
VOICE = Voice("cv-f1", "Justyna", SAMPLES, "r1")
REQUEST = SpeechRequest(
    VOICE, "de", (("Hello there my friend.", 0),), "wav", speed=1.0, cfg=1.5, steps=7, seed=40
)


class OutOfMemoryError(RuntimeError):
    pass


class EngineTests(unittest.TestCase):
    """torch, the model and the watermark are fake: this checks how the engine uses them."""

    def setUp(self):
        self.torch = mock.MagicMock(
            cuda=mock.Mock(OutOfMemoryError=OutOfMemoryError),
            nn=mock.MagicMock(Linear=type("Linear", (), {})),
        )
        self.endings = []  # loudness of the ending of each take; quiet when empty
        self.model = mock.Mock(
            tts_model=types.SimpleNamespace(
                _encode_sample_rate=16000, patch_size=4, chunk_size=640
            )
        )
        self.model.generate.side_effect = self.generate
        voxcpm = types.SimpleNamespace(
            VoxCPM=mock.Mock(from_pretrained=mock.Mock(return_value=self.model))
        )
        self.voxcpm2 = types.SimpleNamespace()
        voxcpm_model = types.SimpleNamespace(voxcpm2=self.voxcpm2)
        soxr = types.SimpleNamespace(resample=lambda samples, *_, **__: samples)
        self.mark = np.full((1, 1, 1000), 0.001, dtype=np.float32)
        self.torch.cat.return_value.__mul__.return_value.cpu.return_value.numpy = lambda: self.mark
        for patch in (
            mock.patch.dict(
                sys.modules,
                {
                    "torch": self.torch,
                    "voxcpm": voxcpm,
                    "voxcpm.model": voxcpm_model,
                    "soxr": soxr,
                    "audioseal": mock.MagicMock(),
                    "audioseal.loader": mock.MagicMock(),
                },
            ),
            mock.patch.dict(engine.os.environ),
            mock.patch.object(engine, "_write", lambda samples, file_format: samples),
            mock.patch.object(engine.models, "checked_file", lambda *names: Path(*names)),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.engine = engine.VoxCpmEngine("GPU-1")

    def generate(self, **request):
        ending = self.endings.pop(0) if self.endings and "prompt_text" in request else 0.0
        return np.concatenate([np.ones(48000), np.full(9600, ending)])

    def test_request_settings_reach_the_model(self):
        self.engine.speak(REQUEST)
        sent = self.model.generate.call_args.kwargs
        self.assertEqual(
            (
                sent["cfg_value"],
                sent["inference_timesteps"],
                sent["prompt_text"],
                sent["prompt_wav_path"],
                sent["reference_wav_path"],
            ),
            (1.5, 7, "Hallo.", "f1.de.flac", "f1.de.flac"),
        )
        self.assertEqual(sent["min_len"], 5)  # 18 letters, at most 20 a second, 0.16 s a token
        self.torch.manual_seed.assert_called_with(40)
        self.assertEqual(engine.os.environ["CUDA_VISIBLE_DEVICES"], "GPU-1")

    def test_take_that_was_cut_off_is_repeated_with_the_next_seed(self):
        self.endings = [1.0, 0.0]
        self.engine.speak(REQUEST)
        self.assertEqual(
            [call.args[0] for call in self.torch.manual_seed.call_args_list], [40, 41]
        )

    def test_cleanest_take_wins_when_all_are_cut_off(self):
        self.endings = [1.0, 0.6, 0.8]
        audio = self.engine.speak(REQUEST)
        self.assertAlmostEqual(float(audio[50000]), 0.601, places=3)

    def test_chatter_of_the_model_does_not_reach_the_output(self):
        # A program that starts the server may never read its output; a full pipe would stop it.
        def chatty(**request):
            print("noise")
            print("noise", file=sys.stderr)
            return self.generate(**request)

        self.model.generate.side_effect = chatty
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.engine.speak(REQUEST)
        self.assertEqual(out.getvalue(), "")

    def test_pieces_are_separated_by_their_pauses(self):
        lengths = [
            len(self.engine.speak(replace(REQUEST, pieces=(("One.", pause), ("Two.", 0)))))
            for pause in (0, 0.5)
        ]
        self.assertEqual(lengths[1] - lengths[0], 24000)

    def test_loading_leaves_torch_as_it_was_and_unloading_frees_the_card(self):
        before = self.torch.nn.Linear.__init__
        self.engine.speak(REQUEST)
        self.assertIs(self.torch.nn.Linear.__init__, before)
        self.assertTrue(self.engine.loaded)
        self.assertIs(self.voxcpm2.load_file, shims.map_weights)
        self.engine.unload()
        self.assertFalse(self.engine.loaded)
        self.torch.cuda.empty_cache.assert_called_once()

    def test_every_result_has_the_watermark(self):
        for speed in (1.0, 1.25):
            audio = self.engine.speak(replace(REQUEST, speed=speed))
            self.assertAlmostEqual(float(audio[-1]), 0.001)  # the end is silent without the mark

    def test_audio_without_a_watermark_is_never_returned(self):
        for mark in (np.zeros((1, 1, 9)), np.full((1, 1, 9), np.nan)):
            self.mark = mark
            with self.assertRaises(RuntimeError):
                self.engine.speak(REQUEST)

    def test_full_video_memory_is_a_memory_error(self):
        self.model.generate.side_effect = OutOfMemoryError
        with self.assertRaises(MemoryError):
            self.engine.speak(REQUEST)


@unittest.skipUnless(importlib.util.find_spec("soundfile"), "soundfile is not installed")
class FileTests(unittest.TestCase):
    def test_files_say_they_are_ai_generated(self):
        import soundfile

        for file_format in ("wav", "flac"):
            with soundfile.SoundFile(
                io.BytesIO(engine._write(np.zeros(4800, dtype=np.float32), file_format))
            ) as file:
                self.assertEqual(
                    (file.frames, file.samplerate, file.subtype), (4800, 48000, "PCM_16")
                )
                self.assertIn("digitalsourcetype/trainedAlgorithmicMedia", file.comment)


if __name__ == "__main__":
    unittest.main()
