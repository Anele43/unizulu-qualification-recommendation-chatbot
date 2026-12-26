"""
corpus_loader.py
================
Loads the intent corpus from data/intents.json into memory.

ONE FILE, ONE SECTION PER LANGUAGE
----------------------------------
Every language's intents live in the same file, under its language code:

    {
      "en": {"intents": [{"name": "greeting", "patterns": ["hello", ...]}]},
      "zu": {"note": "DRAFT ...", "intents": [...]}
    }

One file means one place to look when adding an intent: the English and
isiZulu patterns for "greeting" sit a scroll apart, so it is hard to add an
intent to one language and forget the other.

The file is read once and cached, so a busy chatbot is not re-reading the
disk on every single message.

Keeping the corpus as data rather than code means group members and
first-language verifiers can extend it without touching Python.
"""

import json

from config import INTENTS_FILE, SUPPORTED_LANGUAGES

# Cache of the whole file, read once.
_file_cache: dict | None = None

# Cache: language code -> {intent name: [patterns]}
_corpus_cache: dict[str, dict[str, list[str]]] = {}


def _load_file() -> dict:
    """Read data/intents.json once. A missing file gives an empty corpus,
    so the chatbot still starts - it just cannot classify questions."""
    global _file_cache

    if _file_cache is None:
        if not INTENTS_FILE.exists():
            print(f"[corpus_loader] WARNING: no intents file at {INTENTS_FILE}")
            _file_cache = {}
        else:
            # encoding="utf-8" is essential - without it Windows mangles any
            # non-English characters in the corpus.
            with open(INTENTS_FILE, encoding="utf-8") as f:
                _file_cache = json.load(f)

    return _file_cache


def load_language(code: str) -> dict[str, list[str]]:
    """Load one language's intents, e.g. load_language("zu").

    Returns a dictionary shaped like:
        {"greeting": ["hello", "hi"], "thanks": ["thank you"]}

    Returns an empty dictionary if that language has no section in the
    file yet, so a missing language slows the chatbot down rather than
    crashing it.
    """
    # Already loaded? Hand back the cached copy.
    if code in _corpus_cache:
        return _corpus_cache[code]

    section = _load_file().get(code)

    if not section:
        print(f"[corpus_loader] WARNING: no '{code}' section in {INTENTS_FILE.name}")
        _corpus_cache[code] = {}
        return {}

    intents = {
        intent["name"]: intent["patterns"]
        for intent in section.get("intents", [])
    }

    _corpus_cache[code] = intents
    return intents


def load_all() -> dict[str, dict[str, list[str]]]:
    """Load every supported language at once. Called at start-up."""
    return {code: load_language(code) for code in SUPPORTED_LANGUAGES}


def get_intent_names(code: str) -> list[str]:
    """List the intent names available for one language."""
    return list(load_language(code).keys())


# ===========================================================================
# Quick check
# ===========================================================================

if __name__ == "__main__":
    everything = load_all()

    for code, intents in everything.items():
        name = SUPPORTED_LANGUAGES[code]
        pattern_count = sum(len(p) for p in intents.values())
        print(f"{code}  {name:<10} {len(intents)} intents, {pattern_count} patterns")
