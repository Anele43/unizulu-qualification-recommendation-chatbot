"""
chatbot.py
==========
The chatbot itself: the orchestrator. This is the only module that knows the whole pipeline,
and it is the seam between the seven core modules and the web layer.

WHY A SEPARATE SERVICE LAYER?
-----------------------------
The FastAPI endpoint in app.py deliberately contains no chatbot
logic at all - it converts JSON into a call on this class and back again.
Keeping the reasoning here means:

    1. The whole chatbot can be tested and demonstrated without a running
       web server, which is how the tests in tests/ work.
    2. If the group later adds a WhatsApp or USSD front end, it calls the
       same handle_message() and behaves identically.
    3. There is one place to draw on a sequence diagram.

THE PIPELINE
------------
Every incoming message runs through the same stages, in order:

    1. language_detector   which of the six languages is this?
    2. corpus_loader       do we have an intent corpus for that language?
    3. intent_classifier   what is being asked?
    4. entity_extractor    which subjects and marks are in the message?
    5. recommender         (with aps_calculator) what do they qualify for?
    6. response_generator  say it back in the learner's language
    7. llm_service         Claude rewords the reply (optional)

Stages 1 to 4 always run. Stages 5 and 6 depend on which intent won. When
stage 3 and the rescue rules below cannot tell what is being asked, Claude
is asked to pick the intent instead (see CLAUDE BACKUP below).

FIVE RESCUE RULES
-----------------
Tracing real messages through the modules exposed five places where the
pipeline produces a useless answer. All five are handled here rather than
inside the core modules, because all five are decisions about the
conversation, not about language or scoring.

The first four share one insight: the intent classifier only knows the
corpus patterns, while the extractors know things the corpus does not. So
when the classifier returns "fallback" but an extractor found something,
the extractor is the better witness. They are tried in order of how
concrete their evidence is, because one message can trip several.

    RULE 1 - marks without a recognised question.
        "maths 72, english 65" scores zero in every language profile, so
        the detector is not confident, and it matches no corpus pattern,
        so the intent comes back "fallback". Replying "I didn't
        understand" to a message we understood perfectly is the worst
        thing this chatbot could do. So if the intent is fallback but we
        extracted subjects, we treat the message as marks being provided.

    RULE 2 - a bare qualification name.
        A learner who types just "nursing?" or "what about social work"
        matches no pattern, but they have named a qualification, so we
        answer with that qualification's requirements.

    RULE 3 - a bare interest.
        "I am interested in helping people" matches no pattern either, but
        it is plainly a request for suggestions, so we treat it as one.

    RULE 4 - a mark whose subject we could not name.
        "I got 80 for agriculture" gives us a number and a subject we have
        no alias for. We say which mark we could not place, rather than
        quietly leaving it out of the APS.

    CLAUDE BACKUP - when every rule above has given up.
        If the Python classifier and rules 1 to 4 all come back with
        "fallback", and Claude is switched on, Claude is shown our own list
        of intent names and asked which one the message means. Its answer is
        only used if it is exactly one of our names, and the handler for that
        intent still computes every fact. This is what lets the chatbot
        understand slang, heavy typos, and questions in a language that has
        no section in data/intents.json yet. With no API key this step is
        skipped and everything behaves as before.

    RULE 5 - a language we can read but cannot yet parse.
        data/intents.json has no section yet for isiXhosa, siSwati, Sesotho
        or Afrikaans. A question in one of them is detected correctly and
        then matches nothing, because there is no corpus to match it against. Rather than a
        generic English "I didn't understand", we say plainly that we can
        see the language but cannot answer questions in it yet. Marks
        still work in any language, through the subject alias table.
"""

import re
from collections import Counter
from dataclasses import dataclass, field

from rapidfuzz import fuzz, process

from config import (
    DEFAULT_LANGUAGE,
    LIST_LIMIT,
    RECOMMENDATION_LIMIT,
    SUPPORTED_LANGUAGES,
)
from core.aps_calculator import calculate_aps
from core.catalogue import qualifications_for_subject
from core.corpus_loader import load_language
from core.entity_extractor import extract
from core.intent_classifier import classify
from core.language_detector import detect, normalise
from core.progress_tracker import (
    find_by_code,
    progress_against,
    subject_advice,
)
from core.recommender import load_qualifications, recommend
from core.response_generator import format_recommendations, render
from services import llm_service


# ===========================================================================
# PART 1: Conversation state
# ===========================================================================

@dataclass
class ChatSession:
    """What the chatbot remembers about one learner between messages.

    Without this the bot cannot hold a conversation: it would ask "tell me
    your marks", the learner would answer, and the next message would have
    forgotten the question was ever asked. Subjects ACCUMULATE across
    messages, so a learner can send marks a few at a time, which is how
    people actually type on a phone.
    """

    session_id: str
    subjects: dict = field(default_factory=dict)     # canonical name -> mark
    interests: list = field(default_factory=list)
    language: str | None = None                      # last confident detection
    turns: int = 0

    # The qualification an anonymous learner said they are aiming for, so
    # "I want to study nursing" then "am I on track?" works without an
    # account. A signed-in learner's goal lives in the database instead.
    target: str | None = None

    # The last few messages each way, so the language model can follow the
    # conversation ("that one", "this degree"). Capped so an hour-long chat
    # does not grow every request without limit.
    history: list = field(default_factory=list)

    HISTORY_LIMIT = 12

    def remember_exchange(self, learner_message: str, reply: str) -> None:
        """Record one learner message and the reply it got."""
        self.history.append({"role": "learner", "message": learner_message})
        self.history.append({"role": "bot", "message": reply})
        del self.history[:-self.HISTORY_LIMIT]

    def remember_subjects(self, found: dict) -> None:
        """Merge newly extracted subjects over what we already knew.

        A later mention wins, so a learner correcting themselves with "no,
        maths was 75" overwrites the earlier value instead of being
        ignored.
        """
        self.subjects.update(found)

    def remember_interests(self, found: list) -> None:
        """Add interests we have not already recorded, preserving order."""
        for interest in found:
            if interest not in self.interests:
                self.interests.append(interest)


# ===========================================================================
# PART 2: What one turn produces
# ===========================================================================

@dataclass
class ChatResult:
    """Everything the pipeline decided about one message.

    `reply` is the only field a learner ever sees. The rest exists so the
    demonstration can show WHY the chatbot answered as it did - which
    language it settled on, which intent won and how confidently, what it
    extracted. Being able to show the reasoning is worth more marks than
    the answer on its own.
    """

    reply: str
    language: str
    language_name: str
    language_confident: bool
    intent: str
    intent_confidence: float
    subjects: dict = field(default_factory=dict)
    interests: list = field(default_factory=list)
    aps: int = 0
    recommendations: list = field(default_factory=list)
    qualification: str | None = None      # code, when one was identified
    session_id: str = "default"
    trace: list = field(default_factory=list)   # one line per pipeline stage

    # Set when the chatbot needs the interface to DO something rather than
    # just display text - currently only "collect_report", which asks the
    # frontend to show a marks table. Keeping this as data rather than
    # instructions in the reply text means the frontend can render a proper
    # form instead of asking the learner to type marks into a chat box.
    action: str | None = None
    action_data: dict = field(default_factory=dict)

    # True when Claude wrote the wording. False means the reply came from the
    # templates in responses.json - which happens with no API key, with no
    # internet, or when the call failed. Reported so a demonstration can show
    # that the system works either way.
    used_llm: bool = False

    # The learner this reply was personalised for, when they are signed in.
    learner_id: int | None = None
    target: str | None = None            # qualification code they are aiming at
    progress: dict | None = None         # their standing against that target


@dataclass
class TurnContext:
    """The working state of one message as it moves through the handlers.

    This exists so that every intent handler has the same short signature.
    When a handler later needs a new piece of evidence, it is added here
    once instead of changing the signature of every handler.
    """

    message: str
    language: str
    language_confident: bool
    session: ChatSession
    unmatched_marks: list = field(default_factory=list)
    trace: list = field(default_factory=list)

    # School subjects named without a mark, e.g. "which courses need
    # physical sciences" -> ["physical sciences"].
    mentioned: list = field(default_factory=list)

    # The signed-in learner's public details, or None for an anonymous chat.
    # Never carries their password material - see repository.get_learner.
    learner: dict | None = None

    # The qualification code they are working towards, read from the database.
    target: str | None = None

    # Filled in by a handler that needs the interface to do something.
    action: str | None = None
    action_data: dict = field(default_factory=dict)

    # Set when the reply is a complete list the learner asked for ("every
    # programme I qualify for"). The language model keeps replies short, and
    # a shortened list is a wrong answer, so these go out word for word.
    complete_list: bool = False


