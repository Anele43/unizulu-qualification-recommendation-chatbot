"""
test_language_detector.py
=========================
Automated tests for the language detection module.

Run with:  python -m pytest -v
"""

import pytest

from core.language_detector import detect, normalise, tokenise


# ---------------------------------------------------------------------------
# Text preparation
# ---------------------------------------------------------------------------

def test_normalise_strips_punctuation_and_case():
    assert normalise("Ngicela ukwazi... AMAMAKI?") == "ngicela ukwazi amamaki"


def test_normalise_keeps_afrikaans_apostrophe():
    assert "'n" in normalise("Ek is 'n student")


def test_tokenise_splits_into_words():
    assert tokenise("ngicela ukwazi amamaki") == ["ngicela", "ukwazi", "amamaki"]


# ---------------------------------------------------------------------------
# Detection accuracy
# ---------------------------------------------------------------------------
# Each tuple is (expected language code, sample message).
# Add a new line here every time your group collects a real test sentence.

SAMPLES = [
    ("en", "Hello, what are the entry requirements for nursing?"),
    ("zu", "Ngicela ukwazi ukuthi ngingafunda yini ubunesi"),
    ("xh", "Ndicela ukwazi ngeemfuno zokufunda ubunesi"),
    ("ss", "Ngicela kwati kutsi ngingafundza yini tifundvo tebunesi"),
    ("st", "Ke batla ho tseba hore na nka ithuta thuto ya booki"),
    ("af", "Ek wil graag weet wat die toelatingsvereistes vir verpleging is"),
]


@pytest.mark.parametrize("expected_code, message", SAMPLES)
def test_detects_correct_language(expected_code, message):
    result = detect(message)
    assert result.language == expected_code


@pytest.mark.parametrize("expected_code, message", SAMPLES)
def test_detection_is_confident(expected_code, message):
    result = detect(message)
    assert result.is_confident is True


# ---------------------------------------------------------------------------
# Edge cases - the chatbot must not crash or guess wildly
# ---------------------------------------------------------------------------

def test_empty_message_is_not_confident():
    assert detect("").is_confident is False


def test_punctuation_only_is_not_confident():
    assert detect("???!!!").is_confident is False


def test_scores_always_cover_all_six_languages():
    result = detect("Sawubona")
    assert len(result.scores) == 6

# ---------------------------------------------------------------------------
# Regression: spelling cues must not outvote whole words
# ---------------------------------------------------------------------------

def test_english_question_is_not_read_as_afrikaans():
    """Bug: "What does nursing require?" was detected as Afrikaans. "does"
    contains the Afrikaans orthographic cue "oe" and "require" contains
    "ui", together worth 1.6, which beat the single English marker word
    "what" at 1.2. Orthographic cues are now capped at a language's lexical
    score, so a language that matched no words scores zero."""
    assert detect("What does nursing require?").language == "en"


def test_spelling_cues_alone_cannot_win_a_language():
    """A message containing an Afrikaans letter pair but no Afrikaans word
    must not be called Afrikaans."""
    result = detect("book requires")
    assert result.language != "af"


def test_orthography_still_separates_siswati_from_isizulu():
    """The cap must not destroy what the cues are for: siSwati's "dv" and
    "dz" spellings remain the evidence that separates it from isiZulu, as
    long as at least one siSwati word matched too."""
    result = detect("Ngicela kwati kutsi ngingafundza yini tifundvo")
    assert result.language == "ss"
