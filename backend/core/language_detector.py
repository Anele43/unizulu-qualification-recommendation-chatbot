"""
language_detector.py
====================
Identifies which of the six supported South African languages a
learner's message is written in.

WHY A CUSTOM DETECTOR?
----------------------
Off-the-shelf detectors (langdetect, langid, fastText) are trained mainly
on long European-language documents. On short chat messages they routinely
confuse isiZulu, isiXhosa and siSwati with one another, because the three
are closely related Nguni languages sharing most of their vocabulary.

We therefore score three kinds of evidence ourselves:

    1. LEXICAL MARKERS  - words common in one language
    2. MORPHOLOGICAL RULES - prefixes unique to a language's grammar
       (isiZulu "ngi-" vs isiXhosa "ndi-" for "I")
    3. ORTHOGRAPHIC CUES - spelling patterns only one language uses
       (siSwati "tifundvo" vs isiZulu "izifundo")

NOTE FOR THE GROUP
------------------
The word lists below are a starting skeleton. They must be reviewed and
expanded by first-language speakers before submission. Record who
verified each language in the documentation.
"""

import re
import unicodedata
from dataclasses import dataclass

from config import (
    DEFAULT_LANGUAGE,
    LANGUAGE_CONFIDENCE_THRESHOLD,
    SUPPORTED_LANGUAGES,
)


# ===========================================================================
# PART 1: Text preparation
# ===========================================================================

def normalise(text: str) -> str:
    """Reduce a raw message to lowercase, accent-free, punctuation-free text.

    Example:
        "Ngicela ukwazi... AMAMAKI?"  ->  "ngicela ukwazi amamaki"
    """
    # Split accented characters into base letter + accent, then drop accents.
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))

    text = text.lower()

    # Keep letters, digits, spaces and apostrophes. The apostrophe stays
    # on purpose - Afrikaans "'n" is one of our strongest language clues.
    text = re.sub(r"[^a-z0-9'\s]", " ", text)

    # Collapse any run of spaces into a single space.
    text = re.sub(r"\s+", " ", text).strip()

    return text


def tokenise(normalised_text: str) -> list[str]:
    """Split normalised text into individual words."""
    return normalised_text.split()


# ===========================================================================
# PART 2: Language profiles
# ===========================================================================
# Weighting convention:
#   3.0  unique to this language, strong evidence
#   2.0  strongly associated with this language
#   1.0  common here but shared with related languages
#   0.5  weak - short words that collide across languages

