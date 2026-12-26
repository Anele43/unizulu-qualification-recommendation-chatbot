"""
entity_extractor.py
===================
Pulls structured facts out of a free-text message.

A learner types:
    "I got 72 for maths, 65 for physics and 80 for English"

The recommender needs:
    {"mathematics": 72, "physical sciences": 65, "english": 80}

This module does that translation. It handles the messy reality of how
learners actually write: abbreviations ("maths", "phys"), informal names
("bio"), typos, and marks written in several different ways.

The subject alias table is deliberately generous. Every alias your group
adds here is one more phrasing the chatbot understands.
"""

import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from config import FUZZY_MATCH_THRESHOLD
from core.language_detector import normalise

# Canonical subject name -> all the ways learners write it.
# Extend this as your group tests with real learners.
SUBJECT_ALIASES = {
    "mathematics": [
        "mathematics", "maths", "math", "pure maths", "izibalo",
        "wiskunde", "mathematics core",
    ],
    "mathematical literacy": [
        "mathematical literacy", "maths lit", "math lit", "maths literacy",
        "wiskundige geletterdheid",
    ],
    "physical sciences": [
        "physical sciences", "physical science", "physics", "phys sci",
        "physci", "science", "fisiese wetenskappe",
    ],
    "life sciences": [
        "life sciences", "life science", "biology", "bio", "lewenswetenskappe",
    ],
    "english": [
        "english", "english home language", "english fal", "isingisi",
        "engels",
    ],
    "isizulu": [
        "isizulu", "zulu", "isizulu home language",
    ],
    "accounting": [
        "accounting", "accounts", "rekeningkunde",
    ],
    "business studies": [
        "business studies", "business", "besigheidstudies",
    ],
    "economics": [
        "economics", "econ", "ekonomie",
    ],
    "geography": [
        "geography", "geo", "aardrykskunde",
    ],
    "history": [
        "history", "geskiedenis",
    ],
    "life orientation": [
        "life orientation", "lo", "lewensorientering",
    ],
    "information technology": [
        "information technology", "it", "computer studies",
    ],
    "agricultural sciences": [
        "agricultural sciences", "agriculture", "agric",
    ],
}


@dataclass
class ExtractionResult:
    """Everything the extractor found in a message."""

    subjects: dict = field(default_factory=dict)   # canonical name -> mark
    mentioned: list = field(default_factory=list)  # subjects with no mark
    unmatched_marks: list = field(default_factory=list)  # marks with no subject


def find_subject(phrase: str) -> str | None:
    """Match a phrase to a canonical subject name, or None.

    Tries exact alias match first, then falls back to fuzzy matching so
    "mathamatics" still resolves to "mathematics".
    """
    phrase = phrase.strip().lower()

    if not phrase:
        return None

    # Exact alias match.
    for canonical, aliases in SUBJECT_ALIASES.items():
        if phrase in aliases:
            return canonical

    # Fuzzy fallback for typos.
    best_match = None
    best_score = 0

    for canonical, aliases in SUBJECT_ALIASES.items():
        for alias in aliases:
            score = fuzz.ratio(phrase, alias)
            if score > best_score:
                best_score = score
                best_match = canonical

    return best_match if best_score >= FUZZY_MATCH_THRESHOLD else None


def _try_phrases(phrase: str) -> str | None:
    """Try matching a phrase, then progressively shorter tails of it.

    Regex capture tends to grab extra leading words: "my marks are maths"
    when we only want "maths". So we test the full phrase first, then the
    last two words, then the last word, and take the first that matches.
    """
    words = phrase.split()

    for size in (len(words), 2, 1):
        if size < 1 or size > len(words):
            continue
        candidate = " ".join(words[-size:])
        subject = find_subject(candidate)
        if subject:
            return subject

    return None