# ===========================================================================
# PART 3: Reading the qualification data
# ===========================================================================
# These helpers turn a learner's words into rows of qualifications.json.
# They live here rather than in recommender.py on purpose: the recommender
# scores a learner against qualifications, it does not read messages.

def _faculty_list() -> str:
    """Render the faculties as a bulleted list for the {faculty_list} slot.

    Built from qualifications.json, so adding a faculty to the data
    changes the answer with no code change.
    """
    faculties = load_qualifications().get("faculties", [])
    return "\n".join(f"- {faculty['name']}" for faculty in faculties)


def _interest_vocabulary() -> list[str]:
    """Every interest tag used anywhere in qualifications.json.

    The chatbot's interest vocabulary comes from the data rather than from
    a list written in Python, so a new qualification carrying a new tag
    immediately becomes something the chatbot can recognise being asked
    for.
    """
    tags = set()

    for qualification in load_qualifications().get("qualifications", []):
        for tag in qualification.get("interests", []):
            tags.add(tag.lower())

    return sorted(tags)


def find_interests(text: str) -> list[str]:
    """Find interest tags the learner mentioned, e.g. ["helping people"].

    Whole-word matching only, so a tag buried inside a longer word does
    not count.

    LIMITATION worth documenting: this recognises the tags themselves and
    not synonyms of them, so "I like computers" finds nothing while "I
    like technology" does. A synonym table in the JSON is the natural next
    improvement, and it belongs in the data, not here.
    """
    cleaned = normalise(text)
    found = []

    for tag in _interest_vocabulary():
        if re.search(rf"\b{re.escape(tag)}\b", cleaned):
            found.append(tag)

    return found


# ---------------------------------------------------------------------------
# Recognising a qualification by its name
# ---------------------------------------------------------------------------
# Learners shorten programme names. These are expanded before matching, so
# "bsc comp sci and maths" is read as "b sc computer science and mathematics".
# Applied as whole words, longest first, so "comp sci" is not half-replaced.
NAME_ALIASES = {
    "comp sci": "computer science",
    "compsci": "computer science",
    "cs": "computer science",
    "maths": "mathematics",
    "math": "mathematics",
    "applied maths": "applied mathematics",
    "stats": "statistics",
    "chem": "chemistry",
    "biochem": "biochemistry",
    "micro": "microbiology",
    "hms": "human movement science",
    "hr": "human resource",
    "hrm": "human resource management",
    "mis": "management information systems",
    "econ": "economics",
    "psych": "psychology",
    "poli sci": "political science",
    "pub admin": "public administration",
    "llb": "laws",
    "bsc": "b sc",
    "bcom": "b com",
    "beng": "b eng",
    "bed": "bachelor of education",
}

# Words in programme names that say what KIND of award it is, or join the
# parts together. They say nothing about which programme is meant - every
# B Sc name contains "b sc", "with", "as major 2" - so they are ignored.
NAME_FILLER = {
    "b", "sc", "sc4", "com", "admin", "eng", "a", "ba", "bachelor", "of",
    "in", "with", "as", "major", "2", "and", "4", "years", "year", "dip",
    "diploma", "h", "cert", "the",
}

# A name word found in at least this many programme names ("science",
# "management", "mathematics", "economics") is too common to identify one.
# Two such words alone - "maths and science", which a learner says about
# their school subjects - must not be read as naming B Sc Computer Science
# with Mathematics. They still count alongside a rarer word ("computer").
GENERIC_NAME_WORD_MIN = 10

# Below this similarity (0-100) a mistyped word is not corrected. High on
# purpose: "physics" must never be "corrected" into "physical".
NAME_TYPO_THRESHOLD = 85


def _stem(word: str) -> str:
    """Crude plural folding, so "sciences" matches "science". Applied to the
    message and the names alike, so it only has to be consistent, not
    linguistically correct."""
    if len(word) >= 4 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _expand_aliases(cleaned: str) -> str:
    for short in sorted(NAME_ALIASES, key=len, reverse=True):
        cleaned = re.sub(rf"\b{re.escape(short)}\b", NAME_ALIASES[short], cleaned)
    return cleaned


def _folded(text: str) -> str:
    """Normalised, aliases expanded, plurals folded - no typo correction."""
    return " ".join(_stem(word) for word in _expand_aliases(normalise(text)).split())


def _name_words(name: str) -> list[str]:
    """The words of a programme name that identify it, in order.

    "B Sc Computer Science with Mathematics as Major 2"
        -> ["computer", "science", "mathematic"]
    """
    return [
        _stem(word)
        for word in _expand_aliases(normalise(name)).split()
        if word not in NAME_FILLER
    ]


def _message_words(text: str, vocabulary: set[str]) -> list[str]:
    """The learner's words, expanded, stemmed and typo-corrected against the
    words that actually occur in programme names."""
    words = []

    for word in _expand_aliases(normalise(text)).split():
        word = _stem(word)

        # Only longer words are corrected. Short ones collide too easily.
        if word not in vocabulary and len(word) >= 5:
            match = process.extractOne(
                word, vocabulary, scorer=fuzz.ratio,
                score_cutoff=NAME_TYPO_THRESHOLD,
            )
            if match:
                word = match[0]

        words.append(word)

    return words


def _in_name_order(name_words: list[str], message_words: list[str]) -> bool:
    """True when the matched words appear in the message in the same order as
    in the name. Only a tie-break: it is what separates "computer science
    with mathematics" from "applied mathematics with computer sciences"."""
    positions = [
        message_words.index(word) for word in name_words if word in message_words
    ]
    return positions == sorted(positions)


def _code_pattern(code: str) -> str:
    """"Q-061" -> a regex that also accepts "q061", "q 061" and "Q-061"."""
    parts = [re.escape(part) for part in code.lower().split("-")]
    return r"(?<![a-z0-9])" + r"[\s-]?".join(parts) + r"(?![a-z0-9])"


def find_qualification_by_code(text: str) -> dict | None:
    """The qualification whose code appears in the message, if any."""
    lowered = text.lower()

    for qualification in load_qualifications().get("qualifications", []):
        if re.search(_code_pattern(qualification["code"]), lowered):
            return qualification

    return None


def find_qualification(text: str) -> tuple[dict | None, list[dict]]:
    """Work out which qualification a learner is asking about.

    Returns (the single best match or None, every equally good match).

    Two kinds of evidence, strongest first:

    1. The programme's own NAME. "computer science and mathematics" names
       both parts of "B Sc Computer Science with Mathematics as Major 2", but
       only one part of "... Computer Science with Physics ...". Counting how
       many identifying name words the learner used is what separates the
       six Computer Science programmes, which share every keyword. A name
       only counts when all its words were used, or at least two including
       one rarer than "science" - a lone "science" appears in twenty-two
       names and identifies none of them. Short forms ("comp sci", "maths")
       and typos ("computor") are resolved first.

    2. The `keywords` list in qualifications.json, for words that are not in
       the name ("nurse", "programming", "teacher"). The group extends these
       by editing data rather than Python.

    Within those, a longer keyword beats a shorter one ("social work" beats
    "work"), and name word order breaks the last ties. When qualifications
    still score identically we return no winner and hand back every
    candidate, so the chatbot can ask which was meant instead of guessing.
    """
    qualifications = load_qualifications().get("qualifications", [])

    # A programme code ("Q-061", "q061", "bsc-cs") is the most exact thing a
    # learner can give, so it is checked before any name matching.
    by_code = find_qualification_by_code(text)
    if by_code:
        return by_code, [by_code]

    names = {q["name"]: _name_words(q["name"]) for q in qualifications}
    vocabulary = {word for words in names.values() for word in words}
    name_counts = Counter(word for words in names.values() for word in set(words))

    cleaned = normalise(text)
    message_words = _message_words(text, vocabulary)
    expanded = " ".join(message_words)
    scored = []

    for qualification in qualifications:
        name_words = set(names[qualification["name"]])
        hits = {word for word in name_words if word in message_words}
        coverage = len(hits) / len(name_words) if name_words else 0.0
        distinctive = any(name_counts[w] < GENERIC_NAME_WORD_MIN for w in hits)

        # Every word of the name was used, or at least two with one of them
        # rarer than "science". Anything less identifies nothing.
        name_hits = len(hits)
        if not (coverage == 1.0 or (name_hits >= 2 and distinctive)):
            name_hits, coverage = 0, 0.0

        matched = [
            keyword
            for keyword in qualification.get("keywords", [])
            if re.search(rf"\b{re.escape(normalise(keyword))}\b", cleaned)
            or re.search(rf"\b{re.escape(_folded(keyword))}\b", expanded)
        ]

        if not name_hits and not matched:
            continue

        longest = max((len(keyword) for keyword in matched), default=0)
        in_order = name_hits > 0 and _in_name_order(
            names[qualification["name"]], message_words
        )

        score = (name_hits, coverage, len(matched), longest, in_order)
        scored.append((score, qualification))

    if not scored:
        return None, []

    scored.sort(key=lambda row: row[0], reverse=True)
    best_score = scored[0][0]

    # The catalogue lists a few programmes twice under different codes. The
    # learner cannot choose between two identical names, so keep one of each.
    tied, seen = [], set()
    for score, qualification in scored:
        if score == best_score and qualification["name"] not in seen:
            seen.add(qualification["name"])
            tied.append(qualification)

    if len(tied) == 1:
        return tied[0], tied

    return None, tied


