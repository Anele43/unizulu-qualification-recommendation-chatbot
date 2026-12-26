"""
config.py
=========
Central configuration for the UNIZULU Intelligent Qualification
Recommendation System.

Every tunable value lives here rather than being scattered through the
code, so there is one file to change and one file to cite in the
documentation.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
# config.py sits in backend/, so BASE_DIR is the backend folder and every
# other path is built from it. Nothing depends on the folder you run from.
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_DIR = BASE_DIR / "db"

# Every language's intent patterns, in ONE file keyed by language code.
INTENTS_FILE = DATA_DIR / "intents.json"
PROJECT_ROOT = BASE_DIR

# Read .env into the environment before anything below looks for a value.
# Secrets are kept in .env and .env is git-ignored, so the API key never
# ends up in the repository or in this file.
load_dotenv(PROJECT_ROOT / ".env")


def _env_flag(name: str, default: bool) -> bool:
    """Read a true/false setting from the environment.

    Accepts the spellings people actually type, because a setting that
    silently reads as False when someone wrote "TRUE" is a bug waiting to
    waste an afternoon.
    """
    raw = os.getenv(name)

    if raw is None or raw.strip() == "":
        return default

    return raw.strip().strip('"').strip("'").lower() in {"1", "true", "yes", "on"}


def _env_text(name: str, default: str) -> str:
    """Read a string setting, tolerating the quotes people put in .env files."""
    raw = os.getenv(name)

    if raw is None or raw.strip() == "":
        return default

    return raw.strip().strip('"').strip("'")


def _env_int(name: str, default: int) -> int:
    """Read a whole-number setting, falling back rather than crashing."""
    try:
        return int(_env_text(name, str(default)))
    except ValueError:
        print(f"[config] WARNING: {name} is not a number, using {default}")
        return default

# ---------------------------------------------------------------------------
# Supported languages
# ---------------------------------------------------------------------------
SUPPORTED_LANGUAGES = {
    "en": "English",
    "zu": "isiZulu",
    "xh": "isiXhosa",
    "ss": "siSwati",
    "st": "Sesotho",
    "af": "Afrikaans",
}

DEFAULT_LANGUAGE = "en"

# Below this confidence we do not guess - we ask the learner to choose.
LANGUAGE_CONFIDENCE_THRESHOLD = 0.35

# ---------------------------------------------------------------------------
# Matching thresholds
# ---------------------------------------------------------------------------
# The intent classifier's only gate. A pattern must reach this similarity
# score (rapidfuzz works on a 0-100 scale) or the classifier returns
# "fallback" instead of guessing. The same threshold is reused for subject
# alias matching in entity_extractor.py.
FUZZY_MATCH_THRESHOLD = 82

# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
# How many qualifications one recommendation reply shows. Five fits on a
# phone screen without scrolling; more than that reads as a wall of text.
RECOMMENDATION_LIMIT = 5

# How many programmes one "list the programmes in X" reply shows before it
# says "and N more". Higher than the recommendation limit because a learner
# asking for a list wants to scan it, but a faculty of fifty is still too many.
LIST_LIMIT = 15

# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------
API_TITLE = "UNIZULU Intelligent Qualification Recommendation System"
API_VERSION = "0.1.0"

# Origins allowed to call the API from a browser. "*" is fine while the
# frontend is on localhost, but must be narrowed to the real frontend
# address before this is ever exposed publicly.
CORS_ORIGINS = ["*"]

# The frontend folder, served by FastAPI itself so that the whole system runs
# on one address with one command. Same origin means no CORS involved at all,
# which removes the single most common "it worked on my machine" failure in a
# demonstration.
FRONTEND_DIR = PROJECT_ROOT.parent / "frontend"

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
# SQLite rather than MySQL or PostgreSQL. It needs no server to install or
# start, the whole database is one file we can copy or delete, and it speaks
# ordinary SQL - so the ER diagram in the documentation maps one-to-one onto
# db/schema.sql. For a demonstration and for one university group, the
# things SQLite gives up (many writers at once, network access) cost us
# nothing.
DATABASE_PATH = PROJECT_ROOT / _env_text("DATABASE_PATH", "db/unizulu.db")
SCHEMA_PATH = DB_DIR / "schema.sql"

# ---------------------------------------------------------------------------
# Accounts and security
# ---------------------------------------------------------------------------
MIN_PASSWORD_LENGTH = 8

# Grades a learner can register in. Grade 10 is where subject choice happens,
# so it is the earliest point at which this system is useful.
VALID_GRADES = (10, 11, 12)

# scrypt work factors. Higher n means a slower hash, which is the point -
# it is what makes a stolen database expensive to attack. n=2**14 takes a
# few hundredths of a second here, which a learner never notices.
SCRYPT_N = 2 ** 14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_KEY_LENGTH = 32
SALT_BYTES = 16

# How long a login lasts before the learner must sign in again.
SESSION_HOURS = _env_int("SESSION_HOURS", 12)

# ---------------------------------------------------------------------------
# Academic year
# ---------------------------------------------------------------------------
# South African school years run in four terms. Term 0 is reserved for a
# final National Senior Certificate result, which belongs to no single term.
VALID_TERMS = (1, 2, 3, 4)
FINAL_RESULT_TERM = 0

# A learner is "on track" for a qualification while they are within this many
# APS points of its minimum. Our heuristic, not a UNIZULU rule: marks move by
# a few points a term, so a learner three points short is realistically still
# in reach, while one fifteen points short needs to hear something different.
ON_TRACK_APS_TOLERANCE = 3

# ---------------------------------------------------------------------------
# Language model (Claude, from Anthropic)
# ---------------------------------------------------------------------------
# Claude has two jobs, and NEITHER of them is deciding whether a learner
# qualifies for anything - see services/llm_service.py for why that
# separation matters and how it is enforced:
#
#   1. Rewording the reply our own code already built (warmer, in the
#      learner's language).
#   2. Backing up the intent classifier: when our rapidfuzz classifier and
#      the rescue rules all give up, Claude is asked to pick ONE intent name
#      from our own list. The handler for that intent then computes the
#      answer exactly as before.
LLM_ENABLED = _env_flag("LLM_ENABLED", True)

# Haiku is Anthropic's fastest and cheapest model, which suits a chat window
# where our own code has already done the thinking. Put a different model id
# in .env (LLM_MODEL=...) to try another without touching the code.
LLM_MODEL = _env_text("LLM_MODEL", "claude-haiku-4-5-20251001")
ANTHROPIC_API_KEY = _env_text("ANTHROPIC_API_KEY", "")

# Job 2 can be switched off on its own, e.g. to show the marker what the
# Python classifier does unaided. LLM_ENABLED=false switches off both jobs.
LLM_INTENT_BACKUP = _env_flag("LLM_INTENT_BACKUP", True)

# The longest reply Claude may write. The system prompt asks for about 140
# words, which is roughly 200 tokens, so 1024 leaves plenty of room. A reply
# that still hits this limit was cut off mid-sentence and is thrown away.
LLM_MAX_TOKENS = 1024

# The classifier only answers with one intent name, but newer models think
# before answering and that thinking counts against this limit. At 20 the
# model ran out of room mid-thought on siSwati messages, so the answer was
# thrown away. 1024 leaves room to think; the answer itself stays one word.
LLM_CLASSIFIER_MAX_TOKENS = 1024

# If the API has not answered within this many seconds, give up and use the
# template reply. A learner waiting on a spinner is worse than a plainer
# answer, and a live demonstration must never hang.
LLM_TIMEOUT_SECONDS = 20.0

# Which languages the language model is allowed to reply in.
#
# READ THIS BEFORE THE DEMONSTRATION. A reply the model writes in isiZulu is
# generated live and has NOT been checked by a first-language speaker, which
# is exactly the risk the project rules warn about. It is a different thing
# from the corpus files - nothing is being shipped as verified content - but a
# Zulu-speaking examiner will still judge the wording.
#
# Remove a code from this set and the model answers in English instead, while
# the rest of the system still detects and reports the learner's language.
# Setting it to {"en"} is the cautious choice if no first-language speaker has
# reviewed the chatbot's live replies.
LLM_REPLY_LANGUAGES = {"en", "zu", "xh", "ss", "st", "af"}

# ---------------------------------------------------------------------------
# Password reset by one-time code
# ---------------------------------------------------------------------------
# Six digits, because the learner reads it off a phone and types it on a
# laptop. Length is not what makes it safe - the attempt limit and the short
# expiry are. See the comments on password_reset_codes in db/schema.sql.
OTP_LENGTH = 6
OTP_MINUTES = 10
OTP_MAX_ATTEMPTS = 5

# How long the learner has to choose a new password AFTER entering the code.
RESET_TOKEN_MINUTES = 15

# ---------------------------------------------------------------------------
# Email
# ---------------------------------------------------------------------------
# Leave SMTP_HOST empty and the system prints the code to the server terminal
# instead of sending it. That is deliberate: the whole reset flow can be built,
# tested and demonstrated with no mail account and no internet.
#
# To send real email with Gmail:
#   1. Turn on 2-Step Verification on the Google account.
#   2. Create an App Password (Google Account -> Security -> App passwords).
#      A normal Gmail password will NOT work and Google will reject it.
#   3. Put these in .env:
#        SMTP_HOST="smtp.gmail.com"
#        SMTP_PORT="587"
#        SMTP_USER="youraddress@gmail.com"
#        SMTP_PASSWORD="the 16-character app password"
#        SMTP_FROM="UNIZULU Chatbot <youraddress@gmail.com>"
SMTP_HOST = _env_text("SMTP_HOST", "")
SMTP_PORT = _env_int("SMTP_PORT", 587)
SMTP_USER = _env_text("SMTP_USER", "")
SMTP_PASSWORD = _env_text("SMTP_PASSWORD", "")
SMTP_FROM = _env_text("SMTP_FROM", "UNIZULU Chatbot <no-reply@unizulu.local>")

# DANGEROUS IN PRODUCTION, useful while building: when true, the API returns
# the one-time code in its own response so the flow can be demonstrated with no
# mail account at all. Anyone who knows an email address could then reset that
# account, so it must be false before this is ever put in front of real
# learners. The API says loudly in its response when this is on.
OTP_ECHO_IN_RESPONSE = _env_flag("OTP_ECHO_IN_RESPONSE", False)
