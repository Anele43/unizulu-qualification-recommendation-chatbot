"""
test_chat_service.py
====================
Automated tests for the orchestrator - the module that runs all seven core
modules as one chatbot.

Run with:  python -m pytest -v

A NOTE ON WHAT THESE TESTS ASSERT
---------------------------------
response_generator.get_template() picks at random between several
phrasings of the same reply, on purpose, so that the chatbot does not
repeat itself word for word. That means these tests must NOT assert exact
reply strings for any key that has more than one phrasing. They assert
behaviour instead: which intent won, what was extracted, whether
recommendations came back. Where a reply IS checked, it is checked for a
distinctive fragment of a single-phrasing template.

Every test uses its own session_id. Sessions accumulate subjects, so
sharing one between tests would let an earlier test's marks change a later
test's answer.
"""

import pytest

from chatbot import (
    ChatService,
    find_interests,
    find_qualification,
)


@pytest.fixture
def service():
    """A fresh orchestrator with no remembered conversations."""
    return ChatService()


# A learner who comfortably qualifies for several qualifications, so tests
# about eligibility have something eligible to find.
STRONG_LEARNER = (
    "I got 78 for maths, 72 for physical sciences, 75 for english, "
    "70 for life sciences and 80 for life orientation"
)


# ---------------------------------------------------------------------------
# The simple intents
# ---------------------------------------------------------------------------

def test_greeting_is_recognised(service):
    result = service.handle_message("hello", session_id="t-greet")
    assert result.intent == "greeting"
    assert result.reply != ""


def test_how_to_apply_gives_the_application_answer(service):
    result = service.handle_message("how do I apply", session_id="t-apply")
    assert result.intent == "ask_how_to_apply"
    # First-year applications go through the Central Applications Office.
    assert "cao.ac.za" in result.reply


def test_faculties_are_listed_from_the_data_file(service):
    result = service.handle_message("what faculties are there", session_id="t-fac")
    assert result.intent == "ask_faculties"
    # Every faculty in qualifications.json must appear in the reply.
    assert "Faculty of Education" in result.reply
    assert "Faculty of Arts" in result.reply


def test_faculty_count_is_not_hardcoded_in_the_wording(service):
    """Regression: the ask_faculties template said "four faculties" in prose
    beside a list built from the data, so adding a fifth faculty to
    qualifications.json would have made the chatbot say "four" above five
    bullet points."""
    result = service.handle_message("list the faculties", session_id="t-fac2")
    assert "four" not in result.reply.lower()


# ---------------------------------------------------------------------------
# Recommendations
# ---------------------------------------------------------------------------

def test_recommendation_without_marks_asks_for_marks(service):
    result = service.handle_message("what can I study", session_id="t-nomarks")
    assert result.intent == "ask_recommendation"
    assert result.recommendations == []
    assert result.aps == 0
    assert "marks" in result.reply.lower()


def test_marks_produce_recommendations(service):
    result = service.handle_message(STRONG_LEARNER, session_id="t-marks")
    assert result.intent == "provide_subjects_and_marks"
    assert result.subjects["mathematics"] == 78
    assert result.aps > 0
    assert result.recommendations != []


def test_a_strong_learner_gets_at_least_one_eligible_result(service):
    result = service.handle_message(STRONG_LEARNER, session_id="t-eligible")
    assert any(r.eligible for r in result.recommendations)


def test_eligible_results_are_ranked_before_ineligible_ones(service):
    result = service.handle_message(STRONG_LEARNER, session_id="t-rank")
    eligibility = [r.eligible for r in result.recommendations]
    # Once False has appeared, no True may follow.
    assert eligibility == sorted(eligibility, reverse=True)


def test_ineligible_qualifications_are_returned_with_reasons(service):
    """The project's documented decision: a learner who is short of the APS
    is told so, rather than being shown an empty list."""
    result = service.handle_message(
        "maths 45, english 45", session_id="t-reasons"
    )
    ineligible = [r for r in result.recommendations if not r.eligible]
    assert ineligible != []
    assert all(r.reasons for r in ineligible)


