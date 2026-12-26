"""
intent_classifier.py
====================
Works out WHAT a learner is asking, once the language is known.

"What do I need for nursing?" and "Tell me the requirements for BSc
Nursing" are worded differently but are the same request. Both should
map to the intent "ask_entry_requirements".

HOW IT WORKS
------------
The learner's message is compared against every pattern in that
language's corpus using fuzzy string similarity (rapidfuzz). Fuzzy
matching is used rather than exact matching because learners type on
phones: typos, missing words and odd spacing are the norm, not the
exception.

The best-scoring pattern wins, provided it clears the confidence
threshold in config.py. Below that we return "fallback" rather than
acting on a bad guess.

WHY TIES ARE BROKEN BY PATTERN LENGTH
-------------------------------------
token_set_ratio scores 100 whenever a pattern's words are all present in
the message, however long the message is. That means a one-word pattern
matches a long sentence perfectly, and short patterns were hijacking
whole messages:

    "Hello, what are the entry requirements for nursing?"

scored 100 against the greeting pattern "hello" AND 100 against
"what are the entry requirements" - and greeting happened to be checked
first, so the chatbot said hello and ignored the question. Since a
learner opening with a greeting is completely normal, this would have
broken a large share of real messages.

So when two patterns score the same, the LONGER pattern wins. A longer
pattern is the more specific one, and the more specific match is the
better description of what was asked. Length is only ever a tie-break -
it never overrides a genuinely higher similarity score.
"""

from dataclasses import dataclass

from rapidfuzz import fuzz, process

from config import FUZZY_MATCH_THRESHOLD
from core.corpus_loader import load_language
from core.language_detector import normalise

# A word is only corrected when it is at least this long and this similar
# (0-100) to a corpus word. Short words and loose matches are left alone:
# "requrements" -> "requirements" is safe, "maths" -> "marks" is not.
TYPO_MIN_LENGTH = 5
TYPO_THRESHOLD = 85


@dataclass
class IntentResult:
    """What the classifier hands back."""

    intent: str            # e.g. "ask_entry_requirements"
    confidence: float      # 0.0 - 1.0
    matched_pattern: str   # which corpus pattern matched, for debugging


def correct_typos(cleaned: str, vocabulary: set[str]) -> str:
    """Replace misspelt words with the corpus word they were meant to be.

    Fuzzy matching already forgives small slips across a whole sentence, but
    one badly misspelt key word - "requrements", "admision" - costs enough
    similarity to drop a clear question below the threshold. Fixing the word
    first means the question is judged on what the learner meant.
    """
    words = []

    for word in cleaned.split():
        if len(word) >= TYPO_MIN_LENGTH and word not in vocabulary:
            match = process.extractOne(
                word, vocabulary, scorer=fuzz.ratio, score_cutoff=TYPO_THRESHOLD
            )
            if match:
                word = match[0]

        words.append(word)

    return " ".join(words)


def classify(text: str, language: str) -> IntentResult:
    """Decide which intent `text` expresses, in the given language.

    The `matched_pattern` field exists for testing and for the project
    documentation - being able to show WHY the chatbot chose an intent
    is worth more than the choice itself.
    """
    intents = load_language(language)
    vocabulary = {
        word
        for patterns in intents.values()
        for pattern in patterns
        for word in normalise(pattern).split()
    }
    cleaned = correct_typos(normalise(text), vocabulary)

    best_intent = "fallback"
    best_score = 0.0
    best_specificity = 0
    best_pattern = ""

    for intent_name, patterns in intents.items():
        for pattern in patterns:
            normalised_pattern = normalise(pattern)

            # token_set_ratio ignores word order and repeated words, so
            # "requirements nursing what" still matches
            # "what are the entry requirements".
            score = fuzz.token_set_ratio(cleaned, normalised_pattern)

            # Specificity is the length of the pattern, used ONLY to break
            # ties. See the note on greeting hijacking below.
            specificity = len(normalised_pattern)

            if (score, specificity) > (best_score, best_specificity):
                best_score = score
                best_specificity = specificity
                best_intent = intent_name
                best_pattern = pattern

    # Too weak to trust - hand back fallback so the chatbot can ask the
    # learner to rephrase instead of answering the wrong question.
    if best_score < FUZZY_MATCH_THRESHOLD:
        return IntentResult(
            intent="fallback",
            confidence=round(best_score / 100, 3),
            matched_pattern="",
        )

    return IntentResult(
        intent=best_intent,
        confidence=round(best_score / 100, 3),
        matched_pattern=best_pattern,
    )


# ===========================================================================
# Quick check
# ===========================================================================

if __name__ == "__main__":
    messages = [
        "hello there",
        "what marks do I need for nursing",
        "what can I study with maths and science",
        "how do I apply",
        "what faculties does unizulu have",
        "thank you so much",
        "do you sell pizza",
    ]

    for message in messages:
        result = classify(message, "en")
        print(f"{result.intent:<28} {result.confidence}")
        print(f"   message: {message}")
        print(f"   matched: {result.matched_pattern}")
        print()