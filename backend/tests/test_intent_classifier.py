"""
test_intent_classifier.py
=========================
Automated tests for intent classification.

Run with:  python -m pytest -v
"""

import pytest

from core.intent_classifier import classify


# Each tuple is (expected intent, message a learner might send).
# Grow this list as your group collects real learner phrasings.

ENGLISH_CASES = [
    ("greeting", "hello there"),
    ("greeting", "good morning"),
    ("thanks", "thank you so much"),
    ("goodbye", "ok bye"),
    ("ask_entry_requirements", "what marks do I need for nursing"),
    ("ask_entry_requirements", "what are the admission requirements"),
    ("ask_recommendation", "what can I study with maths and science"),
    ("ask_recommendation", "recommend a course for me"),
    ("ask_faculties", "what faculties does unizulu have"),
    ("ask_how_to_apply", "how do I apply"),
    ("ask_how_to_apply", "when do applications open"),
]


@pytest.mark.parametrize("expected_intent, message", ENGLISH_CASES)
def test_classifies_english_correctly(expected_intent, message):
    assert classify(message, "en").intent == expected_intent


# ---------------------------------------------------------------------------
# Typo tolerance - learners type on phones
# ---------------------------------------------------------------------------

TYPO_CASES = [
    ("greeting", "helo"),
    ("ask_entry_requirements", "what marks do i ned"),
    ("ask_how_to_apply", "how do i aply"),
]


@pytest.mark.parametrize("expected_intent, message", TYPO_CASES)
def test_tolerates_typos(expected_intent, message):
    assert classify(message, "en").intent == expected_intent


# ---------------------------------------------------------------------------
# The classifier must refuse to guess
# ---------------------------------------------------------------------------

OFF_TOPIC = [
    "do you sell pizza",
    "what is the weather today",
    "who won the soccer match",
]


@pytest.mark.parametrize("message", OFF_TOPIC)
def test_off_topic_returns_fallback(message):
    assert classify(message, "en").intent == "fallback"


def test_empty_message_returns_fallback():
    assert classify("", "en").intent == "fallback"


def test_missing_language_returns_fallback():
    # No xh.json yet, so isiXhosa must fall back rather than crash.
    assert classify("molo", "xh").intent == "fallback"


def test_isizulu_greeting_is_classified():
    # The isiZulu intents are a draft awaiting first-language review.
    assert classify("sawubona", "zu").intent == "greeting"


@pytest.mark.parametrize("message", [
    "what are the requrements of computer science",
    "what are the admision requirments for nursing",
    "requirements of social work",
    "how do i get into computer science",
    "what is the minimum aps for nursing",
])
def test_requirement_questions_survive_typos_and_rewording(message):
    assert classify(message, "en").intent == "ask_entry_requirements"


def test_a_loose_match_is_not_typo_corrected():
    from core.intent_classifier import correct_typos

    assert correct_typos("maths", {"marks"}) == "maths"


def test_matched_pattern_is_reported():
    result = classify("hello there", "en")
    assert result.matched_pattern != ""

# ---------------------------------------------------------------------------
# Regression: short patterns must not hijack long messages
# ---------------------------------------------------------------------------

GREETING_PREFIXED = [
    ("ask_entry_requirements", "hello, what are the entry requirements for nursing"),
    ("ask_recommendation", "hi there, what can i study"),
    ("ask_how_to_apply", "good morning, how do i apply"),
]


@pytest.mark.parametrize("expected_intent, message", GREETING_PREFIXED)
def test_greeting_prefix_does_not_hijack_the_question(expected_intent, message):
    """Bug: token_set_ratio scores 100 whenever a pattern's words all appear
    in the message, however long the message is, so the one-word greeting
    pattern "hello" matched a whole question perfectly and won. Ties are now
    broken in favour of the LONGER, more specific pattern. Learners opening
    with a greeting is completely normal, so this affected a large share of
    real messages."""
    assert classify(message, "en").intent == expected_intent


def test_a_bare_greeting_is_still_a_greeting():
    """The tie-break must not overshoot: with no question attached, the
    greeting pattern is still the best description of the message."""
    assert classify("hello", "en").intent == "greeting"
