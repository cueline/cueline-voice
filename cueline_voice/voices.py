"""The built-in voices: synthetic samples that the model imitates, and the words in them."""

import hashlib
from dataclasses import dataclass
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "voices"
ENGINE_VERSION = 1  # raise it when the same request starts to sound different
LANGUAGES = ("pl", "en")

CALM = (
    "Dzień dobry. Mówię spokojnie, wyraźnie i bez pośpiechu. Rano piję kawę i czytam "
    "wiadomości, a wieczorem chętnie wychodzę na spacer. Jutro ma być słonecznie, więc pewnie"
    " pojadę rowerem nad rzekę i wrócę dopiero na kolację."
)
GUIDE = (
    "Dzień dobry. Dzisiaj opowiem ci, jak to działa. Najpierw otwieramy program, potem "
    "wybieramy zadanie i sprawdzamy, co trzeba zrobić. To naprawdę proste, a jeśli coś "
    "pójdzie nie tak, zawsze można spróbować jeszcze raz."
)
BUILT_IN = (
    ("cv-f1", "Justyna", CALM),
    ("cv-f2", "Sylwia", CALM),
    ("cv-f3", "Dorota", CALM),
    ("cv-m1", "Szymon", CALM),
    ("cv-m2", "Mateusz", CALM),
    ("cv-m3", "Leszek", CALM),
    ("cv-f4", "Martyna", GUIDE),
    ("cv-m4", "Igor", GUIDE),
    ("cv-k1", "Henio", GUIDE),
    ("cv-k2", "Marysia", GUIDE),
    ("cv-o1", "Henryk", GUIDE),
    ("cv-o2", "Jadwiga", GUIDE),
)


@dataclass(frozen=True, slots=True)
class Voice:
    """A sample, the words in it, and a revision for caches."""

    id: str
    name: str
    transcript: str
    sample: Path
    revision: str  # changes with the sound


def load_voices() -> dict[str, Voice]:
    voices = {}
    for voice_id, name, transcript in BUILT_IN:
        sample = FOLDER / f"{voice_id}.wav"
        content = f"{ENGINE_VERSION}\n{transcript}\n".encode() + sample.read_bytes()
        voices[voice_id] = Voice(
            voice_id, name, transcript, sample, hashlib.sha256(content).hexdigest()
        )
    return voices