LANGUAGE_PROFILES = {

    "en": {
        "markers": {
            "hello": 1.5, "hi": 1.0, "what": 1.2, "which": 1.2, "how": 1.2,
            "want": 1.2, "study": 1.5, "studies": 1.5, "course": 1.5,
            "courses": 1.5, "subject": 1.5, "subjects": 1.5, "marks": 1.2,
            "grades": 1.2, "points": 1.2, "requirements": 2.0,
            "admission": 2.0, "apply": 1.5, "degree": 1.5, "diploma": 1.5,
            "faculty": 1.5, "university": 1.2, "help": 1.0, "please": 1.0,
            "need": 1.0, "can": 0.8, "the": 0.5, "and": 0.4, "with": 0.5,
            "about": 0.8, "my": 0.6, "for": 0.4, "is": 0.4, "you": 0.6,
        },
        "prefixes": {},
        "substrings": {"ing": 0.3, "tion": 0.5},
    },

    "zu": {
        "markers": {
            "sawubona": 1.5, "sanibonani": 2.0, "unjani": 1.0,
            "ngiyabonga": 2.0, "yebo": 1.0, "cha": 0.8, "ngicela": 2.5,
            "ngifuna": 2.5, "ngingakwazi": 3.0, "ngingafunda": 3.0,
            "ngingenza": 2.5, "angazi": 2.0, "ngisize": 2.5,
            "izifundo": 1.5, "ukufunda": 1.2, "isikole": 1.5,
            "amamaki": 2.0, "amaphuzu": 2.0, "imfundo": 1.2,
            "izidingo": 2.0, "imikhakha": 2.0, "iziqu": 2.0, "yini": 2.0,
            "kanjani": 2.5, "ngabe": 2.0, "ukuthi": 2.5, "kodwa": 1.5,
            "futhi": 1.5, "ngoba": 1.5, "noma": 1.0, "mina": 1.0,
            "wena": 0.8, "lapha": 1.0, "khona": 1.0, "usizo": 1.5,
            # Added with the draft isiZulu section of intents.json corpus - unverified, like it.
            "kahle": 1.5, "sobonana": 2.5, "sizobonana": 2.5,
            "siyabonga": 2.0, "kakhulu": 1.0,
            "ifakhalthi": 2.0, "umnyango": 2.0, "iminyaka": 1.0,
            "isikhathi": 1.5,
        },
        "prefixes": {"ngi": 1.2, "uku": 0.6, "izi": 0.6, "ama": 0.6},
        "substrings": {"ukuth": 2.0, "ngiy": 1.5, "hl": 0.4},
    },

    "xh": {
        "markers": {
            "molo": 2.5, "molweni": 3.0, "unjani": 1.0, "enkosi": 2.5,
            "ewe": 1.5, "hayi": 1.0, "ndicela": 3.0, "ndifuna": 3.0,
            "ndingakwazi": 3.0, "ndingafunda": 3.0, "ndingenza": 3.0,
            "andazi": 2.5, "ndincede": 3.0, "nceda": 2.0,
            "izifundo": 1.0, "ukufunda": 1.0, "isikolo": 1.2,
            "amanqaku": 2.5, "amabakala": 2.0, "imfundo": 1.0,
            "iimfuno": 2.5, "izidanga": 2.0, "yintoni": 3.0,
            "njani": 1.2, "kwaye": 2.5, "kodwa": 1.0, "mna": 2.0,
            "wena": 0.8, "apha": 1.5, "uncedo": 2.0, "ngoku": 1.2,
        },
        "prefixes": {"ndi": 2.5, "iin": 1.5, "iim": 1.5, "yint": 2.0},
        "substrings": {"ndi": 1.5, "ngc": 1.2, "nq": 1.0},
    },

    "ss": {
        "markers": {
            "sawubona": 1.5, "unjani": 1.0, "ngiyabonga": 1.2, "yebo": 1.0,
            "cha": 0.8, "ngicela": 1.0, "ngifuna": 1.0, "angati": 2.5,
            "tifundvo": 3.0, "sifundvo": 3.0, "kufundza": 3.0,
            "lokufundza": 3.0, "ngingafundza": 3.0, "imfundvo": 3.0,
            "sikolo": 1.5, "emamaki": 2.5, "emaphuzu": 2.5,
            "tidzinga": 3.0, "tinhlelo": 2.5, "ngingenta": 2.5,
            "kutsi": 3.0, "kodvwa": 3.0, "futsi": 3.0, "nome": 1.5,
            "mine": 1.5, "wena": 0.8, "lapha": 1.0, "letfu": 2.5,
            "lusito": 2.0, "ngisite": 2.0, "tonkhe": 2.5,
        },
        "prefixes": {"tif": 2.0, "tid": 2.0, "ting": 1.5, "ema": 1.2},
        "substrings": {"dv": 3.0, "dz": 2.5, "kutsi": 3.0, "tf": 1.5},
    },

    "st": {
        "markers": {
            "dumela": 3.0, "dumelang": 3.0, "leboha": 2.5, "tjhe": 2.5,
            "ee": 0.8, "kopa": 2.0, "batla": 2.5, "nka": 1.5,
            "dithuto": 3.0, "thuto": 2.5, "ithuta": 2.5, "sekolo": 2.0,
            "dimaraka": 2.5, "dintlha": 2.0, "ditlhoko": 2.5,
            "mangolo": 1.5, "lengolo": 1.5, "kgona": 2.0, "jwang": 3.0,
            "hobane": 3.0, "hore": 2.5, "empa": 2.0, "eng": 1.2,
            "mang": 1.5, "neng": 1.5, "hape": 1.5, "nna": 2.0,
            "wena": 0.8, "mona": 1.0, "thuso": 2.0, "nthuse": 2.5,
            "ho": 1.0, "ke": 0.8, "tsa": 1.2, "ka": 0.5, "le": 0.4,
        },
        "prefixes": {"dit": 1.2, "seko": 1.5},
        "substrings": {"jw": 2.0, "tjh": 2.5, "tlh": 2.0, "kg": 1.5},
    },

    "af": {
        "markers": {
            "hallo": 2.5, "goeiedag": 3.0, "dankie": 2.5,
            "asseblief": 3.0, "ja": 1.0, "nee": 1.5, "ek": 2.5,
            "jy": 2.0, "hulle": 2.0, "ons": 1.5, "wil": 2.0,
            "soek": 2.0, "moet": 2.0, "kan": 0.8, "studeer": 3.0,
            "studies": 1.2, "skool": 2.0, "vakke": 3.0, "punte": 2.0,
            "onderwys": 2.5, "toelating": 3.0, "kwalifikasie": 2.5,
            "graad": 1.5, "universiteit": 2.0, "hulp": 1.5, "help": 0.8,
            "wat": 1.5, "hoe": 1.5, "watter": 2.5, "omdat": 2.0,
            "maar": 1.5, "die": 2.0, "nie": 2.5, "dit": 1.5,
            "van": 1.0, "met": 1.0, "vir": 2.0, "is": 0.4, "en": 0.4,
        },
        "prefixes": {},
        "substrings": {"'n": 2.5, "aa": 0.8, "ui": 1.0, "oe": 0.6},
    },
}


# ===========================================================================
# PART 3: Scoring and detection
# ===========================================================================