# ---------------------------------------------------------------------------
# Recognising a faculty, a department or an APS in the message
# ---------------------------------------------------------------------------
# Words that join a faculty or department name together without saying which
# one it is: "Faculty OF Science, Agriculture AND Engineering".
UNIT_FILLER = {"faculty", "department", "of", "and", "the", "programme"}


def _unit_words(name: str) -> list[str]:
    return [w for w in _folded(name).split() if w not in UNIT_FILLER]


def _code_in(code: str, text: str) -> bool:
    """A faculty or department code typed as a code - in capitals.

    Case matters here, unlike programme codes: several department codes are
    everyday words ("LAW", "HIS", "CON", "COM"), and "what is law?" must not
    be read as a department code.
    """
    return re.search(rf"(?<![A-Za-z]){re.escape(code)}(?![A-Za-z])", text) is not None


def _best_units(text: str, units: list[dict], loose: bool = False) -> list[dict]:
    """The faculties or departments the message names, best first.

    A code in capitals wins outright. Otherwise a unit is named when every
    word of its name was used ("computer science department"), or when a
    word that belongs to no other unit's name was ("the nursing department").
    Ties go to the unit whose name begins with a matched word, which is what
    makes "faculty of science" mean Science, Agriculture and Engineering
    rather than Humanities and Social Sciences.

    `loose` accepts any shared word. Used when the learner has already said
    "faculty", so "faculty of science" is plainly about a faculty even though
    "science" is in two faculty names.
    """
    coded = [unit for unit in units if unit.get("code") and _code_in(unit["code"], text)]
    if coded:
        return coded[:1]

    words = {unit["name"]: _unit_words(unit["name"]) for unit in units}
    counts = Counter(w for ws in words.values() for w in set(ws))
    message = set(_folded(text).split())
    scored = []

    for unit in units:
        name_words = words[unit["name"]]
        hits = set(name_words) & message

        if not hits:
            continue

        complete = hits == set(name_words)
        unique = any(counts[w] == 1 for w in hits)

        if not (complete or unique or loose):
            continue

        leads = name_words[0] in hits
        scored.append(((complete, len(hits), leads), unit))

    if not scored:
        return []

    scored.sort(key=lambda row: row[0], reverse=True)
    best = scored[0][0]
    return [unit for score, unit in scored if score == best]


def find_faculties(text: str, loose: bool = False) -> list[dict]:
    """Faculties named in the message ("faculty of education", "FSAE")."""
    return _best_units(text, load_qualifications().get("faculties", []), loose)


def _says_faculty(text: str) -> bool:
    """The learner used the word faculty (isiZulu: ifakhalthi - draft)."""
    return re.search(r"facult|fakhalthi", text.lower()) is not None


def _says_department(text: str) -> bool:
    """The learner used the word department (isiZulu: umnyango - draft)."""
    return re.search(r"department|mnyango|mnyangweni", text.lower()) is not None


def _department_label(name: str) -> str:
    """"Department of Economics" -> "Economics", so replies can say "the
    Economics department" whichever way the catalogue spelled it."""
    return re.sub(r"^department of\s+", "", name or "", flags=re.IGNORECASE)


def find_departments(text: str) -> list[dict]:
    """Departments named in the message ("computer science department",
    "CSC")."""
    return _best_units(text, _all_departments())


def _all_departments() -> list[dict]:
    """The department list, plus any department that only appears on the
    programmes themselves, so every programme is reachable by department."""
    data = load_qualifications()
    departments = {d["code"]: dict(d) for d in data.get("departments", [])}

    # Qualifications carry their own department name and code; include any
    # the department list does not have, so every programme is reachable.
    for q in data.get("qualifications", []):
        code = q.get("department_code")
        if code and code not in departments:
            departments[code] = {
                "code": code, "name": q["department"], "faculty": q["faculty"],
            }

    return list(departments.values())


def find_aps_number(text: str) -> int | None:
    """"an aps of 28", "APS 30", "28 points" -> the number, else None."""
    match = re.search(
        r"\baps\b\D{0,12}?(\d{1,2})\b|\b(\d{1,2})\s*(?:aps|points)\b",
        text.lower(),
    )
    if not match:
        return None
    return int(match.group(1) or match.group(2))


def _unique_by_name(qualifications: list[dict]) -> list[dict]:
    """The catalogue lists a few programmes twice; show each name once."""
    seen, unique = set(), []
    for q in qualifications:
        if q["name"] not in seen:
            seen.add(q["name"])
            unique.append(q)
    return unique


def _grouped_by_faculty(rows: list, line) -> tuple[str, int]:
    """One heading per faculty, then one line per programme.

    `rows` are qualification dicts or Recommendations - anything with a
    "faculty" id - and `line` turns one row into its text. Faculties appear in
    the catalogue's order and only when they have a row. Returns the text and
    the number of faculties used.
    """
    def faculty_of(row):
        return row["faculty"] if isinstance(row, dict) else row.faculty

    blocks = []

    for faculty in load_qualifications().get("faculties", []):
        members = [row for row in rows if faculty_of(row) == faculty["id"]]

        if members:
            lines = "\n".join(f"- {line(row)}" for row in members)
            blocks.append(f"{faculty['name']} ({len(members)}):\n{lines}")

    known = {f["id"] for f in load_qualifications().get("faculties", [])}
    others = [row for row in rows if faculty_of(row) not in known]

    if others:
        lines = "\n".join(f"- {line(row)}" for row in others)
        blocks.append(f"Other ({len(others)}):\n{lines}")

    return "\n\n".join(blocks), len(blocks)


def _count_faculties(count: int) -> str:
    return "1 faculty" if count == 1 else f"{count} faculties"


# The few phrases the code builds itself, rather than responses.json, because
# they sit inside other sentences. English is the fallback for every other
# language. The isiZulu entries are a DRAFT awaiting first-language review,
# like the zu section of responses.json.
_YEARS = {
    "en": ("{n} year", "{n} years"),
    "zu": ("unyaka o-{n}", "iminyaka engu-{n}"),
}
_SUBJECT_LEVEL = {
    "en": ("{subject} at level {level} or better", "no specific subject requirements listed"),
    "zu": ("{subject} ezingeni {level} noma ngaphezulu", "azikho izifundo ezithile ezidingekayo ezibhaliwe"),
}


def _format_years(years, language: str = "en") -> str:
    one, many = _YEARS.get(language, _YEARS["en"])
    return (one if years == 1 else many).format(n=years)


def _format_required_subjects(qualification: dict, language: str = "en") -> str:
    """Describe required subjects as readable text rather than a raw dict.

    {"mathematics": 4, "english": 4} becomes
    "mathematics at level 4 or better, english at level 4 or better".
    """
    required = qualification.get("required_subjects", {})
    line, none = _SUBJECT_LEVEL.get(language, _SUBJECT_LEVEL["en"])

    if not required:
        return none

    return ", ".join(
        line.format(subject=subject, level=level)
        for subject, level in required.items()
    )


