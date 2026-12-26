"""
response_generator.py
=====================
Turns the system's decisions into sentences a learner can read.

Templates live in data/responses.json, one section per language.
Keeping the wording out of the code means group members and
first-language verifiers can improve the phrasing without touching
Python, and it is what lets one code path serve six languages.

If a language has no template for an intent, the generator falls back
to English rather than returning nothing. A learner getting an English
answer is a worse experience than a perfect isiZulu one, but it is far
better than silence.
"""

import json
import random

from config import DATA_DIR, DEFAULT_LANGUAGE

_templates_cache: dict | None = None


def load_templates() -> dict:
    """Read responses.json once and keep it in memory."""
    global _templates_cache

    if _templates_cache is None:
        path = DATA_DIR / "responses.json"
        with open(path, encoding="utf-8") as f:
            _templates_cache = json.load(f)

    return _templates_cache


def get_template(key: str, language: str) -> str:
    """Pick one template for `key`, in `language`.

    Falls back to English, then to a plain apology, so this function
    never raises and never returns an empty string.
    """
    templates = load_templates()

    options = templates.get(language, {}).get(key)

    # Nothing in the requested language - fall back to English.
    if not options:
        options = templates.get(DEFAULT_LANGUAGE, {}).get(key)

    # Still nothing - the key is missing entirely.
    if not options:
        return "Sorry, I don't have a response for that yet."

    # Several phrasings exist, so vary them - a bot that repeats the
    # exact same sentence feels broken to a learner.
    return random.choice(options)


def render(key: str, language: str, **values) -> str:
    """Fetch a template and fill in its placeholders.

    Example:
        render("recommendation_intro", "en", aps=32)
        -> "Based on an APS of 32, here's what I found:"

    A missing placeholder returns the raw template rather than crashing,
    so a corpus typo degrades the message instead of the chatbot.
    """
    template = get_template(key, language)

    try:
        return template.format(**values)
    except (KeyError, IndexError):
        return template


def format_recommendations(recommendations: list, language: str) -> str:
    """Build the full recommendation message from a list of results.

    The APS is deliberately NOT a parameter. Every Recommendation already
    carries the learner's `aps_achieved`, so reading it from the results
    guarantees the intro line and the results below it can never disagree.
    While it was a parameter, a caller could pass one APS while the
    results had been scored against a different one.
    """
    if not recommendations:
        return render("recommendation_none", language)

    # Every recommendation was scored against the same learner, so they all
    # carry the same APS. The first is as good as any.
    aps = recommendations[0].aps_achieved

    parts = [render("recommendation_intro", language, aps=aps)]

    for rec in recommendations:
        if rec.eligible:
            parts.append(
                render(
                    "recommendation_eligible",
                    language,
                    name=rec.name,
                    aps_required=rec.aps_required,
                    aps_achieved=rec.aps_achieved,
                )
            )
        else:
            parts.append(
                render(
                    "recommendation_not_eligible",
                    language,
                    name=rec.name,
                    reasons="; ".join(rec.reasons),
                )
            )

    return "\n\n".join(parts)


# ===========================================================================
# Quick check
# ===========================================================================

if __name__ == "__main__":
    from core.recommender import recommend

    print(render("greeting", "en"))
    print()
    print(render("fallback", "en"))
    print()

    # isiZulu has no templates yet, so this must fall back to English.
    print("--- isiZulu request (should fall back to English) ---")
    print(render("greeting", "zu"))
    print()

    learner = {
        "mathematics": 72,
        "physical sciences": 65,
        "english": 68,
        "life orientation": 75,
    }

    results = recommend(learner, ["technology"], limit=3)
    print("--- recommendations ---")
    print(format_recommendations(results, "en"))