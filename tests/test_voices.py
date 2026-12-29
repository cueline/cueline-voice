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
        for language in voices.TRANSCRIPTS:
            with (
                self.subTest(language=language),
                mock.patch.dict(voices.TRANSCRIPTS, {language: "Other words."}),
            ):
                self.assertNotEqual(
                    voices.load_voices()["cv-f1"].revision, first["cv-f1"].revision
                )

    def test_every_voice_speaks_every_language_and_polish_by_default(self):
        self.assertEqual(voices.DEFAULT_LANGUAGE, "pl")
        for voice in voices.load_voices().values():
            with self.subTest(voice=voice.id):
                self.assertEqual(tuple(voice.samples), voices.LANGUAGES)
                self.assertEqual(voice.samples["pl"].path, voices.FOLDER / f"{voice.id}.wav")


if __name__ == "__main__":
    unittest.main()
