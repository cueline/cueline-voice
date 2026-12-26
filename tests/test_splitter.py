import unittest

from cueline_voice.splitter import chunks


class SplitterTests(unittest.TestCase):
    def test_longest_input_keeps_every_chunk_within_the_limit(self):
        for part in ("Ala ma kota, a kot ma Alę i tak dalej ", "Krótkie zdanie. ", "abcdefgh"):
            with self.subTest(part):
                sizes = [len(text) for text, _ in chunks((part * 4096)[:4096])]
                self.assertTrue(sizes and min(sizes) > 0 and max(sizes) <= 400)

    def test_abbreviation_or_initial_does_not_end_the_sentence(self):
        for sentence in ("Oni np. Kowalski przyszli.", "Oni i J. Nowak przyszli."):
            with self.subTest(sentence):
                result = chunks("Są tu różni ludzie. " + sentence, max_chars=30)
                texts = [text for text, _ in result]
                self.assertEqual(texts, ["Są tu różni ludzie.", sentence])

    def test_short_line_joins_the_next_line_of_the_same_stanza(self):
        self.assertEqual(chunks("krótki wers\ndrugi wers"), [("krótki wers, drugi wers.", 0)])

    def test_empty_line_does_not_join_stanzas(self):
        self.assertEqual(
            chunks("krótki wers\r\n \r\ndrugi wers"), [("krótki wers,", 0.6), ("drugi wers.", 0)]
        )

    def test_pause_depends_on_the_boundary(self):
        text = (
            "Pierwsze zdanie jest tutaj. Drugie zdanie jest tutaj.\nTrzeci wers.\n\nNowa strofa."
        )
        self.assertEqual(
            [pause for _, pause in chunks(text, max_chars=40, min_chars=0)], [0.15, 0.3, 0.6, 0]
        )

    def test_quotes_and_brackets_go_away_and_the_end_gets_a_period(self):
        for text, expected in (
            ("Powiedział „tak” (cicho) i wyszedł", "Powiedział tak, cicho, i wyszedł."),
            ("Ala (psa)", "Ala, psa."),
            ("Ala ma kota;", "Ala ma kota."),
            ("Czy Ala ma kota?", "Czy Ala ma kota?"),
        ):
            with self.subTest(text):
                self.assertEqual(chunks(text), [(expected, 0)])

    def test_nothing_to_speak_gives_no_chunks(self):
        self.assertEqual(chunks(" \n\n... (!) \n"), [])


if __name__ == "__main__":
    unittest.main()
