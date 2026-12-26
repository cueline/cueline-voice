import unittest
from unittest import mock

from cueline_voice import voices


class VoiceTests(unittest.TestCase):
    def test_revision_changes_with_everything_that_changes_the_sound(self):
        first = voices.load_voices()
        self.assertEqual(len({voice.revision for voice in first.values()}), 12)
        self.assertEqual(voices.load_voices(), first)
        with mock.patch.object(voices, "ENGINE_VERSION", 99):
            self.assertNotEqual(voices.load_voices()["cv-f1"].revision, first["cv-f1"].revision)
        with mock.patch.object(voices, "BUILT_IN", (("cv-f1", "Justyna", "Other words."),)):
            self.assertNotEqual(voices.load_voices()["cv-f1"].revision, first["cv-f1"].revision)


if __name__ == "__main__":
    unittest.main()