def test_every_qualifying_programme_is_listed_across_faculties(service):
    """Regression: with a limit of five, a strong learner saw five programmes
    from one faculty and never heard about the rest they qualified for."""
    from core.recommender import recommend

    result = service.handle_message(STRONG_LEARNER, session_id="t-all")
    session = service.get_session("t-all")
    expected = {
        r.name for r in recommend(session.subjects, [], limit=1000) if r.eligible
    }

    assert {r.name for r in result.recommendations} == expected
    assert all(name in result.reply for name in expected)
    assert len({r.faculty for r in result.recommendations}) > 1


def test_the_full_list_is_grouped_by_faculty(service):
    result = service.handle_message(STRONG_LEARNER, session_id="t-group")
    headings = [line for line in result.reply.splitlines() if line.startswith("Faculty of")]
    assert len(headings) > 1


def test_a_duplicate_catalogue_entry_is_listed_once(service):
    result = service.handle_message(STRONG_LEARNER, session_id="t-dupe")
    names = [r.name for r in result.recommendations]
    assert len(names) == len(set(names))


def test_the_full_list_is_not_shortened_by_the_language_model(service, monkeypatch):
    """The model is told to keep replies short; a shortened list is a wrong
    answer, so a complete list must never be handed to it."""
    from services import llm_service

    monkeypatch.setattr(llm_service, "LLM_ENABLED", True)
    monkeypatch.setattr(llm_service, "ANTHROPIC_API_KEY", "fake")
    called = []
    monkeypatch.setattr(llm_service, "generate", lambda *a, **k: called.append(1) or "short")

    result = service.handle_message(STRONG_LEARNER, session_id="t-nollm")

    assert called == []
    assert result.used_llm is False


def test_no_eligible_programmes_shows_the_closest_with_reasons(service):
    from config import RECOMMENDATION_LIMIT

    result = service.handle_message("maths 45, english 45", session_id="t-closest")
    assert 0 < len(result.recommendations) <= RECOMMENDATION_LIMIT
    assert all(not r.eligible and r.reasons for r in result.recommendations)


def test_a_typed_aps_lists_programmes_in_every_faculty(service):
    result = service.handle_message("my aps is 30", session_id="t-myaps")
    headings = [line for line in result.reply.splitlines() if line.startswith("Faculty of")]
    assert len(headings) == 4
    assert "more" not in result.reply.splitlines()[-1]


# ---------------------------------------------------------------------------
# Conversation memory
# ---------------------------------------------------------------------------

def test_marks_are_remembered_for_later_questions(service):
    """The whole point of the session: give marks once, ask many questions."""
    service.handle_message(STRONG_LEARNER, session_id="t-memory")
    later = service.handle_message("what can I study", session_id="t-memory")

    assert later.recommendations != []
    assert later.subjects["mathematics"] == 78


def test_subjects_accumulate_across_messages(service):
    service.handle_message("maths 70", session_id="t-accumulate")
    second = service.handle_message("english 65", session_id="t-accumulate")

    assert second.subjects == {"mathematics": 70, "english": 65}


def test_a_later_mark_corrects_an_earlier_one(service):
    service.handle_message("maths 45", session_id="t-correct")
    second = service.handle_message("actually maths 75", session_id="t-correct")

    assert second.subjects["mathematics"] == 75


def test_sessions_do_not_leak_into_each_other(service):
    service.handle_message(STRONG_LEARNER, session_id="t-learner-a")
    other = service.handle_message("what can I study", session_id="t-learner-b")

    assert other.subjects == {}
    assert other.recommendations == []


def test_reset_session_forgets_everything(service):
    service.handle_message(STRONG_LEARNER, session_id="t-reset")
    service.reset_session("t-reset")
    after = service.handle_message("what can I study", session_id="t-reset")

    assert after.subjects == {}