@dataclass
class DetectionResult:
    """What the detector hands back to the rest of the system."""

    language: str                  # e.g. "zu"
    name: str                      # e.g. "isiZulu"
    confidence: float              # 0.0 - 1.0
    scores: dict                   # every language's normalised score
    is_confident: bool             # False -> ask the learner to choose


def score_language(tokens: list[str], normalised_text: str, profile: dict) -> float:
    """Add up all evidence that a message is in one particular language.

    Evidence comes in two kinds and they are NOT treated equally:

        LEXICAL evidence (marker words and grammatical prefixes) is about
        whole words, so it is strong. A message containing "ngicela" is
        good evidence of isiZulu.

        ORTHOGRAPHIC evidence (spelling cues) is about letter patterns, so
        it is weak - letter pairs cross language boundaries easily.

    Spelling cues therefore CORROBORATE lexical evidence, they never stand
    alone: a language's orthographic score is capped at its lexical score,
    which means a language that matched no words and no prefixes scores
    zero no matter how many of its spelling patterns appear.

    WHY THE CAP EXISTS (a bug this prevents): the English question "What
    does nursing require?" was being detected as Afrikaans. "does"
    contains the Afrikaans cue "oe" and "require" contains "ui", together
    worth 1.6, which beat English's single marker word "what" at 1.2 - so
    the chatbot answered an English question in the wrong language, on the
    strength of two letter pairs and not one Afrikaans word. With the cap,
    Afrikaans matched no Afrikaans word, so it scores zero.
    """
    lexical = 0.0
    orthographic = 0.0

    for token in tokens:
        # 1. Exact marker word - strongest and cheapest evidence.
        if token in profile["markers"]:
            lexical += profile["markers"][token]
            continue

        # 2. No exact match, so try a grammatical prefix rule.
        #    The length check stops "ngi" matching the bare word "ngi";
        #    we want real words like "ngifuna".
        for prefix, weight in profile["prefixes"].items():
            if token.startswith(prefix) and len(token) > len(prefix) + 1:
                lexical += weight
                break  # one prefix rule per word, no double counting

    # 3. Spelling cues are checked once across the whole message, because
    #    a single "dv" anywhere is already telling.
    for cue, weight in profile["substrings"].items():
        if cue in normalised_text:
            orthographic += weight

    # Corroboration only - see the docstring above.
    return lexical + min(orthographic, lexical)


def detect(text: str) -> DetectionResult:
    """Decide which supported language `text` is written in.

    Always check `is_confident` before trusting `language` - a low
    confidence guess should make the chatbot ask the learner to pick a
    language rather than reply in the wrong one.
    """
    normalised = normalise(text)
    tokens = tokenise(normalised)

    empty_scores = {code: 0.0 for code in SUPPORTED_LANGUAGES}

    # Empty or punctuation-only input: nothing to go on.
    if not tokens:
        return DetectionResult(
            language=DEFAULT_LANGUAGE,
            name=SUPPORTED_LANGUAGES[DEFAULT_LANGUAGE],
            confidence=0.0,
            scores=empty_scores,
            is_confident=False,
        )

    raw_scores = {
        code: score_language(tokens, normalised, profile)
        for code, profile in LANGUAGE_PROFILES.items()
    }

    total = sum(raw_scores.values())

    # No rule fired at all - e.g. a single unknown word.
    if total == 0:
        return DetectionResult(
            language=DEFAULT_LANGUAGE,
            name=SUPPORTED_LANGUAGES[DEFAULT_LANGUAGE],
            confidence=0.0,
            scores=empty_scores,
            is_confident=False,
        )

    # Turn raw scores into shares that add up to 1.0, so confidence means
    # the same thing for a three-word message and a thirty-word one.
    scores = {code: value / total for code, value in raw_scores.items()}

    best_code = max(scores, key=scores.get)
    confidence = scores[best_code]

    return DetectionResult(
        language=best_code,
        name=SUPPORTED_LANGUAGES[best_code],
        confidence=round(confidence, 3),
        scores={code: round(value, 3) for code, value in scores.items()},
        is_confident=confidence >= LANGUAGE_CONFIDENCE_THRESHOLD,
    )


# ===========================================================================
# Quick check - runs only when this file is run directly
# ===========================================================================

if __name__ == "__main__":
    samples = [
        "Hello, what are the entry requirements for nursing?",
        "Ngicela ukwazi ukuthi ngingafunda yini ubunesi",
        "Ndicela ukwazi ngeemfuno zokufunda ubunesi",
        "Ngicela kwati kutsi ngingafundza yini tifundvo tebunesi",
        "Ke batla ho tseba hore na nka ithuta thuto ya booki",
        "Ek wil graag weet wat die toelatingsvereistes vir verpleging is",
    ]

    for sample in samples:
        result = detect(sample)
        flag = "" if result.is_confident else "   <-- LOW CONFIDENCE"
        print(f"{result.language}  {result.name:<10} {result.confidence}{flag}")
        print(f"   {sample}")
        print()