# ===========================================================================
# PART 4: The orchestrator
# ===========================================================================

class ChatService:
    """Runs one message through the whole pipeline and produces a reply.

    One instance serves every learner. Sessions are held in a dictionary
    keyed by session_id, which is enough for the demonstration and for the
    frontend to hold a conversation.

    NOTE for the documentation: this state is in memory, so restarting the
    server forgets every conversation, and two server processes would not
    share sessions. A real deployment would keep sessions in a database.
    We record the limitation rather than pretending it is not there.
    """

    def __init__(self) -> None:
        self._sessions: dict[str, ChatSession] = {}

        # The routing table. Each intent name in data/intents.json
        # maps to exactly one handler method. Adding an intent means
        # adding one method and one line here; nothing else in the class
        # changes. Two intents share a handler because "what can I study"
        # and "here are my marks" both mean: recommend something.
        self._handlers = {
            "greeting": self._handle_greeting,
            "goodbye": self._handle_goodbye,
            "thanks": self._handle_thanks,
            "ask_faculties": self._handle_faculties,
            "ask_how_to_apply": self._handle_how_to_apply,
            "ask_entry_requirements": self._handle_entry_requirements,
            "ask_recommendation": self._handle_recommendation,
            "provide_subjects_and_marks": self._handle_recommendation,
            "state_career_goal": self._handle_career_goal,
            "ask_subject_advice": self._handle_subject_advice,
            "ask_progress": self._handle_progress,
            "ask_duration": self._handle_duration,
            "ask_department_of": self._handle_department_of,
            "ask_faculty_of": self._handle_faculty_of,
            "list_qualifications": self._handle_list_qualifications,
            "fallback": self._handle_fallback,
        }

    # -- session handling --------------------------------------------------

    def get_session(self, session_id: str) -> ChatSession:
        """Fetch a session, creating it on first use."""
        if session_id not in self._sessions:
            self._sessions[session_id] = ChatSession(session_id=session_id)

        return self._sessions[session_id]

    def reset_session(self, session_id: str) -> None:
        """Forget one conversation. The frontend calls this for 'start over'."""
        self._sessions.pop(session_id, None)

    # -- stage 1: language -------------------------------------------------

    def _decide_language(
        self,
        message: str,
        session: ChatSession,
        override: str | None,
        trace: list,
    ) -> tuple[str, bool]:
        """Choose the language to answer in, and say how sure we are.

        Three sources, in order of how much we trust them:

            1. An explicit choice from the caller. If the learner picked a
               language in the interface, that beats any guess we make.
            2. A confident detection from this message.
            3. The language this session was already speaking. A learner
               who greets us in isiZulu and then sends bare marks should
               not be switched to English half way through.

        Falling back to English with confident=False is the last resort,
        and the caller can see on the result that it happened.
        """
        if override:
            if override in SUPPORTED_LANGUAGES:
                trace.append(
                    f"language: '{override}' supplied by caller, detection skipped"
                )
                return override, True

            trace.append(f"language: ignored unsupported override '{override}'")

        detection = detect(message)

        if detection.is_confident:
            trace.append(
                f"language: detected {detection.language} ({detection.name}) "
                f"confidence {detection.confidence}"
            )
            return detection.language, True

        if session.language:
            trace.append(
                f"language: detection weak ({detection.confidence}), kept "
                f"session language '{session.language}'"
            )
            return session.language, False

        trace.append(
            f"language: detection weak ({detection.confidence}), defaulted "
            f"to '{DEFAULT_LANGUAGE}'"
        )
        return DEFAULT_LANGUAGE, False

    # -- stage 0: the signed-in learner -----------------------------------

    def _load_learner_context(
        self, learner: dict | None, session: ChatSession, trace: list
    ) -> str | None:
        """Load a signed-in learner's marks and goal into the session.

        Returns their target qualification code, or None.

        The database wins over anything typed in this conversation, because
        marks entered on the report form carry a grade and a term while marks
        typed into a chat box do not. Marks mentioned in chat are still merged
        on top afterwards, so "actually maths was 75" still works within a
        conversation - it just does not silently rewrite their record.
        """
        if not learner:
            return None

        # Imported here, not at the top of the file, so that the orchestrator
        # and its tests still run with no database - which is how the
        # anonymous chat path is tested.
        from db import repository

        saved = repository.latest_marks(learner["id"])

        if saved:
            # Under, not over: the session's own marks are the newer claim.
            merged = dict(saved)
            merged.update(session.subjects)
            session.subjects = merged
            trace.append(
                f"learner: loaded {len(saved)} saved marks for "
                f"{learner['first_name']} (grade {learner['grade']})"
            )
        else:
            trace.append(
                f"learner: {learner['first_name']} (grade {learner['grade']}) "
                "has no marks saved yet"
            )

        target = repository.get_target(learner["id"])

        if target:
            trace.append(f"learner: aiming at {target}")

        return target

    # -- rescuing a fallback ----------------------------------------------

    def _rescue_fallback(
        self,
        intent: str,
        message: str,
        extraction,
        interests: list,
        trace: list,
    ) -> str:
        """Reinterpret a "fallback" when the message clearly said something.

        The classifier only knows the corpus patterns. The extractors know
        things the corpus does not: a subject name, a qualification name, an
        interest. When the classifier gave up but an extractor did not, the
        extractor is the better witness, and answering "I didn't understand"
        would be plainly wrong.

        The three rules are tried in order of how specific the evidence is,
        because a message can trip more than one:

            marks   >   a named qualification   >   an interest

        Marks win because they are the most concrete thing a learner can
        give us. An interest is the vaguest, so it is the last resort.
        """
        if intent != "fallback":
            return intent

        # RULE 1: marks we understood, question we did not.
        if extraction.subjects:
            trace.append(
                "rule 1: fallback, but subjects were extracted, so treating "
                "this as marks being provided"
            )
            return "provide_subjects_and_marks"

        # RULE 2: the learner named a qualification, e.g. just "nursing?".
        qualification, candidates = find_qualification(message)
        if qualification or candidates:
            named = qualification["code"] if qualification else "several"
            trace.append(
                f"rule 2: fallback, but a qualification was named ({named}), "
                "so answering about its requirements"
            )
            return "ask_entry_requirements"

        # RULE 2b: a faculty or department was named, e.g. "courses in FHSS".
        # Only when it was named plainly - by its code, or with the word
        # "faculty" or "department" - because a department name on its own
        # ("computer science") is more often about a programme.
        says_unit = _says_faculty(message) or _says_department(message)
        units = load_qualifications().get("faculties", []) + _all_departments()
        coded = any(
            unit.get("code") and _code_in(unit["code"], message) for unit in units
        )
        if coded or (says_unit and (find_faculties(message, loose=True)
                                    or find_departments(message))):
            trace.append(
                "rule 2b: fallback, but a faculty or department was named, "
                "so listing its programmes"
            )
            return "list_qualifications"

        # RULE 3: an interest, e.g. "I am interested in helping people".
        if interests:
            trace.append(
                f"rule 3: fallback, but interests were named ({interests}), "
                "so treating this as a request for recommendations"
            )
            return "ask_recommendation"

        # RULE 4: marks we could not place, e.g. "I got 80 for agriculture"
        # when that subject has no alias. The weakest of the four signals,
        # so it is tried last - but it still beats "I didn't understand",
        # because the learner plainly gave us a mark.
        if extraction.unmatched_marks:
            trace.append(
                f"rule 4: fallback, but marks with no recognised subject "
                f"({extraction.unmatched_marks}), so asking which subjects "
                "they belong to"
            )
            return "provide_subjects_and_marks"

        return "fallback"

    # -- the main entry point ---------------------------------------------

    def handle_message(
        self,
        message: str,
        session_id: str = "default",
        language: str | None = None,
        learner: dict | None = None,
    ) -> ChatResult:
        """Answer one message, then remember the exchange for the next turn.

        The pipeline itself lives in _run_pipeline. Recording the history
        here, around it, means every one of its early returns is recorded
        too, and the language model sees the conversation so far - which is
        what makes "what jobs can I do with that degree?" answerable.
        """
        session = self.get_session(session_id)

        result = self._run_pipeline(message, session_id, language, learner)

        if message and message.strip():
            session.remember_exchange(message.strip(), result.reply)

        return result

    def _run_pipeline(
        self,
        message: str,
        session_id: str = "default",
        language: str | None = None,
        learner: dict | None = None,
    ) -> ChatResult:
        """Run one learner message through the whole pipeline.

        Args:
            message:    what the learner typed.
            session_id: which conversation this message belongs to.
            language:   optional override, for when the learner picked a
                        language in the interface. Skips detection.
            learner:    the signed-in learner's public details, or None for
                        an anonymous chat. When supplied, their saved marks
                        and chosen qualification are loaded from the database,
                        so the chatbot already knows their results without
                        being told again.

        This method does not raise. A message it cannot make sense of
        produces a fallback reply, because a chatbot that crashes during a
        live demonstration is worth no marks at all.
        """
        session = self.get_session(session_id)
        session.turns += 1
        trace: list[str] = []

        # --- stage 0: who is asking? -------------------------------------
        # A signed-in learner's marks live in the database, which is the
        # source of truth. Loading them here rather than asking the learner
        # to retype them is the whole point of having accounts: the chatbot
        # already knows their results, exactly as they expect it to.
        target = self._load_learner_context(learner, session, trace)

        # No account: fall back to a goal named earlier in this conversation.
        if target is None and session.target:
            target = session.target
            trace.append(f"session: aiming at {target} (said earlier in this chat)")

        # An empty or punctuation-only message has nothing to detect,
        # classify or extract, so we stop before doing the work.
        if not message or not message.strip():
            language_code = session.language or DEFAULT_LANGUAGE
            trace.append("input: empty message, pipeline skipped")

            return ChatResult(
                reply=render("fallback", language_code),
                language=language_code,
                language_name=SUPPORTED_LANGUAGES[language_code],
                language_confident=False,
                intent="empty",
                intent_confidence=0.0,
                subjects=dict(session.subjects),
                interests=list(session.interests),
                aps=calculate_aps(session.subjects).total if session.subjects else 0,
                session_id=session_id,
                trace=trace,
            )

        # --- stage 1: which language? ------------------------------------
        chosen_language, confident = self._decide_language(
            message, session, language, trace
        )

        # Only a confident answer is worth remembering. Remembering a guess
        # would let one weak detection lock the whole conversation into the
        # wrong language.
        if confident:
            session.language = chosen_language

        # --- stage 2: do we have a corpus for that language? -------------
        corpus = load_language(chosen_language)
        corpus_available = bool(corpus)

        if corpus_available:
            trace.append(
                f"corpus: {len(corpus)} intents available for '{chosen_language}'"
            )
        else:
            trace.append(f"corpus: no intent patterns for '{chosen_language}' yet")

        # --- stage 3: what is being asked? -------------------------------
        intent_result = classify(message, chosen_language)
        matched = (
            f" via '{intent_result.matched_pattern}'"
            if intent_result.matched_pattern
            else ""
        )
        trace.append(
            f"intent: {intent_result.intent} "
            f"confidence {intent_result.confidence}{matched}"
        )

        # --- stage 4: what facts are in the message? ---------------------
        extraction = extract(message)

        if extraction.subjects:
            session.remember_subjects(extraction.subjects)
            trace.append(f"entities: subjects {extraction.subjects}")

        if extraction.mentioned:
            trace.append(
                f"entities: mentioned without marks {extraction.mentioned}"
            )

        if extraction.unmatched_marks:
            trace.append(
                f"entities: marks with no recognised subject "
                f"{extraction.unmatched_marks}"
            )

        interests = find_interests(message)

        if interests:
            session.remember_interests(interests)
            trace.append(f"entities: interests {interests}")

        # --- RULES 1 to 4: rescue a fallback we actually understood ------
        intent = self._rescue_fallback(
            intent_result.intent, message, extraction, interests, trace
        )

        # --- CLAUDE BACKUP: every Python rule has given up ----------------
        if intent == "fallback":
            intent = self._ask_claude_for_intent(message, trace)

        # --- RULE 5: a language we can read but cannot yet parse ---------
        # Only needed without the language model. With it, the fallback
        # handler's reply is passed to Claude, which answers the learner in
        # their own language whether or not we have a corpus for it.
        llm_ready, _ = llm_service.is_available()

        if intent == "fallback" and not corpus_available and not llm_ready:
            trace.append(
                f"rule 5: '{chosen_language}' has no corpus, so explaining "
                "that rather than answering 'I did not understand'"
            )
            reply = render(
                "language_corpus_missing",
                chosen_language,
                language_name=SUPPORTED_LANGUAGES[chosen_language],
            )

            return self._build_result(
                reply, chosen_language, confident, intent_result, session, trace,
                learner=learner, target=target,
            )

        # --- stages 5 and 6: act on the intent, then say it back ---------
        turn = TurnContext(
            message=message,
            language=chosen_language,
            language_confident=confident,
            session=session,
            unmatched_marks=extraction.unmatched_marks,
            trace=trace,
            mentioned=list(extraction.mentioned),
            learner=learner,
            target=target,
        )

        # .get with a default means an intent that exists in the corpus but
        # has no handler yet degrades to fallback instead of raising.
        handler = self._handlers.get(intent, self._handle_fallback)
        reply, recommendations, qualification_code = handler(turn)

        # --- stage 7: let the language model do the wording --------------
        # Everything above has already decided WHAT to say. This step only
        # changes HOW it is said, and it is skipped entirely if the model is
        # unavailable - so the reply above is always a complete answer on its
        # own.
        reply, used_llm = self._polish_with_llm(
            reply, turn, recommendations, qualification_code
        )

        return self._build_result(
            reply,
            chosen_language,
            confident,
            intent_result,
            session,
            trace,
            recommendations=recommendations,
            qualification=qualification_code,
            intent_override=intent,
            learner=learner,
            target=turn.target or target,
            action=turn.action,
            action_data=turn.action_data,
            used_llm=used_llm,
        )

    # -- the backup intent classifier ---------------------------------------

    def _ask_claude_for_intent(self, message: str, trace: list) -> str:
        """Ask Claude which intent the message means. Returns "fallback" if
        Claude is off, fails, or answers with something that is not one of
        our intent names.

        Tried only after the Python classifier AND rescue rules 1 to 4, for
        two reasons. Our own code is free, instant and gives the same answer
        every time, so it goes first. And most messages are understood before
        this point, so most messages never cost an API call.
        """
        available, reason = llm_service.is_available()

        if not available or not llm_service.LLM_INTENT_BACKUP:
            why = reason if not available else "LLM_INTENT_BACKUP is false in .env"
            trace.append(f"intent backup: skipped ({why})")
            return "fallback"

        intent = llm_service.classify_intent(message)

        # An intent Claude chose must also have a handler here. The menu it
        # chooses from is the corpus, so this only matters if someone adds an
        # intent to intents.json before writing its handler.
        if intent is None or intent not in self._handlers:
            trace.append("intent backup: Claude could not classify it either")
            return "fallback"

        trace.append(f"intent backup: Claude classified it as {intent}")
        return intent

    # -- stage 7: the language model ---------------------------------------

    def _polish_with_llm(
        self,
        reply: str,
        turn: TurnContext,
        recommendations: list,
        qualification_code: str | None,
    ) -> tuple[str, bool]:
        """Hand the finished reply to Claude to reword. Returns (reply, used).

        The facts are gathered here and passed in; the model is never asked to
        work anything out. If it is unavailable or fails, the template reply
        passes through untouched, which is why this returns the original reply
        rather than raising.
        """
        if turn.complete_list:
            turn.trace.append("llm: skipped (complete list - every line kept)")
            return reply, False

        available, reason = llm_service.is_available()

        if not available:
            turn.trace.append(f"llm: skipped ({reason})")
            return reply, False

        # Only the learner's FIRST NAME goes to the API. Never surname,
        # never email - see the privacy note in llm_service.
        learner = turn.learner or {}
        progress = None

        code = qualification_code or turn.target

        if code and turn.session.subjects:
            report = progress_against(code, turn.session.subjects)

            if report is not None:
                progress = {
                    "qualification_name": report.qualification_name,
                    "aps_now": report.aps_now,
                    "aps_required": report.aps_required,
                    "status": report.status,
                    "headline": report.headline,
                    "advice": report.advice,
                    "blocking_choices": report.blocking_choices,
                }

        facts = llm_service.build_facts(
            system_reply=reply,
            language=turn.language,
            first_name=learner.get("first_name"),
            grade=learner.get("grade"),
            matric_status=learner.get("matric_status"),
            subjects=turn.session.subjects or None,
            aps=calculate_aps(turn.session.subjects).total
                if turn.session.subjects else None,
            target=progress,
            recommendations=[
                {
                    "name": r.name,
                    "eligible": r.eligible,
                    "aps_required": r.aps_required,
                    "aps_achieved": r.aps_achieved,
                    "reasons": r.reasons,
                }
                for r in (recommendations or [])
            ] or None,
        )

        polished = llm_service.generate(
            learner_message=turn.message,
            facts=facts,
            language=turn.language,
            history=turn.session.history,
        )

        if polished is None:
            turn.trace.append("llm: call failed, kept the template reply")
            return reply, False

        turn.trace.append(f"llm: reworded by {llm_service.LLM_MODEL}")
        return polished, True

    def _build_result(
        self,
        reply: str,
        language: str,
        confident: bool,
        intent_result,
        session: ChatSession,
        trace: list,
        recommendations: list | None = None,
        qualification: str | None = None,
        intent_override: str | None = None,
        learner: dict | None = None,
        target: str | None = None,
        action: str | None = None,
        action_data: dict | None = None,
        used_llm: bool = False,
    ) -> ChatResult:
        """Assemble the ChatResult, deriving the APS from the session.

        The APS is calculated here rather than passed in, for the same
        reason format_recommendations derives it: one fact should have one
        source, or the two copies eventually disagree.
        """
        aps = calculate_aps(session.subjects).total if session.subjects else 0

        # The learner's standing against their goal, reported on every turn so
        # the interface can keep a progress badge on screen without having to
        # ask a second time.
        progress = None

        if target and session.subjects:
            report = progress_against(target, session.subjects)

            if report is not None:
                progress = {
                    "qualification_code": report.qualification_code,
                    "qualification_name": report.qualification_name,
                    "aps_now": report.aps_now,
                    "aps_required": report.aps_required,
                    "aps_gap": report.aps_gap,
                    "status": report.status,
                    "headline": report.headline,
                }

        return ChatResult(
            reply=reply,
            language=language,
            language_name=SUPPORTED_LANGUAGES[language],
            language_confident=confident,
            intent=intent_override or intent_result.intent,
            intent_confidence=intent_result.confidence,
            subjects=dict(session.subjects),
            interests=list(session.interests),
            aps=aps,
            recommendations=recommendations or [],
            qualification=qualification,
            session_id=session.session_id,
            trace=trace,
            action=action,
            action_data=action_data or {},
            used_llm=used_llm,
            learner_id=(learner or {}).get("id"),
            target=target,
            progress=progress,
        )

    # -- intent handlers ---------------------------------------------------
    # Every handler takes the TurnContext and returns the same triple:
    #     (reply text, recommendations, qualification code)
    # so the routing table can call any of them in the same way.

    def _handle_greeting(self, turn: TurnContext) -> tuple[str, list, None]:
        return render("greeting", turn.language), [], None

    def _handle_goodbye(self, turn: TurnContext) -> tuple[str, list, None]:
        return render("goodbye", turn.language), [], None

    def _handle_thanks(self, turn: TurnContext) -> tuple[str, list, None]:
        return render("thanks", turn.language), [], None

    def _handle_faculties(self, turn: TurnContext) -> tuple[str, list, None]:
        reply = render(
            "ask_faculties", turn.language, faculty_list=_faculty_list()
        )
        return reply, [], None

    def _handle_how_to_apply(self, turn: TurnContext) -> tuple[str, list, None]:
        return render("ask_how_to_apply", turn.language), [], None

    def _handle_recommendation(self, turn: TurnContext) -> tuple[str, list, None]:
        """Recommend qualifications, or ask for marks if we have none.

        Uses the session's accumulated subjects rather than only this
        message's, so "what can I study" works as a follow-up to marks
        that were sent two messages ago.
        """
        # Marks we could not attach to a subject are reported FIRST, before
        # whatever follows, because they change how much the rest is worth.
        # An APS built from four of a learner's seven subjects is not a small
        # error, it is the wrong answer - and it is most likely in the
        # languages we have fewest subject aliases for.
        warning = ""

        if turn.unmatched_marks:
            warning = render(
                "subjects_not_recognised",
                turn.language,
                marks=", ".join(str(mark) for mark in turn.unmatched_marks),
            )
            turn.trace.append(
                f"recommend: warned about {len(turn.unmatched_marks)} "
                "unplaced marks"
            )

        def with_warning(reply: str) -> str:
            """Put the warning above a reply, when there is one."""
            return f"{warning}\n\n{reply}" if warning else reply

        # "What can I study with an APS of 28?" - no marks, but an APS is
        # enough to list what that APS reaches.
        if not turn.session.subjects and find_aps_number(turn.message) is not None:
            turn.trace.append("recommend: no marks, but an APS was given")
            return self._handle_list_qualifications(turn)

        if not turn.session.subjects:
            turn.trace.append(
                "recommend: no subjects known yet, asking for marks"
            )
            reply = render("ask_recommendation_no_marks", turn.language)
            return with_warning(reply), [], None

        # Every programme in qualifications.json is scored, not just the top
        # few. With a limit, a strong learner saw five programmes from one
        # faculty - the first five alphabetically among equal scores - and
        # never learnt they also qualified for seventy more elsewhere.
        scored = recommend(
            turn.session.subjects,
            turn.session.interests,
            limit=len(self._all_qualifications()),
        )
        seen = set()
        eligible = []
        for result in scored:
            if result.eligible and result.name not in seen:
                seen.add(result.name)
                eligible.append(result)

        turn.trace.append(
            f"recommend: scored {len(scored)} qualifications, "
            f"{len(eligible)} eligible"
        )

        # Nothing met yet: the closest few, each with the reason it is not
        # met, is more useful than a list of every programme they miss.
        if not eligible:
            closest = scored[:RECOMMENDATION_LIMIT]
            reply = format_recommendations(closest, turn.language)
            return with_warning(reply), closest, None

        listing, faculty_count = _grouped_by_faculty(
            eligible, lambda rec: f"{rec.name} (APS {rec.aps_required})"
        )
        reply = render(
            "recommendation_all_eligible", turn.language,
            aps=eligible[0].aps_achieved, count=len(eligible),
            faculties=_count_faculties(faculty_count),
            faculty_count=faculty_count,
        )
        reply = f"{reply}\n\n{listing}\n\n" + render(
            "recommendation_all_eligible_next", turn.language
        )

        # A learner with a goal, or one asking a question in the middle of a
        # conversation ("...what marks must I aim for?" after discussing law),
        # wants an answer about THAT, not a list of fifty programmes. The
        # language model answers them instead: it sees the conversation, and
        # every eligible programme is still in its facts.
        follow_up_question = bool(turn.session.history) and "?" in turn.message
        turn.complete_list = (
            len(eligible) > RECOMMENDATION_LIMIT
            and not turn.target
            and not follow_up_question
        )

        return with_warning(reply), eligible, None

    def _handle_entry_requirements(
        self, turn: TurnContext
    ) -> tuple[str, list, str | None]:
        """Answer what a named qualification requires.

        There are three outcomes, and they need three different replies,
        because "which one did you mean?" and "name a qualification" are
        different questions:

            - we identified exactly one qualification
            - several were equally likely
            - the learner never named one at all
        """
        qualification, candidates = find_qualification(turn.message)

        if qualification is None and len(candidates) > 1:
            options = " or ".join(candidate["name"] for candidate in candidates)
            turn.trace.append(
                "requirements: ambiguous between "
                f"{[candidate['code'] for candidate in candidates]}"
            )
            reply = render(
                "qualification_ambiguous", turn.language, options=options
            )
            return reply, [], None

        if qualification is None:
            turn.trace.append(
                "requirements: no qualification named in the message"
            )
            return render("ask_entry_requirements", turn.language), [], None

        turn.trace.append(f"requirements: matched {qualification['code']}")

        answer = self._qualification_card(qualification, turn)

        # If we already know this learner's marks, tell them where they
        # stand instead of making them ask a second question.
        if turn.session.subjects:
            standing = self._standing_against(qualification, turn)

            if standing:
                answer = f"{answer}\n\n{standing}"

        return answer, [], qualification["code"]

    def _handle_career_goal(self, turn: TurnContext) -> tuple[str, list, str | None]:
        """"I want to study nursing" - record what they are aiming at.

        Saving the goal is what turns every later question into a personal
        one: "am I on track?" has no meaning until the system knows what for.
        """
        qualification, candidates = find_qualification(turn.message)

        if qualification is None:
            options = ", ".join(
                q["name"] for q in (candidates or self._all_qualifications())
            )
            turn.trace.append("goal: could not tell which qualification was meant")
            return render("goal_unknown", turn.language, options=options), [], None

        # Only a signed-in learner has somewhere to save it. An anonymous
        # visitor still gets the answer, just not the memory.
        if turn.learner:
            from db import repository

            repository.set_target(turn.learner["id"], qualification["code"])
            turn.target = qualification["code"]
            turn.trace.append(
                f"goal: saved {qualification['code']} for learner "
                f"{turn.learner['id']}"
            )
        else:
            turn.session.target = qualification["code"]
            turn.target = qualification["code"]
            turn.trace.append(
                f"goal: {qualification['code']} remembered for this "
                "conversation (nobody signed in)"
            )

        reply = render(
            "goal_recorded", turn.language,
            qualification_name=qualification["name"],
        )

        # Knowing the goal, the most useful next thing depends on the grade.
        advice = self._goal_follow_up(qualification, turn)

        if advice:
            reply = f"{reply}\n\n{advice}"

        return reply, [], qualification["code"]

    def _goal_follow_up(self, qualification: dict, turn: TurnContext) -> str:
        """What to say straight after a learner names their goal.

        Grade 10 needs subject choice advice, because that is the decision in
        front of them and it is nearly irreversible. Grade 11 and 12 need to
        know where they currently stand, if we have marks.
        """
        grade = (turn.learner or {}).get("grade")

        if grade == 10 or not turn.session.subjects:
            advice = subject_advice(
                qualification["code"],
                current_subjects=list(turn.session.subjects.keys()),
            )

            if advice is None:
                return ""

            lines = list(advice.warnings) + list(advice.advice)
            return "\n".join(lines)

        report = progress_against(qualification["code"], turn.session.subjects)

        if report is None:
            return ""

        return f"{report.headline}\n" + "\n".join(report.advice)

    def _handle_subject_advice(self, turn: TurnContext) -> tuple[str, list, str | None]:
        """"Which subjects should I take for nursing?" - the grade 10 question.

        Answered from the qualification's required and recommended subjects,
        converted from APS levels into percentages, because a level means
        nothing to a learner and a percentage is what is on their report.
        """
        qualification, candidates = find_qualification(turn.message)
        code = qualification["code"] if qualification else turn.target

        if code is None:
            if candidates:
                options = ", ".join(c["name"] for c in candidates)
                return (
                    render("goal_unknown", turn.language, options=options),
                    [], None,
                )

            turn.trace.append("subject advice: no qualification named or saved")
            return render("no_goal_yet", turn.language), [], None

        advice = subject_advice(
            code, current_subjects=list(turn.session.subjects.keys())
        )

        if advice is None:
            return render("ask_entry_requirements", turn.language), [], None

        turn.trace.append(f"subject advice: built for {code}")

        # Warnings first. A learner taking Mathematical Literacy when the
        # qualification needs Mathematics has a problem that outranks every
        # other piece of advice on the page.
        lines = list(advice.warnings) + list(advice.advice)

        reply = render(
            "subject_advice", turn.language,
            qualification_name=advice.qualification_name,
            faculty=advice.faculty,
            aps_required=advice.aps_required,
            advice="\n".join(lines),
        )

        return reply, [], advice.qualification_code

    def _handle_progress(self, turn: TurnContext) -> tuple[str, list, str | None]:
        """"Am I still on track?" - measure them against their saved goal.

        Every number here comes from progress_tracker, which uses the same
        eligibility rule as the recommender, so the chatbot cannot tell a
        learner they are on track for something the recommender would refuse.
        """
        qualification, _ = find_qualification(turn.message)
        code = qualification["code"] if qualification else turn.target

        if code is None:
            turn.trace.append("progress: no qualification to measure against")
            return render("no_goal_yet", turn.language), [], None

        if not turn.session.subjects:
            target_row = find_by_code(code)
            name = target_row["name"] if target_row else code
            turn.trace.append("progress: no marks on record, asking for a report")

            # Ask the interface to show a marks table rather than making the
            # learner type marks into a chat box.
            turn.action = "collect_report"
            turn.action_data = {
                "grade": (turn.learner or {}).get("grade"),
                "qualification_code": code,
            }

            return (
                render("progress_no_marks", turn.language, qualification_name=name),
                [], code,
            )

        report = progress_against(code, turn.session.subjects)

        if report is None:
            return render("ask_entry_requirements", turn.language), [], None

        turn.trace.append(
            f"progress: {code} status={report.status} "
            f"aps {report.aps_now}/{report.aps_required}"
        )

        lines = list(report.blocking_choices) + list(report.advice)

        reply = render(
            "progress_report", turn.language,
            qualification_name=report.qualification_name,
            headline=report.headline,
            advice="\n".join(lines),
        )

        return reply, [], report.qualification_code

    def _qualification_card(self, qualification: dict, turn: TurnContext) -> str:
        """Everything qualifications.json knows about one programme."""
        department = _department_label(qualification.get("department")) or "not listed"
        if qualification.get("department_code"):
            department = f"{department} ({qualification['department_code']})"

        return render(
            "qualification_requirements",
            turn.language,
            name=qualification["name"],
            code=qualification["code"],
            faculty=self._faculty_name(qualification["faculty"]),
            department=department,
            duration=_format_years(qualification.get("duration_years", "?"), turn.language),
            aps_required=qualification["min_aps"],
            required_subjects=_format_required_subjects(qualification, turn.language),
            admission_requirements=(
                qualification.get("admission_requirements") or "not listed"
            ),
        )

    # -- one detail of one programme ------------------------------------------

    def _handle_duration(self, turn: TurnContext) -> tuple[str, list, str | None]:
        """"How long is computer science with mathematics?\""""
        return self._answer_detail(
            turn, "duration",
            value=lambda q: _format_years(q.get("duration_years", "?"), turn.language),
        )

    def _handle_department_of(self, turn: TurnContext) -> tuple[str, list, str | None]:
        """"Which department offers B Sc Computer Science with Mathematics?\""""
        return self._answer_detail(
            turn, "department",
            value=lambda q: (
                f"{_department_label(q.get('department'))} ({q['department_code']})"
                if q.get("department_code")
                else _department_label(q.get("department")) or "not listed"
            ),
        )

    def _handle_faculty_of(self, turn: TurnContext) -> tuple[str, list, str | None]:
        """"Which faculty is social work in?\""""
        return self._answer_detail(
            turn, "faculty",
            value=lambda q: self._faculty_name(q["faculty"]),
        )

    def _answer_detail(
        self, turn: TurnContext, detail: str, value
    ) -> tuple[str, list, str | None]:
        """Lead with the one fact asked for, then give the full card.

        When the learner's words fit several programmes, the question may
        still have one answer: every Computer Science programme takes three
        years. Then we give that answer for all of them instead of asking
        "which one?" for nothing. Only when the answers differ do we ask.
        """
        qualification, candidates = find_qualification(turn.message)

        if qualification is None and not candidates and turn.target:
            qualification = find_by_code(turn.target)

        if qualification is None and not candidates:
            turn.trace.append(f"{detail}: no qualification named")
            return render("ask_entry_requirements", turn.language), [], None

        if qualification is None:
            values = {value(c) for c in candidates}

            if len(values) == 1:
                turn.trace.append(
                    f"{detail}: {len(candidates)} candidates, all the same answer"
                )
                reply = render(
                    f"detail_{detail}_shared", turn.language,
                    value=values.pop(), count=len(candidates),
                    names="\n".join(f"- {c['name']}" for c in candidates),
                )
                return reply, [], None

            options = " or ".join(c["name"] for c in candidates)
            return render("qualification_ambiguous", turn.language, options=options), [], None

        turn.trace.append(f"{detail}: answered for {qualification['code']}")
        lead = render(
            f"detail_{detail}", turn.language,
            name=qualification["name"], value=value(qualification),
        )
        card = self._qualification_card(qualification, turn)
        return f"{lead}\n\n{card}", [], qualification["code"]

    # -- lists of programmes ----------------------------------------------------

    def _handle_list_qualifications(
        self, turn: TurnContext
    ) -> tuple[str, list, None]:
        """"What programmes are in the faculty of education?", "What does the
        CSC department offer?", "Which courses need physical sciences?",
        "What can I get into with an APS of 28?"

        One intent for every kind of list, because the learner's wording
        says "list" and the entities say by what. Tried from the most exact
        evidence to the least.
        """
        message = turn.message
        data = load_qualifications()
        every = data.get("qualifications", [])
        says_faculty = _says_faculty(message)
        says_department = _says_department(message)

        departments = find_departments(message)
        faculties = find_faculties(message, loose=says_faculty)

        # Explicit wording decides between a faculty and a department, since
        # "faculty of science, agriculture and ENGINEERING" also contains the
        # name of the Engineering department.
        if says_faculty and faculties:
            departments = []
        elif says_department and departments:
            faculties = []

        if departments and not faculties:
            if len(departments) > 1:
                options = " or ".join(d["name"] for d in departments)
                return render("unit_ambiguous", turn.language, options=options), [], None

            unit = departments[0]
            rows = [q for q in every if q.get("department_code") == unit["code"]]
            turn.trace.append(f"list: department {unit['code']}, {len(rows)} programmes")
            return self._render_list(
                turn, "list_by_department", rows,
                department=_department_label(unit["name"]), code=unit["code"],
                faculty=self._faculty_name(unit.get("faculty", "")),
            ), [], None

        if faculties:
            if len(faculties) > 1:
                options = " or ".join(f["name"] for f in faculties)
                return render("unit_ambiguous", turn.language, options=options), [], None

            unit = faculties[0]
            rows = [q for q in every if q["faculty"] == unit["id"]]
            turn.trace.append(f"list: faculty {unit['id']}, {len(rows)} programmes")
            return self._render_list(
                turn, "list_by_faculty", rows, faculty=unit["name"],
            ), [], None

        if turn.mentioned:
            codes = None
            for subject in turn.mentioned:
                found = {q["code"] for q in qualifications_for_subject(subject)}
                codes = found if codes is None else codes & found

            rows = [q for q in every if q["code"] in (codes or set())]
            turn.trace.append(f"list: subjects {turn.mentioned}, {len(rows)} programmes")
            return self._render_list(
                turn, "list_by_subject", rows,
                subjects=" and ".join(turn.mentioned),
            ), [], None

        aps = find_aps_number(message)
        if aps is not None:
            return self._list_by_aps(turn, aps), [], None

        turn.trace.append("list: no faculty, department, subject or APS named")
        return render("list_what_by", turn.language), [], None

    def _list_by_aps(self, turn: TurnContext, aps: int) -> str:
        """Every programme whose minimum APS the learner's APS meets, in every
        faculty. Not capped: "what can I get into?" is only answered by the
        whole list. The subject requirements are not checked - we have an APS
        but no marks - and the reply says so."""
        every = self._all_qualifications()
        rows = _unique_by_name([q for q in every if q["min_aps"] <= aps])
        turn.trace.append(f"list: APS {aps} or lower, {len(rows)} programmes")

        if not rows:
            lowest = min((q["min_aps"] for q in every), default=0)
            return render("list_by_aps_none", turn.language, aps=aps, lowest=lowest)

        listing, faculty_count = _grouped_by_faculty(
            rows, lambda q: f"{q['name']} (APS {q['min_aps']})"
        )
        turn.complete_list = len(rows) > RECOMMENDATION_LIMIT

        heading = render(
            "list_by_aps", turn.language,
            aps=aps, count=len(rows), faculties=_count_faculties(faculty_count),
            faculty_count=faculty_count,
        )
        return f"{heading}\n\n{listing}"

    def _render_list(self, turn: TurnContext, key: str, rows: list, **values) -> str:
        """A heading, then one line per programme, with a cap so a faculty of
        fifty programmes does not become one enormous chat bubble."""
        rows = _unique_by_name(rows)

        if not rows:
            return render(f"{key}_none", turn.language, **values)

        shown = rows[:LIST_LIMIT]
        lines = [
            f"- {q['name']} (APS {q['min_aps']}, {_format_years(q.get('duration_years', '?'), turn.language)})"
            for q in shown
        ]
        reply = render(key, turn.language, count=len(rows), **values)
        reply = f"{reply}\n" + "\n".join(lines)

        if len(rows) > LIST_LIMIT:
            reply += "\n" + render(
                "list_more", turn.language, more=len(rows) - LIST_LIMIT
            )

        return reply

    def _all_qualifications(self) -> list[dict]:
        """Every qualification row, for listing the options."""
        return load_qualifications().get("qualifications", [])

    def _handle_fallback(self, turn: TurnContext) -> tuple[str, list, None]:
        """We did not understand. Ask the most useful question we can.

        If the language itself was unclear, asking which language they are
        writing in is more useful than listing what the chatbot can do,
        because a learner cannot act on a list they cannot read.
        """
        if not turn.language_confident and not turn.session.subjects:
            turn.trace.append(
                "fallback: language was unclear, asking the learner to choose"
            )
            return render("language_unclear", turn.language), [], None

        return render("fallback", turn.language), [], None

    # -- small internal helpers -------------------------------------------

    def _faculty_name(self, faculty_id: str) -> str:
        """Turn a faculty id like "science" into its full printed name.

        Returns the id unchanged if the data has no matching faculty, so a
        mismatch between a qualification and the faculty list shows up in
        the reply as an oddity instead of crashing the request.
        """
        for faculty in load_qualifications().get("faculties", []):
            if faculty["id"] == faculty_id:
                return faculty["name"]

        return faculty_id

    def _standing_against(
        self, qualification: dict, turn: TurnContext
    ) -> str | None:
        """Say whether this learner currently meets one qualification.

        Deliberately reuses recommend() instead of re-checking the APS and
        the subject levels here. Two copies of eligibility logic would
        eventually disagree with each other, and the copy in recommender.py
        is the one covered by tests.

        The wording comes from its own pair of templates rather than reusing
        the recommendation ones, because those start with the qualification
        name and it has already been printed directly above this line. Only
        the wording is separate - the verdict itself still has one source.
        """
        every = len(load_qualifications().get("qualifications", []))
        scored = recommend(
            turn.session.subjects, turn.session.interests, limit=every
        )

        for result in scored:
            if result.code != qualification["code"]:
                continue

            if result.eligible:
                return render(
                    "qualification_standing_eligible",
                    turn.language,
                    aps_required=result.aps_required,
                    aps_achieved=result.aps_achieved,
                )

            return render(
                "qualification_standing_not_eligible",
                turn.language,
                reasons="; ".join(result.reasons),
            )

        return None


# ===========================================================================
# Quick check - a whole conversation, end to end
# ===========================================================================

if __name__ == "__main__":
    service = ChatService()

    conversation = [
        "Hello",
        "What can I study?",
        "I got 72 for maths, 65 for physics, 68 for english and 58 for life sciences",
        "What can I study?",
        "What does nursing require?",
        "What faculties are there?",
        "izibalo 72 isingisi 65",
        "Ngicela ukwazi ukuthi ngingafunda yini ubunesi",
        "do you sell pizza",
        "thanks, bye",
    ]

    for message in conversation:
        result = service.handle_message(message, session_id="smoke-test")

        print("=" * 70)
        print(f"LEARNER:  {message}")
        print(
            f"LANGUAGE: {result.language} ({result.language_name}) "
            f"confident={result.language_confident}"
        )
        print(f"INTENT:   {result.intent} ({result.intent_confidence})")
        print(f"APS:      {result.aps}   SUBJECTS: {result.subjects}")
        print(f"BOT:      {result.reply}")
        print()
