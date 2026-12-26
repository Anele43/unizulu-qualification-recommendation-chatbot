"""
test_chat_with_account.py
=========================
Tests for the chatbot once a learner is signed in.

Run with:  python -m pytest -v

tests/test_chat_service.py covers the anonymous chatbot. This file covers what
changes when the chatbot knows who it is talking to: it loads their saved marks
without being told, it remembers what they are aiming at, and it answers "am I
on track?" against that goal.
"""

import pytest

from db import repository
from chatbot import ChatService

REPORT = {
    "mathematics": 62, "english": 70, "life sciences": 58,
    "physical sciences": 55, "geography": 60, "isizulu": 68,
    "life orientation": 74,
}


@pytest.fixture
def service():
    return ChatService()


@pytest.fixture
def learner():
    """A grade 11 learner with a goal and one captured report."""
    record = repository.create_learner(
        email="chat@example.com", first_name="Sfundo", surname="Nxumalo",
        grade=11, password="Sfundo2026",
    )
    repository.set_target(record["id"], "BSC-NUR")
    repository.save_marks(record["id"], grade=11, term=1, subjects=REPORT)

    return record


@pytest.fixture
def grade_ten():
    """A grade 10 learner with no marks and no goal yet."""
    return repository.create_learner(
        email="ten@example.com", first_name="Ayanda", surname="Zulu",
        grade=10, password="Ayanda2026",
    )


# ---------------------------------------------------------------------------
# The chatbot already knows their marks
# ---------------------------------------------------------------------------

def test_saved_marks_are_loaded_without_being_asked_for(service, learner):
    """The whole point of having accounts: a matric learner who entered their
    results does not have to type them into the chat again."""
    result = service.handle_message(
        "what can i study", session_id="s1", learner=learner
    )

    assert result.subjects["mathematics"] == 62
    assert result.aps > 0
    assert result.recommendations != []


def test_the_saved_goal_is_reported_on_every_turn(service, learner):
    result = service.handle_message("hello", session_id="s2", learner=learner)

    assert result.target == "BSC-NUR"
    assert result.learner_id == learner["id"]


def test_progress_is_reported_alongside_every_reply(service, learner):
    """So the interface can keep a progress badge on screen without asking a
    second time."""
    result = service.handle_message("hello", session_id="s3", learner=learner)

    assert result.progress is not None
    assert result.progress["qualification_code"] == "BSC-NUR"
    assert result.progress["status"] in {
        "meets", "on_track", "needs_work", "off_track",
    }


def test_an_anonymous_chat_has_no_learner_or_goal(service):
    result = service.handle_message("what can i study", session_id="s4")

    assert result.learner_id is None
    assert result.target is None
    assert result.progress is None
    assert result.subjects == {}


def test_marks_typed_in_chat_win_over_saved_marks_for_this_turn(service, learner):
    """A learner correcting themselves mid-conversation should be believed, but
    only within the conversation - the database is only changed by the report
    form, which carries a grade and a term."""
    result = service.handle_message(
        "actually maths was 80", session_id="s5", learner=learner
    )

    assert result.subjects["mathematics"] == 80
    assert repository.latest_marks(learner["id"])["mathematics"] == 62


# ---------------------------------------------------------------------------
# "Am I on track?"
# ---------------------------------------------------------------------------

def test_am_i_on_track_uses_the_saved_goal(service, learner):
    result = service.handle_message(
        "am i on track", session_id="s6", learner=learner
    )

    assert result.intent == "ask_progress"
    assert result.qualification == "BSC-NUR"
    assert "Nursing" in result.reply


def test_progress_without_a_goal_asks_for_one(service, grade_ten):
    result = service.handle_message(
        "am i on track", session_id="s7", learner=grade_ten
    )

    assert result.intent == "ask_progress"
    assert "aiming for" in result.reply.lower()


def test_progress_with_a_goal_but_no_marks_asks_for_a_report(service, grade_ten):
    repository.set_target(grade_ten["id"], "BSC-NUR")

    result = service.handle_message(
        "am i on track", session_id="s8", learner=grade_ten
    )

    assert result.action == "collect_report"
    assert result.action_data["grade"] == 10


def test_asking_about_a_named_qualification_overrides_the_saved_goal(service, learner):
    result = service.handle_message(
        "am i on track for social work", session_id="s9", learner=learner
    )

    assert result.qualification == "BA-SW"


# ---------------------------------------------------------------------------
# Naming a goal in conversation
# ---------------------------------------------------------------------------

