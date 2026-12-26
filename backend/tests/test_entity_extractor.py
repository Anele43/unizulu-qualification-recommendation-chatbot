"""
test_entity_extractor.py
========================
Automated tests for subject and mark extraction.

Several of these cases are REGRESSION TESTS - they cover bugs that were
found during development and fixed. They exist to make sure those bugs
never come back when the patterns are changed again.

Run with:  python -m pytest -v
"""

import pytest

from core.entity_extractor import extract, find_subject


# ---------------------------------------------------------------------------
# Subject name matching
# ---------------------------------------------------------------------------

ALIAS_CASES = [
    ("maths", "mathematics"),
    ("math", "mathematics"),
    ("wiskunde", "mathematics"),
    ("maths lit", "mathematical literacy"),
    ("bio", "life sciences"),
    ("biology", "life sciences"),
    ("physics", "physical sciences"),
    ("phys sci", "physical sciences"),
    ("lo", "life orientation"),
    ("engels", "english"),
]


@pytest.mark.parametrize("written, expected", ALIAS_CASES)
def test_resolves_subject_aliases(written, expected):
    assert find_subject(written) == expected


def test_resolves_typo_via_fuzzy_match():
    assert find_subject("mathamatics") == "mathematics"


def test_rejects_nonsense():
    assert find_subject("pizza") is None


# ---------------------------------------------------------------------------
# Mark extraction - the three formats learners actually use
# ---------------------------------------------------------------------------

def test_extracts_number_before_subject():
    result = extract("I got 72 for maths, 65 for physics and 80 for english")
    assert result.subjects == {
        "mathematics": 72,
        "physical sciences": 65,
        "english": 80,
    }


def test_extracts_subject_before_number():
    result = extract("maths 72 physical sciences 65 english 80")
    assert result.subjects == {
        "mathematics": 72,
        "physical sciences": 65,
        "english": 80,
    }


def test_extracts_colon_separated():
    result = extract("my marks are maths: 45, bio: 60, english: 55")
    assert result.subjects == {
        "mathematics": 45,
        "life sciences": 60,
        "english": 55,
    }


def test_extracts_with_filler_words():
    result = extract("I did mathematics and got 68")
    assert result.subjects == {"mathematics": 68}


# ---------------------------------------------------------------------------
# Regression tests - bugs found during development
# ---------------------------------------------------------------------------

def test_regression_first_mark_not_overwritten():
    """Pattern A once re-matched 'maths' against a later number,
    turning 72 into 65. Pattern B must win and its text be consumed."""
    result = extract("I got 72 for maths, 65 for physics and 80 for english")
    assert result.subjects["mathematics"] == 72


def test_regression_leading_words_trimmed():
    """'my marks are maths' once failed to match because the whole
    phrase was tested instead of its tail."""
    result = extract("my marks are maths: 45")
    assert result.subjects == {"mathematics": 45}


def test_regression_typo_with_filler():
    """'mathamatics and got 68' needed both Pattern C and fuzzy matching."""
    result = extract("I did mathamatics and got 68")
    assert result.subjects == {"mathematics": 68}


# ---------------------------------------------------------------------------
# Subjects named without marks
# ---------------------------------------------------------------------------

def test_reports_subjects_without_marks():
    result = extract("what can I study with maths and life sciences")
    assert result.subjects == {}
    assert set(result.mentioned) == {"mathematics", "life sciences"}


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

def test_empty_message_returns_nothing():
    result = extract("")
    assert result.subjects == {}
    assert result.mentioned == []


def test_message_with_no_subjects():
    result = extract("hello how are you")
    assert result.subjects == {}

# ---------------------------------------------------------------------------
# Regression: marks we cannot place must be reported, not dropped
# ---------------------------------------------------------------------------

def test_unrecognised_subject_marks_are_reported():
    """Bug: ExtractionResult.unmatched_marks was declared but never
    populated, so a mark whose subject had no alias vanished in silence. An
    APS was then calculated from an incomplete set of subjects and presented
    as though it were complete. This matters most for isiZulu, isiXhosa,
    siSwati and Sesotho, where most subjects still have no alias."""
    result = extract("izibalo 72 isingisi 65 ezemidlalo 70 umlando 61")

    assert result.subjects == {"mathematics": 72, "english": 65}
    assert set(result.unmatched_marks) == {70, 61}


def test_marks_that_were_placed_are_not_also_reported_as_unmatched():
    result = extract("maths 72 english 65")
    assert result.unmatched_marks == []


def test_two_letter_aliases_do_not_invent_mentioned_subjects():
    """Bug: the "mentioned" scan matched the two-letter aliases "lo" and
    "it" as whole words, so ordinary sentences reported a school subject
    that was never named. "lo" is also a common isiZulu word, so this fired
    on isiZulu messages constantly."""
    assert extract("is it worth it").mentioned == []
    assert extract("lo mfundi").mentioned == []


def test_two_letter_aliases_still_resolve_when_a_mark_is_attached():
    """The guard applies only to scanning a whole message. "lo" is a real
    abbreviation, so it must still resolve where a learner clearly used it
    as a subject."""
    assert find_subject("lo") == "life orientation"
    assert extract("lo 75").subjects == {"life orientation": 75}


# ---------------------------------------------------------------------------
# Regression: a learner correcting a mark must be heard
# ---------------------------------------------------------------------------

def test_corrections_phrased_with_was_are_understood():
    """Bug: "actually maths was 80" extracted nothing, because pattern C only
    accepted "got", "scored" and "achieved" as the filler between a subject and
    its mark. The correction was silently ignored and the chatbot carried on
    using the old value - the worst kind of failure, because the learner has no
    way to tell it did not land."""
    assert extract("actually maths was 80").subjects == {"mathematics": 80}
    assert extract("my english is 74").subjects == {"english": 74}