# ---------------------------------------------------------------------------
# Entry requirements for a named qualification
# ---------------------------------------------------------------------------

def test_named_qualification_gets_its_requirements(service):
    result = service.handle_message(
        "what does nursing require", session_id="t-req"
    )
    assert result.intent == "ask_entry_requirements"
    assert result.qualification == "BSC-NUR"
    assert "Bachelor of Nursing Science" in result.reply
    assert "life sciences" in result.reply


def test_requirements_include_the_learners_standing_when_marks_are_known(service):
    service.handle_message("maths 45, english 45", session_id="t-standing")
    result = service.handle_message(
        "what does nursing require", session_id="t-standing"
    )
    assert "Where you stand" in result.reply


def test_requirements_do_not_repeat_the_qualification_name(service):
    """Regression: the "where you stand" block reused the recommendation
    templates, which begin with the qualification name. Printed directly
    below the requirements block, which also begins with the name, the reply
    said "Bachelor of Nursing Science" twice in a row."""
    service.handle_message("maths 45, english 45", session_id="t-norepeat")
    result = service.handle_message(
        "what does nursing require", session_id="t-norepeat"
    )
    assert result.reply.count("Bachelor of Nursing Science") == 1


def test_unnamed_qualification_asks_which_one(service):
    result = service.handle_message(
        "what are the entry requirements", session_id="t-which"
    )
    assert result.intent == "ask_entry_requirements"
    assert result.qualification is None
    assert "which qualification" in result.reply.lower()


# ---------------------------------------------------------------------------
# The five rescue rules
# ---------------------------------------------------------------------------

def test_rule_1_bare_marks_are_not_treated_as_gibberish(service):
    """Regression: "maths 72, english 65" matches no language profile and no
    corpus pattern, so the pipeline returned fallback - the chatbot said "I
    didn't understand" to a message it had understood completely."""
    result = service.handle_message("maths 72, english 65", session_id="t-rule1")

    assert result.intent == "provide_subjects_and_marks"
    assert result.subjects == {"mathematics": 72, "english": 65}
    assert result.recommendations != []


def test_rule_2_a_bare_qualification_name_is_answered(service):
    result = service.handle_message("nursing?", session_id="t-rule2")
    assert result.intent == "ask_entry_requirements"
    assert result.qualification == "BSC-NUR"


def test_rule_3_a_bare_interest_is_treated_as_a_request(service):
    result = service.handle_message(
        "I am interested in helping people", session_id="t-rule3"
    )
    assert result.intent == "ask_recommendation"
    assert "helping people" in result.interests


def test_rule_4_an_unplaceable_mark_is_reported_not_dropped(service):
    """Regression: a mark whose subject had no alias was silently discarded,
    so an APS was calculated from an incomplete set of subjects and
    presented as if it were complete."""
    result = service.handle_message(
        "I got 80 for dramatic arts", session_id="t-rule4"
    )
    assert "80" in result.reply
    assert result.subjects == {}


def test_rule_5_a_language_with_no_corpus_is_explained(service):
    """isiXhosa is detected correctly but has no corpus file, so the question
    cannot be classified. The learner must be told that, not given a generic
    English "I didn't understand"."""
    result = service.handle_message(
        "Ndicela ukwazi ukuba ndingafunda ntoni", session_id="t-rule5"
    )
    assert result.language == "xh"
    assert "isiXhosa" in result.reply


def test_an_isizulu_question_is_understood(service):
    """With the draft isiZulu section of intents.json in place, isiZulu questions are classified
    rather than falling back."""
    result = service.handle_message(
        "Ngicela ukwazi ukuthi ngingafunda yini ubunesi", session_id="t-zu-q"
    )
    assert result.language == "zu"
    assert result.intent != "fallback"


# ---------------------------------------------------------------------------
# Multilingual behaviour
# ---------------------------------------------------------------------------