def test_stating_a_goal_saves_it(service, grade_ten):
    result = service.handle_message(
        "i want to study nursing", session_id="s10", learner=grade_ten
    )

    assert result.intent == "state_career_goal"
    assert repository.get_target(grade_ten["id"]) == "BSC-NUR"


def test_stating_a_goal_in_grade_10_gives_subject_advice(service, grade_ten):
    """Grade 10 is subject-choice year, so that is the useful answer."""
    result = service.handle_message(
        "i want to study nursing", session_id="s11", learner=grade_ten
    )

    assert "life sciences" in result.reply.lower()
    assert "%" in result.reply


def test_stating_a_goal_when_marks_exist_reports_where_they_stand(service, learner):
    result = service.handle_message(
        "i want to study social work", session_id="s12", learner=learner
    )

    assert repository.get_target(learner["id"]) == "BA-SW"
    # The reply carries the progress verdict, not just an acknowledgement.
    assert result.progress is not None
    assert result.progress["headline"].split(".")[0] in result.reply


def test_an_anonymous_visitor_can_state_a_goal_without_it_being_saved(service):
    result = service.handle_message("i want to study nursing", session_id="s13")

    assert result.qualification == "BSC-NUR"
    assert result.reply.strip() != ""


def test_a_goal_we_cannot_identify_lists_the_options(service, grade_ten):
    result = service.handle_message(
        "i want to study something interesting", session_id="s14",
        learner=grade_ten,
    )

    assert "Nursing" in result.reply or "which" in result.reply.lower()


# ---------------------------------------------------------------------------
# Subject advice
# ---------------------------------------------------------------------------

def test_subject_advice_is_given_in_percentages(service, grade_ten):
    result = service.handle_message(
        "which subjects should i take for nursing", session_id="s15",
        learner=grade_ten,
    )

    assert result.intent == "ask_subject_advice"
    assert "%" in result.reply


def test_subject_advice_falls_back_to_the_saved_goal(service, grade_ten):
    repository.set_target(grade_ten["id"], "BSC-CS")

    result = service.handle_message(
        "which subjects should i take", session_id="s16", learner=grade_ten
    )

    assert result.qualification == "BSC-CS"


def test_subject_advice_with_no_goal_asks_for_one(service, grade_ten):
    result = service.handle_message(
        "which subjects should i take", session_id="s17", learner=grade_ten
    )

    assert "aiming for" in result.reply.lower()


def test_the_maths_literacy_warning_reaches_the_learner(service):
    """The most consequential subject choice in the school system. If the
    chatbot stays quiet about it, the advice is worse than useless."""
    record = repository.create_learner(
        email="mathslit@example.com", first_name="Lindiwe", surname="K",
        grade=11, password="Lindiwe2026",
    )
    repository.save_marks(record["id"], grade=11, term=1, subjects={
        "mathematical literacy": 78, "english": 70, "life sciences": 65,
    })

    result = service.handle_message(
        "am i on track for nursing", session_id="s18", learner=record
    )

    assert "mathematical literacy" in result.reply.lower()
    assert "not accepted" in result.reply.lower()


# ---------------------------------------------------------------------------
# The language model is optional
# ---------------------------------------------------------------------------

def test_replies_work_with_the_model_switched_off(service, learner):
    """conftest.py switches the LLM off for every test, so this whole suite is
    proof that the chatbot is complete without it."""
    result = service.handle_message(
        "am i on track", session_id="s19", learner=learner
    )

    assert result.used_llm is False
    assert result.reply.strip() != ""


def test_the_trace_says_why_the_model_was_skipped(service, learner):
    result = service.handle_message("hello", session_id="s20", learner=learner)

    assert any("llm: skipped" in line for line in result.trace)


def test_the_trace_records_loading_the_learners_marks(service, learner):
    result = service.handle_message("hello", session_id="s21", learner=learner)

    assert any("learner: loaded" in line for line in result.trace)


# ---------------------------------------------------------------------------
# Robustness with an account attached
# ---------------------------------------------------------------------------

ROBUSTNESS = ["", "   ", "???", "do you sell pizza", "a" * 400, "0"]


@pytest.mark.parametrize("message", ROBUSTNESS)
def test_never_crashes_for_a_signed_in_learner(service, learner, message):
    result = service.handle_message(message, session_id="s22", learner=learner)

    assert isinstance(result.reply, str)
    assert result.reply.strip() != ""


def test_a_learner_whose_account_was_deleted_mid_conversation(service, learner):
    """The token check happens before this point in the real API, but the
    orchestrator must not crash if a learner row disappears underneath it."""
    repository.delete_learner(learner["id"])

    result = service.handle_message(
        "am i on track", session_id="s23", learner=learner
    )

    assert result.reply.strip() != ""
