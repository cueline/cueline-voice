"""The built-in voices: synthetic samples that the model imitates, and the words in them."""

import hashlib
from dataclasses import dataclass
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "voices"
ENGINE_VERSION = 1  # raise it when the same request starts to sound different
DEFAULT_LANGUAGE = "pl"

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
ENGLISH = (
    "Hello there. Today I'll show you how it all works. First we open the program, "
    "then we choose a task and check what has to be done. It really is quite "
    "simple, and if something goes wrong, you can always start over."
)
# What the samples in the other languages say; the Polish words stand next to each voice.
TRANSCRIPTS = {
    "en-US": ENGLISH,
    "en-GB": ENGLISH,
    "de": (
        "Guten Tag. Heute zeige ich Ihnen, wie das alles funktioniert. Zuerst öffnen "
        "wir das Programm, dann wählen wir eine Aufgabe und prüfen, was zu tun ist. "
        "Das ist wirklich einfach, und wenn etwas schiefgeht, können Sie jederzeit neu "
        "anfangen."
    ),
    "fr": (
        "Bonjour. Aujourd'hui, je vais vous montrer comment tout cela fonctionne. "
        "D'abord, nous ouvrons le programme, puis nous choisissons une tâche et nous "
        "vérifions ce qu'il faut faire. C'est vraiment simple, et si quelque chose se "
        "passe mal, vous pouvez toujours recommencer."
    ),
    "es": (
        "Buenos días. Hoy les voy a mostrar cómo funciona todo. Primero abrimos el "
        "programa, luego elegimos una tarea y comprobamos lo que hay que hacer. Es "
        "realmente sencillo, y si algo sale mal, siempre se puede volver a empezar."
    ),
    "it": (
        "Buongiorno. Oggi vi mostro come funziona tutto. Prima apriamo il programma, "
        "poi scegliamo un'attività e controlliamo che cosa bisogna fare. È davvero "
        "semplice, e se qualcosa va storto, si può sempre ricominciare."
    ),
    "ru": (
        "Добрый день. Сегодня я покажу, как всё это работает. Сначала мы открываем "
        "программу, потом выбираем задачу и проверяем, что нужно сделать. Это "
        "действительно просто, а если что-то пойдёт не так, всегда можно начать "
        "сначала."
    ),
    "uk": (
        "Добрий день. Сьогодні я покажу, як усе це працює. Спочатку ми відкриваємо "
        "програму, потім вибираємо завдання і перевіряємо, що потрібно зробити. Це "
        "справді просто, а якщо щось піде не так, завжди можна почати спочатку."
    ),
}
LANGUAGES = (DEFAULT_LANGUAGE, *TRANSCRIPTS)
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
class Sample:
    """A recording that the model imitates, accent included, and the words in it."""

    path: Path
    transcript: str


@dataclass(frozen=True, slots=True)
class Voice:
    """One character with a sample for each language, and a revision for caches."""

    id: str
    name: str
    samples: dict[str, Sample]
    revision: str  # changes with the sound in any language


def load_voices() -> dict[str, Voice]:
    voices = {}
    for voice_id, name, transcript in BUILT_IN:
        samples = {DEFAULT_LANGUAGE: Sample(FOLDER / f"{voice_id}.wav", transcript)}
        for language, words in TRANSCRIPTS.items():
            samples[language] = Sample(FOLDER / f"{voice_id}.{language}.flac", words)
        digest = hashlib.sha256(f"{ENGINE_VERSION}\n".encode())
        for language, sample in samples.items():
            digest.update(f"{language}\n{sample.transcript}\n".encode() + sample.path.read_bytes())
        voices[voice_id] = Voice(voice_id, name, samples, digest.hexdigest())
    return voices