def test_isizulu_marks_are_understood(service):
    """The extractor is language-agnostic while the classifier is not, so
    marks work in isiZulu even with no isiZulu corpus. This is the one
    multilingual path that fully works today."""
    result = service.handle_message("izibalo 72 isingisi 65", session_id="t-zu")

    assert result.language == "zu"
    assert result.subjects == {"mathematics": 72, "english": 65}
    assert result.recommendations != []


def test_partial_subject_recognition_warns_instead_of_guessing(service):
    """An isiZulu learner listing four subjects has only two recognised, so
    the APS is built from half their marks. Saying so is the difference
    between a limitation and a wrong answer."""
    result = service.handle_message(
        "izibalo 72 isingisi 65 ezemidlalo 70 umlando 61", session_id="t-partial"
    )
    assert "70" in result.reply
    assert "61" in result.reply


def test_language_override_is_obeyed(service):
    result = service.handle_message(
        "hello", session_id="t-override", language="zu"
    )
    assert result.language == "zu"
    assert result.language_confident is True


def test_unsupported_override_is_ignored_not_fatal(service):
    result = service.handle_message(
        "hello", session_id="t-badoverride", language="klingon"
    )
    assert result.language in {"en"}


def test_session_language_survives_an_unclear_message(service):
    """A learner who writes in isiZulu and then sends bare marks must not be
    switched to English half way through the conversation."""
    service.handle_message("Sawubona", session_id="t-sticky")
    later = service.handle_message("maths 70", session_id="t-sticky")

    assert later.language == "zu"


def test_english_question_is_not_detected_as_afrikaans(service):
    """Regression: "What does nursing require?" was detected as Afrikaans,
    because "does" contains the cue "oe" and "require" contains "ui". Two
    letter pairs outscored the English marker word "what", so an English
    question was answered as though it were Afrikaans."""
    result = service.handle_message(
        "What does nursing require?", session_id="t-afr"
    )
    assert result.language == "en"


def test_greeting_prefix_does_not_hijack_the_question(service):
    """Regression: "Hello, what are the entry requirements for nursing?" was
    classified as a greeting, because the one-word pattern "hello" scored a
    perfect token-set match against the whole sentence. Learners opening
    with a greeting is normal, so this broke a large share of real
    messages."""
    result = service.handle_message(
        "Hello, what are the entry requirements for nursing?",
        session_id="t-hijack",
    )
    assert result.intent == "ask_entry_requirements"


# ---------------------------------------------------------------------------
# The chatbot must never crash mid-demonstration
# ---------------------------------------------------------------------------

ROBUSTNESS_CASES = [
    "",
    "   ",
    "???!!!",
    "do you sell pizza",
    "0",
    "999999999",
    "a" * 500,
    "maths -5",
    "maths 150",
    "SELECT * FROM learners;",
    "<script>alert(1)</script>",
    "\n\n\t",
    "72",
    "maths",
]


@pytest.mark.parametrize("message", ROBUSTNESS_CASES)
def test_never_raises_and_always_replies(service, message):
    result = service.handle_message(message, session_id="t-robust")

    assert isinstance(result.reply, str)
    assert result.reply.strip() != ""
    assert result.language in {"en", "zu", "xh", "ss", "st", "af"}


def test_out_of_range_marks_do_not_crash_the_aps(service):
    """percentage_to_level clamps rather than raising, so a typo produces a
    poor recommendation instead of a failed request."""
    result = service.handle_message("maths 150, english 200", session_id="t-range")
    assert result.aps >= 0


# ---------------------------------------------------------------------------
# The trace, which the demonstration relies on
# ---------------------------------------------------------------------------

def test_trace_records_every_stage_in_order(service):
    result = service.handle_message(STRONG_LEARNER, session_id="t-trace")
    joined = " | ".join(result.trace)

    assert "language:" in joined
    assert "corpus:" in joined
    assert "intent:" in joined
    assert "entities:" in joined
    assert "recommend:" in joined


