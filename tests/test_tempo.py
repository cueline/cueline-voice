import unittest

import numpy as np

from cueline_voice import tempo

RATE = 48000


def pitch(samples):
    middle = samples[RATE // 4 : -RATE // 4]
    spectrum = np.abs(np.fft.rfft(middle * np.hanning(len(middle)), 8 * RATE))
    return np.argmax(spectrum) / 8


class TempoTests(unittest.TestCase):
    def test_normal_speed_returns_the_input(self):
        samples = np.ones(10, dtype=np.float32)
        self.assertIs(tempo.change(samples, 1.0), samples)

    def test_length_follows_speed_and_pitch_and_level_stay(self):
        time = np.arange(2 * RATE) / RATE
        for tone in (85, 220):
            samples = (
                sum(np.sin(2 * np.pi * tone * n * time) / n for n in (1, 2, 3)).astype(np.float32)
                / 4
            )
            for speed in (0.7, 0.9, 1.1, 1.3):
                with self.subTest(tone=tone, speed=speed):
                    result = tempo.change(samples, speed)
                    self.assertEqual(result.dtype, np.float32)
                    self.assertAlmostEqual(len(result) * speed / len(samples), 1, delta=0.02)
                    self.assertAlmostEqual(pitch(result) / tone, 1, delta=0.01)
                    self.assertAlmostEqual(np.std(result) / np.std(samples), 1, delta=0.05)

    def test_content_moves_with_the_tempo(self):
        samples = np.zeros(2 * RATE, dtype=np.float32)
        samples[RATE:] = np.sin(2 * np.pi * 200 * np.arange(RATE) / RATE)
        for speed in (0.7, 1.3):
            start = np.argmax(np.abs(tempo.change(samples, speed)) > 0.5) / RATE
            self.assertAlmostEqual(start, 1 / speed, delta=0.04)

    def test_very_short_input(self):
        self.assertEqual(len(tempo.change(np.ones(100, dtype=np.float32), 0.8)), 125)


if __name__ == "__main__":
    unittest.main()
