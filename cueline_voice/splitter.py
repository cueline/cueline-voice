"""Splits text into pieces that the model reads reliably, with a pause after each."""

import re
from collections.abc import Iterator

MAX_CHARS, MIN_CHARS = 400, 60
SENTENCE_PAUSE, LINE_PAUSE, STANZA_PAUSE = 0.15, 0.3, 0.6

END = ".!?…"
PUNCTUATION = END + ",;:–"
OPENERS = "\"„“«‚‘’'(["
# Polish abbreviations whose period does not end a sentence.
ABBREVIATIONS = set(
    "np św ks dr prof inż mgr im ul al pl os tzw tzn tj itd itp m.in r w godz min ok wg nr "
    "str zob por cd jw pt tys mln mld zł gr kpt płk gen mjr ppłk ob sp b "
    "ś.p n.p.m p.n.e n.e".split()
)
SENTENCE_END = re.compile(r"""([.!?…]+)["”“»’')\]]*(?=\s|$)""")
CUT = re.compile(r"–|[,;:](?=\s)")
CLEANUP = [
    (re.compile(pattern), new)
    for pattern, new in (
        (r"[()\[\]]", ", "),
        (r"(?<![^\W\d_])’|’(?![^\W\d_])", ""),  # an apostrophe inside a word stays
        (r"[„”“\"«»‚]", ""),
        (r"\s+", " "),
        (r" ([,.!?…;:])", r"\1"),
        (r",(?:\s*,)+", ","),
        (r",\s*([.!?…])", r"\1"),
    )
]


def _sentences(line: str) -> Iterator[str]:
    start = 0
    for match in SENTENCE_END.finditer(line):
        if match[1] == ".":
            before = line[: match.start()]
            word = "" if before[-1:].isspace() else (before.split() or [""])[-1].lstrip(OPENERS)
            initial = len(word) == 1 and word.isupper()
            following = line[match.end() :].lstrip(OPENERS + " \t\u00a0")
            if initial or word.lower() in ABBREVIATIONS or following[:1].islower():
                continue
        yield line[start : match.end()]
        start = match.end()
    yield line[start:]


def _cut(text: str, limit: int) -> Iterator[str]:
    """Cuts an overlong sentence at punctuation, then at a space, and only then inside a word."""
    while len(text) > limit:
        marks = list(CUT.finditer(text, 1, limit + 1))
        space = text.rfind(" ", 1, limit + 1)
        end = marks[-1].end() if marks else space if space > 0 else limit
        yield text[:end].removesuffix("–").rstrip()  # the dash goes away, other marks stay
        text = text[end:].lstrip()
    yield text


def _pack(line: str, limit: int) -> list[str]:
    packed: list[str] = []
    for sentence in _sentences(line):
        for pattern, new in CLEANUP:
            sentence = pattern.sub(new, sentence)
        for piece in _cut(sentence.lstrip(" ,;:").rstrip(), limit):
            if not any(map(str.isalnum, piece)):
                continue
            if packed and len(packed[-1]) + 1 + len(piece) <= limit:
                packed[-1] += " " + piece
            else:
                packed.append(piece)
    return packed


def chunks(
    text: str, max_chars: int = MAX_CHARS, min_chars: int = MIN_CHARS
) -> list[tuple[str, float]]:
    """Return pieces of text, each with the pause in seconds after it."""
    limit = max_chars - 1  # room for the mark added at the end of a piece
    result = []
    for stanza in re.split(r"\n\s*\n", "\n".join(text.splitlines())):
        lines: list[list[str]] = []
        for line in filter(None, (_pack(line, limit) for line in stanza.split("\n"))):
            if lines:  # a short line continues with the next one
                tail = lines[-1][-1]
                joined = tail + (" " if tail[-1] in PUNCTUATION else ", ") + line[0]
                if len(tail) < min_chars and len(joined) <= limit:
                    lines[-1][-1] = joined
                    lines[-1] += line[1:]
                    continue
            lines.append(line)
        for line in lines:
            if line[-1][-1] not in PUNCTUATION:
                line[-1] += ","
            result += [(piece, SENTENCE_PAUSE) for piece in line[:-1]]
            result.append((line[-1], STANZA_PAUSE if line is lines[-1] else LINE_PAUSE))
    if result:
        last = result[-1][0]
        result[-1] = (last if last[-1] in END else last.rstrip(",;:–") + ".", 0)
    return result