def test_trace_names_the_rescue_rule_that_fired(service):
    result = service.handle_message("maths 72, english 65", session_id="t-trace2")
    assert any("rule 1" in line for line in result.trace)


# ---------------------------------------------------------------------------
# The data-reading helpers
# ---------------------------------------------------------------------------

def test_find_qualification_matches_a_keyword():
    qualification, candidates = find_qualification("tell me about accounting")
    assert qualification is not None
    assert qualification["code"] == "BCOM-ACC"


def test_find_qualification_prefers_the_longer_phrase():
    """"social work" must beat the bare word "work", or a question about one
    qualification gets answered about another."""
    qualification, _ = find_qualification("I want to do social work")
    assert qualification["code"] == "BA-SW"


def test_find_qualification_returns_nothing_for_an_unrelated_message():
    qualification, candidates = find_qualification("do you sell pizza")
    assert qualification is None
    assert candidates == []


def test_find_qualification_reports_a_tie_rather_than_guessing():
    qualification, candidates = find_qualification("should I nurse or teach")
    assert qualification is None
    assert len(candidates) > 1


def test_ambiguous_qualification_asks_the_learner_which(service):
    result = service.handle_message(
        "should I nurse or teach", session_id="t-ambig"
    )
    assert result.qualification is None
    assert "mean" in result.reply.lower()


# ---------------------------------------------------------------------------
# Recognising a programme by its name
# ---------------------------------------------------------------------------
# The six Computer Science programmes share every keyword, so only the name
# can tell them apart.

@pytest.mark.parametrize("message, code", [
    ("computer science and mathematics", "Q-061"),
    ("b sc computer science with mathematics", "Q-061"),
    ("bsc comp sci and maths", "Q-061"),
    ("computor science and mathematcs", "Q-061"),
    ("cs with stats", "Q-063"),
    ("computer science with physics", "Q-062"),
    ("applied maths with computer science", "Q-039"),
    ("biochem and micro", "Q-049"),
])
def test_find_qualification_uses_both_parts_of_the_name(message, code):
    qualification, _ = find_qualification(message)
    assert qualification is not None
    assert qualification["code"] == code


def test_one_part_of_a_shared_name_still_asks_which():
    """"computer science" alone fits five programmes equally - ask."""
    qualification, candidates = find_qualification("computer science")
    assert qualification is None
    assert len(candidates) > 1
    assert all("Computer Science" in c["name"] for c in candidates)


def test_school_subjects_alone_do_not_name_a_programme():
    """"maths and science" is about the learner's subjects, not a request
    for B Sc Computer Science with Mathematics."""
    qualification, candidates = find_qualification(
        "what can I study with maths and science"
    )
    assert qualification is None
    assert candidates == []


def test_duplicate_catalogue_entries_are_offered_once():
    _, candidates = find_qualification("computer science")
    names = [c["name"] for c in candidates]
    assert len(names) == len(set(names))


def test_a_misspelt_requirements_question_is_answered(service):
    result = service.handle_message(
        "what are the requrements of b sc computer science and mathematics",
        session_id="t-typo-req",
    )
    assert result.intent == "ask_entry_requirements"
    assert result.qualification == "Q-061"
    assert "B Sc Computer Science with Mathematics as Major 2" in result.reply
    assert "28" in result.reply


# ---------------------------------------------------------------------------
# Every field of a programme: code, faculty, department, duration, subjects
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("message", ["tell me about Q-061", "q061", "Q 061 requirements"])
def test_a_programme_code_is_recognised(message):
    qualification, _ = find_qualification(message)
    assert qualification["code"] == "Q-061"


def test_the_card_shows_every_field(service):
    result = service.handle_message("requirements for Q-061", session_id="t-card")
    reply = result.reply
    assert "Q-061" in reply
    assert "Faculty of Science, Agriculture and Engineering" in reply
    assert "Computer Science (CSC)" in reply
    assert "3 years" in reply
    assert "28" in reply
    assert "NSC Degree endorsement" in reply


