import logging
import threading
import time
import unittest
from unittest import mock

from cueline_voice import speech


class FakeEngine:
    def __init__(self):
        self.loaded, self.error, self.spoken, self.unloads = False, None, 0, 0
        self.go = threading.Event()
        self.go.set()

    def speak(self, *_):
        self.go.wait(20)
        self.loaded = True
        self.spoken += 1
        if self.error:
            raise self.error
        return b"audio"

    def unload(self):
        self.loaded = False
        self.unloads += 1


class SpeakerTests(unittest.TestCase):
    def setUp(self):
        self.engine = FakeEngine()
        self.speaker = speech.Speaker(lambda: self.engine)
        speech.log.setLevel(logging.ERROR)

    def speak(self, client_left=lambda: False):
        return self.speaker.speak(None, client_left)

    def in_background(self, count, **options):
        results = []
        threads = [
            threading.Thread(target=lambda: results.append(self.speak(**options)))
            for _ in range(count)
        ]
        for thread in threads:
            thread.start()
        return results, threads

    def until(self, done):
        end = time.monotonic() + 5
        while not done():
            self.assertLess(time.monotonic(), end, "waited too long")
            time.sleep(0.01)

    def test_one_speaks_three_wait_and_the_next_is_refused(self):
        self.engine.go.clear()
        results, threads = self.in_background(4)
        self.until(lambda: self.speaker._places._value == 0)
        with self.assertRaises(speech.BusyError):
            self.speak()
        self.engine.go.set()
        for thread in threads:
            thread.join(10)
        self.assertEqual(results, [b"audio"] * 4)

    def test_client_that_leaves_the_queue_is_not_spoken_and_frees_its_place(self):
        self.engine.go.clear()
        _, first = self.in_background(1)
        self.until(self.speaker._gpu.locked)
        self.assertIsNone(self.speak(client_left=lambda: True))
        self.engine.go.set()
        first[0].join(10)
        self.assertIsNone(self.speak(client_left=lambda: True))  # left just before its turn
        self.assertEqual((self.engine.spoken, self.speaker._places._value), (1, 4))

    def test_every_failure_frees_the_card_and_hides_the_details(self):
        for error, words in (
            (MemoryError(), "video memory"),
            (RuntimeError("C:/secret"), "bootstrap.ps1"),
            (ValueError(), "failed"),
        ):
            self.engine.error, before = error, self.engine.unloads
            for _ in range(5):  # more than there are places in the queue
                with (
                    self.subTest(error=error),
                    self.assertRaisesRegex(speech.SpeechError, words) as raised,
                    self.assertLogs(speech.log) as logs,
                ):
                    speech.log.error("something is always logged here")
                    self.speak()
                self.assertNotIn("secret", str(raised.exception) + str(logs.output))
                self.assertIsNone(raised.exception.__context__)  # it would keep the tensors alive
            self.assertEqual(self.engine.unloads - before, 5)
        self.engine.error = None
        self.assertEqual(self.speak(), b"audio")

    def test_engine_that_cannot_start_is_reported(self):
        speaker = speech.Speaker(mock.Mock(side_effect=ImportError))
        with self.assertRaises(speech.SpeechError), self.assertLogs(speech.log):
            speaker.speak(None, lambda: False)

    def test_model_can_be_unloaded_while_its_state_is_read(self):
        engine = self.engine
        engine.loaded = True

        reads = [engine]  # then None, as if another thread unloaded it

        class Unloading(speech.Speaker):
            @property
            def _engine(self):
                return reads.pop() if reads else None

            @_engine.setter
            def _engine(self, value):
                pass

        self.assertTrue(Unloading(lambda: engine).loaded)

    def test_only_an_idle_model_is_unloaded(self):
        self.speak()
        self.speaker.unload_if_idle()
        self.assertEqual(self.engine.unloads, 0)
        with mock.patch.object(speech, "IDLE_SECONDS", -1):
            with self.speaker._gpu:
                self.speaker.unload_if_idle()
            self.assertEqual(self.engine.unloads, 0)
            self.speaker.unload_if_idle()
        self.assertEqual((self.engine.unloads, self.speaker.loaded), (1, False))


if __name__ == "__main__":
    unittest.main()