def extract(text: str) -> ExtractionResult:
    """Pull subjects and marks out of a learner's message.

    `unmatched_marks` collects any mark whose subject we could not resolve.
    It matters most for the languages we have few aliases for: an isiZulu
    learner listing six subjects might have only two recognised, and
    silently calculating an APS from two subjects would produce a
    confidently WRONG answer. Reporting the marks we could not place lets
    the chatbot ask instead of guessing.
    """
    cleaned = normalise(text)

    subjects = {}
    mentioned = []
    unmatched_marks = []

    def note_unmatched(mark: str) -> None:
        """Record a mark we found but could not attach to a subject."""
        value = int(mark)
        if value not in unmatched_marks:
            unmatched_marks.append(value)

    # Pattern B runs FIRST: "72 for maths", "72 in maths".
    # It is the more specific pattern, so its results are trusted and
    # the text it consumed is removed before the looser Pattern A runs.
    pattern_b = re.findall(
        r"(\d{1,3})\s*(?:for|in)\s+([a-z][a-z ]{1,30}?)(?=\s+and\b|\s*$|\s*,|\s+\d)",
        cleaned,
    )

    for mark, phrase in pattern_b:
        subject = _try_phrases(phrase)
        if subject:
            subjects[subject] = int(mark)
        else:
            note_unmatched(mark)

    # Strip out everything Pattern B already handled, so Pattern A
    # cannot re-match the same numbers against the wrong subjects.
    remaining = re.sub(
             r"\d{1,3}\s*(?:for|in)\s+[a-z][a-z ]{1,30}?(?=\s+and\b|\s*$|\s*,|\s+\d)",
        " ",
        cleaned,
    )

    # Pattern A: "maths 72", "maths - 72", "maths: 72"
    pattern_a = re.findall(r"([a-z][a-z ]{1,30}?)\s*[:\-]?\s*(\d{1,3})\b", remaining)

    for phrase, mark in pattern_a:
        subject = _try_phrases(phrase)
        if subject and subject not in subjects:
            subjects[subject] = int(mark)
        elif not subject:
            note_unmatched(mark)

    # Pattern C: subject and mark separated by filler words.
    #   "I did mathematics and got 68"
    #   "mathematics, I scored 68"
    #   "actually maths was 71"        <- a correction, which learners type often
    #
    # "was" and "is" were added after testing: "actually maths was 80" is how
    # somebody corrects a mark they mistyped, and without them the correction
    # was silently ignored while the chatbot carried on using the old value.
    pattern_c = re.findall(
        r"([a-z][a-z ]{1,30}?)\s+(?:and\s+)?"
        r"(?:got|scored|i got|achieved|was|is)\s+(\d{1,3})\b",
        remaining,
    )

    for phrase, mark in pattern_c:
        subject = _try_phrases(phrase)
        if subject and subject not in subjects:
            subjects[subject] = int(mark)
        elif not subject:
            note_unmatched(mark)

    # Subjects named without any mark attached.
    #
    # Aliases shorter than three letters are skipped HERE only. "lo" and
    # "it" are real abbreviations, so find_subject() still resolves them
    # when a mark is attached, but scanning a whole message for them
    # produces nonsense: "it" appears in ordinary English sentences and
    # "lo" is a common isiZulu word, so both reported a school subject in
    # messages that named none.
    for canonical, aliases in SUBJECT_ALIASES.items():
        if canonical in subjects:
            continue
        for alias in aliases:
            if len(alias) < 3:
                continue
            if re.search(rf"\b{re.escape(alias)}\b", cleaned):
                mentioned.append(canonical)
                break

    # A mark we managed to place is not unmatched, even if another pattern
    # saw the same number first.
    placed = set(subjects.values())
    unmatched_marks = [mark for mark in unmatched_marks if mark not in placed]

    return ExtractionResult(
        subjects=subjects,
        mentioned=mentioned,
        unmatched_marks=unmatched_marks,
    )
# ===========================================================================
# Quick check
# ===========================================================================

if __name__ == "__main__":
    messages = [
        "I got 72 for maths, 65 for physics and 80 for english",
        "maths 72 physical sciences 65 english 80 life orientation 75",
        "my marks are maths: 45, bio: 60, english: 55",
        "what can I study with maths and life sciences",
        "I did mathamatics and got 68",
    ]

    for message in messages:
        result = extract(message)
        print(f"message:   {message}")
        print(f"subjects:  {result.subjects}")
        print(f"mentioned: {result.mentioned}")
        print()