def test_duration_question_leads_with_the_duration(service):
    result = service.handle_message(
        "how long is computer science with mathematics", session_id="t-dur"
    )
    assert result.intent == "ask_duration"
    assert result.reply.startswith(
        "B Sc Computer Science with Mathematics as Major 2 takes 3 years"
    )


def test_a_shared_answer_is_given_instead_of_asking_which(service):
    """Every Computer Science programme takes three years, so "how long is
    computer science" has one answer even though the programme is unclear."""
    result = service.handle_message("how long is computer science", session_id="t-dur2")
    assert result.intent == "ask_duration"
    assert "3 years" in result.reply
    assert "mean" not in result.reply.lower()


def test_faculty_question_names_the_faculty(service):
    result = service.handle_message("which faculty is social work in", session_id="t-fof")
    assert result.intent == "ask_faculty_of"
    assert result.reply.startswith(
        "B Social Work is in the Faculty of Humanities and Social Sciences"
    )


def test_department_question_names_the_department(service):
    result = service.handle_message(
        "which department offers b com accounting", session_id="t-dof"
    )
    assert result.intent == "ask_department_of"
    assert "Accounting and Auditing (DAA)" in result.reply.splitlines()[0]
    # "Department of Accounting and Auditing department" would read badly.
    assert "Department of" not in result.reply.splitlines()[0]


@pytest.mark.parametrize("message, expected", [
    ("what programmes are in CSC", "Computer Science department"),
    ("what does the computer science department offer", "Computer Science department"),
    ("what programmes are in the faculty of education", "Faculty of Education offers 3"),
    ("what courses are in the faculty of science",
     "Faculty of Science, Agriculture and Engineering offers"),
    ("courses in FHSS", "Faculty of Humanities and Social Sciences offers"),
])
def test_programmes_are_listed_by_faculty_or_department(service, message, expected):
    result = service.handle_message(message, session_id=f"t-list-{message}")
    assert result.intent == "list_qualifications"
    assert expected in result.reply


def test_programmes_are_listed_by_required_subject(service):
    result = service.handle_message(
        "which courses require maths and life sciences", session_id="t-subj"
    )
    assert "require mathematics and life sciences" in result.reply
    assert "B Nursing Science" in result.reply


def test_programmes_are_listed_by_aps(service):
    """"28" is an APS here, not a mark with no subject."""
    result = service.handle_message(
        "which courses need an aps of 24", session_id="t-aps"
    )
    assert result.intent == "list_qualifications"
    assert "APS of 24" in result.reply
    assert "couldn't work out which subject" not in result.reply


def test_an_aps_with_no_marks_lists_what_it_reaches(service):
    result = service.handle_message(
        "what can i study with an aps of 26", session_id="t-aps2"
    )
    assert "APS of 26" in result.reply


def test_what_can_i_study_still_asks_for_marks(service):
    """Regression: a long list pattern must not swallow the short question."""
    result = service.handle_message("what can I study", session_id="t-wcis")
    assert result.intent == "ask_recommendation"


def test_long_lists_are_capped(service):
    result = service.handle_message(
        "what programmes are in the faculty of science agriculture and engineering",
        session_id="t-cap",
    )
    assert "more" in result.reply.splitlines()[-1]


def test_a_lowercase_word_is_not_read_as_a_department_code():
    """"law" is a word; only "LAW" in capitals is the department code."""
    from chatbot import _code_in

    assert _code_in("LAW", "I want to study LAW")
    assert not _code_in("LAW", "what is law")


def test_an_anonymous_goal_is_remembered_for_the_conversation(service):
    """The website has no accounts, so "I want to study nursing" followed by
    "am I on track?" must work from the conversation alone."""
    service.handle_message("I want to study nursing", session_id="t-anon-goal")
    service.handle_message("maths 70, english 72, life sciences 68", session_id="t-anon-goal")
    result = service.handle_message("am I on track?", session_id="t-anon-goal")

    assert result.intent == "ask_progress"
    assert "B Nursing Science" in result.reply


def test_find_interests_uses_the_vocabulary_from_the_data():
    assert "helping people" in find_interests("I enjoy helping people")
    assert find_interests("I enjoy quantum basketweaving") == []


def test_interests_change_the_ranking(service):
    """The recommender's 15-mark interest component needs an input source;
    find_interests is that source, so a stated interest must move results."""
    without = service.handle_message(STRONG_LEARNER, session_id="t-int-a")
    ranking_without = [r.code for r in without.recommendations]

    service.handle_message(STRONG_LEARNER, session_id="t-int-b")
    service.handle_message("I like helping people", session_id="t-int-b")
    with_interest = service.handle_message(
        "what can I study", session_id="t-int-b"
    )
    ranking_with = [r.code for r in with_interest.recommendations]

    assert ranking_without != ranking_with


# ---------------------------------------------------------------------------
# Claude as the backup intent classifier
# ---------------------------------------------------------------------------

def _claude_on(monkeypatch, answer):
    """Switch Claude on with a fake classifier that records every call."""
    from services import llm_service

    monkeypatch.setattr(llm_service, "LLM_ENABLED", True)
    monkeypatch.setattr(llm_service, "ANTHROPIC_API_KEY", "fake")
    # Rewording is not what these tests are about, so it always "fails".
    monkeypatch.setattr(llm_service, "generate", lambda *a, **k: None)

    calls = []

    def fake_classify(message):
        calls.append(message)
        return answer

    monkeypatch.setattr(llm_service, "classify_intent", fake_classify)
    return calls


def test_claude_is_not_asked_when_the_python_classifier_understood(service, monkeypatch):
    """Our own classifier is free and instant, so it always goes first."""
    calls = _claude_on(monkeypatch, "ask_how_to_apply")

    result = service.handle_message("hello", session_id="t-backup-1")

    assert result.intent == "greeting"
    assert calls == []


def test_claude_is_not_asked_when_a_rescue_rule_understood(service, monkeypatch):
    """Rule 1 (marks were given) beats asking Claude."""
    calls = _claude_on(monkeypatch, "greeting")

    result = service.handle_message("maths 72, english 65", session_id="t-backup-2")

    assert result.intent == "provide_subjects_and_marks"
    assert calls == []


def test_claude_classifies_what_every_python_rule_gave_up_on(service, monkeypatch):
    calls = _claude_on(monkeypatch, "ask_how_to_apply")

    result = service.handle_message("do you sell pizza", session_id="t-backup-3")

    assert calls == ["do you sell pizza"]
    assert result.intent == "ask_how_to_apply"
    assert any("Claude classified it as ask_how_to_apply" in t for t in result.trace)


def test_when_claude_cannot_classify_it_the_answer_is_fallback(service, monkeypatch):
    _claude_on(monkeypatch, None)

    result = service.handle_message("do you sell pizza", session_id="t-backup-4")

    assert result.intent == "fallback"
    assert any("could not classify it either" in t for t in result.trace)


def test_an_intent_with_no_handler_is_never_routed(service, monkeypatch):
    """Belt and braces: even if Claude's answer got past llm_service's own
    check, the chatbot only routes to intents it has a handler for."""
    _claude_on(monkeypatch, "order_pizza")

    result = service.handle_message("do you sell pizza", session_id="t-backup-5")

    assert result.intent == "fallback"


def test_with_claude_off_the_backup_is_skipped_and_says_why(service):
    """conftest.py switches Claude off for every test - the no-key path."""
    result = service.handle_message("do you sell pizza", session_id="t-backup-6")

    assert result.intent == "fallback"
    assert any("intent backup: skipped" in t for t in result.trace)
