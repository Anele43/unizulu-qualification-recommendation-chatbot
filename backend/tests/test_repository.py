"""
test_repository.py
==================
Tests for the database layer: learners, goals, marks, sessions, chat history.

Run with:  python -m pytest -v

Every test here runs against its own empty temporary database, created by the
autouse fixture in tests/conftest.py. The real db/unizulu.db is never
touched.
"""

import pytest

from db import repository
from db.database import table_names

SUBJECTS = {
    "mathematics": 62,
    "english": 70,
    "life sciences": 58,
    "physical sciences": 55,
    "life orientation": 74,
}


@pytest.fixture
def learner():
    """One registered learner to hang the other tests off."""
    return repository.create_learner(
        email="repo@example.com",
        first_name="Sfundo",
        surname="Nxumalo",
        grade=11,
        password="Sfundo2026",
    )


# ---------------------------------------------------------------------------
# The schema itself
# ---------------------------------------------------------------------------

def test_every_table_is_created():
    """Asserts the exact set, not just that the expected ones are present.

    An equality check means adding a table to schema.sql without adding it here
    fails this test - which is a prompt to update the ER diagram in the
    documentation at the same time, rather than letting the two drift apart.
    """
    assert set(table_names()) == {
        "learners",
        "learner_targets",
        "marks",
        "auth_sessions",
        "chat_messages",
        "password_reset_codes",
        "password_reset_tokens",
    }


def test_init_is_safe_to_run_twice():
    """Called on every start-up, so running it against an existing database
    must change nothing."""
    from db.database import init_database

    init_database()
    init_database()

    assert "learners" in table_names()


# ---------------------------------------------------------------------------
# Learners
# ---------------------------------------------------------------------------

def test_create_and_read_a_learner(learner):
    assert learner["id"] > 0
    assert learner["first_name"] == "Sfundo"
    assert learner["grade"] == 11

    assert repository.get_learner(learner["id"])["email"] == "repo@example.com"


def test_password_material_never_comes_back_from_the_ordinary_readers(learner):
    """The whole point of having a separate get_password_material function."""
    for record in (
        repository.get_learner(learner["id"]),
        repository.get_learner_by_email("repo@example.com"),
    ):
        assert "password_hash" not in record
        assert "password_salt" not in record


def test_password_material_is_available_to_the_one_function_that_needs_it(learner):
    material = repository.get_password_material("repo@example.com")

    assert material["password_hash"]
    assert material["password_salt"]


def test_the_plain_password_is_never_stored(learner):
    material = repository.get_password_material("repo@example.com")

    assert "Sfundo2026" not in material["password_hash"]
    assert "Sfundo2026" not in material["password_salt"]


def test_email_is_case_insensitive(learner):
    assert repository.get_learner_by_email("REPO@EXAMPLE.COM") is not None


def test_duplicate_email_is_refused(learner):
    with pytest.raises(repository.DuplicateEmailError):
        repository.create_learner(
            email="REPO@example.com", first_name="Someone", surname="Else",
            grade=10, password="Another2026",
        )


def test_matric_status_is_ignored_below_grade_12():
    """A value that cannot be true should not be stored at all."""
    junior = repository.create_learner(
        email="junior@example.com", first_name="A", surname="B",
        grade=10, password="Sfundo2026", matric_status="completed",
    )

    assert junior["matric_status"] is None


def test_matric_status_is_kept_for_grade_12():
    senior = repository.create_learner(
        email="senior@example.com", first_name="A", surname="B",
        grade=12, password="Sfundo2026", matric_status="writing",
    )

    assert senior["matric_status"] == "writing"


def test_moving_up_a_grade_clears_matric_status():
    senior = repository.create_learner(
        email="mover@example.com", first_name="A", surname="B",
        grade=12, password="Sfundo2026", matric_status="writing",
    )
    moved = repository.update_learner_grade(senior["id"], 11)

    assert moved["grade"] == 11
    assert moved["matric_status"] is None


# ---------------------------------------------------------------------------
# Deleting a learner must delete everything about them
# ---------------------------------------------------------------------------

def test_deleting_a_learner_erases_their_marks_goal_and_sessions(learner):
    """The cascade rules in schema.sql are what make "delete my account"
    verifiable. Without PRAGMA foreign_keys = ON they are decoration, so this
    test also proves the pragma is being set."""
    repository.set_target(learner["id"], "BSC-NUR")
    repository.save_marks(learner["id"], grade=11, term=1, subjects=SUBJECTS)
    token = repository.create_auth_session(learner["id"])
    repository.save_chat_message("s1", "learner", "hello",
                                 learner_id=learner["id"])

    repository.delete_learner(learner["id"])

    assert repository.get_learner(learner["id"]) is None
    assert repository.get_marks(learner["id"]) == []
    assert repository.get_target(learner["id"]) is None
    assert repository.learner_for_token(token) is None


# ---------------------------------------------------------------------------
# Goals
# ---------------------------------------------------------------------------

def test_set_and_read_a_goal(learner):
    repository.set_target(learner["id"], "BSC-NUR")

    assert repository.get_target(learner["id"]) == "BSC-NUR"


def test_goal_codes_are_case_insensitive(learner):
    repository.set_target(learner["id"], "bsc-nur")

    assert repository.get_target(learner["id"]) == "BSC-NUR"


def test_an_unknown_goal_is_refused(learner):
    with pytest.raises(repository.UnknownQualificationError):
        repository.set_target(learner["id"], "BSC-WIZARDRY")


def test_changing_a_goal_keeps_the_history(learner):
    """A learner changing their mind is worth recording, not overwriting."""
    repository.set_target(learner["id"], "BSC-NUR")
    repository.set_target(learner["id"], "BA-SW")

    assert repository.get_target(learner["id"]) == "BA-SW"

    history = repository.get_target_history(learner["id"])
    assert len(history) == 2
    assert {row["qualification_code"] for row in history} == {"BSC-NUR", "BA-SW"}
    assert sum(row["is_current"] for row in history) == 1


# ---------------------------------------------------------------------------
# Marks
# ---------------------------------------------------------------------------

def test_save_and_read_marks(learner):
    repository.save_marks(learner["id"], grade=11, term=1, subjects=SUBJECTS)
    stored = repository.get_marks(learner["id"])

    assert len(stored) == len(SUBJECTS)
    assert {row["subject"] for row in stored} == set(SUBJECTS)


def test_the_aps_level_is_derived_not_stored(learner):
    """The database holds only the percentage. One fact, one source - so
    correcting the APS scale corrects every historical record at once."""
    from db.database import connect

    repository.save_marks(learner["id"], grade=11, term=1,
                          subjects={"mathematics": 72})

    with connect() as connection:
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(marks)")
        }

    assert "level" not in columns

    # But it comes back on read.
    assert repository.get_marks(learner["id"])[0]["level"] == 7


def test_resubmitting_a_report_corrects_it_rather_than_duplicating(learner):
    repository.save_marks(learner["id"], grade=11, term=1,
                          subjects={"mathematics": 62})
    repository.save_marks(learner["id"], grade=11, term=1,
                          subjects={"mathematics": 71})

    stored = repository.get_marks(learner["id"], grade=11, term=1)

    assert len(stored) == 1
    assert stored[0]["percentage"] == 71


def test_an_unknown_subject_is_refused(learner):
    """Refused rather than dropped: a silently missing subject produces a
    wrong APS, which is worse than an error message."""
    with pytest.raises(repository.UnknownSubjectError):
        repository.save_marks(learner["id"], grade=11, term=1,
                              subjects={"quantum basketweaving": 80})


def test_latest_marks_prefers_the_later_term(learner):
    repository.save_marks(learner["id"], grade=11, term=1,
                          subjects={"mathematics": 50})
    repository.save_marks(learner["id"], grade=11, term=2,
                          subjects={"mathematics": 65})

    assert repository.latest_marks(learner["id"])["mathematics"] == 65


def test_latest_marks_prefers_the_later_grade(learner):
    repository.save_marks(learner["id"], grade=10, term=4,
                          subjects={"mathematics": 50})
    repository.save_marks(learner["id"], grade=11, term=1,
                          subjects={"mathematics": 60})

    assert repository.latest_marks(learner["id"])["mathematics"] == 60


def test_a_final_matric_result_beats_every_term(learner):
    """Term 0 is the final National Senior Certificate result, which is the
    outcome the terms were leading up to."""
    repository.save_marks(learner["id"], grade=12, term=4,
                          subjects={"mathematics": 60})
    repository.save_marks(learner["id"], grade=12, term=0,
                          subjects={"mathematics": 74})

    assert repository.latest_marks(learner["id"])["mathematics"] == 74


def test_switching_to_maths_literacy_replaces_mathematics(learner):
    """Regression: latest_marks unions subjects across reporting periods, so a
    learner who took Mathematics in term 2 and switched to Mathematical
    Literacy in term 3 appeared to be taking BOTH. That silently satisfied a
    Mathematics requirement they had stopped meeting - the exact mistake the
    subject-choice warning exists to catch."""
    repository.save_marks(learner["id"], grade=11, term=2,
                          subjects={"mathematics": 45, "english": 60})
    repository.save_marks(learner["id"], grade=11, term=3,
                          subjects={"mathematical literacy": 78, "english": 64})

    latest = repository.latest_marks(learner["id"])

    assert "mathematical literacy" in latest
    assert "mathematics" not in latest


def test_report_periods_are_listed_newest_first(learner):
    repository.save_marks(learner["id"], grade=11, term=1, subjects=SUBJECTS)
    repository.save_marks(learner["id"], grade=11, term=2, subjects=SUBJECTS)

    periods = repository.list_report_periods(learner["id"])

    assert [(p["grade"], p["term"]) for p in periods] == [(11, 2), (11, 1)]
    assert periods[0]["subject_count"] == len(SUBJECTS)


def test_deleting_one_report_leaves_the_others(learner):
    repository.save_marks(learner["id"], grade=11, term=1, subjects=SUBJECTS)
    repository.save_marks(learner["id"], grade=11, term=2, subjects=SUBJECTS)

    removed = repository.delete_marks(learner["id"], grade=11, term=1)

    assert removed == len(SUBJECTS)
    assert len(repository.list_report_periods(learner["id"])) == 1


def test_one_learners_marks_are_not_another_learners(learner):
    other = repository.create_learner(
        email="other@example.com", first_name="Other", surname="Learner",
        grade=11, password="Another2026",
    )
    repository.save_marks(learner["id"], grade=11, term=1, subjects=SUBJECTS)

    assert repository.get_marks(other["id"]) == []
    assert repository.latest_marks(other["id"]) == {}


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------

def test_a_token_identifies_its_learner(learner):
    token = repository.create_auth_session(learner["id"])

    assert repository.learner_for_token(token)["id"] == learner["id"]


def test_the_raw_token_is_never_stored(learner):
    """A copy of the database file must not be a set of working logins."""
    from db.database import connect

    token = repository.create_auth_session(learner["id"])

    with connect() as connection:
        rows = connection.execute("SELECT token_hash FROM auth_sessions").fetchall()

    assert all(row["token_hash"] != token for row in rows)


def test_rubbish_tokens_are_refused(learner):
    for candidate in ["", "rubbish", "a" * 100, None]:
        assert repository.learner_for_token(candidate) is None


def test_deleting_a_session_invalidates_the_token(learner):
    token = repository.create_auth_session(learner["id"])
    repository.delete_auth_session(token)

    assert repository.learner_for_token(token) is None


def test_an_expired_session_is_refused_and_cleaned_up(learner, monkeypatch):
    from core import security

    # Issue a token that expired an hour ago.
    monkeypatch.setattr(security, "expiry_iso", lambda hours=0: "2020-01-01T00:00:00Z")
    monkeypatch.setattr(repository, "expiry_iso", lambda hours=0: "2020-01-01T00:00:00Z")

    token = repository.create_auth_session(learner["id"])

    assert repository.learner_for_token(token) is None


def test_expired_sessions_can_be_swept(learner, monkeypatch):
    monkeypatch.setattr(repository, "expiry_iso", lambda hours=0: "2020-01-01T00:00:00Z")
    repository.create_auth_session(learner["id"])

    assert repository.delete_expired_sessions() == 1


def test_logging_out_one_device_leaves_the_other_signed_in(learner):
    phone = repository.create_auth_session(learner["id"])
    laptop = repository.create_auth_session(learner["id"])

    repository.delete_auth_session(phone)

    assert repository.learner_for_token(phone) is None
    assert repository.learner_for_token(laptop) is not None


# ---------------------------------------------------------------------------
# Chat history
# ---------------------------------------------------------------------------

def test_chat_history_reads_forwards(learner):
    for index in range(3):
        repository.save_chat_message("s1", "learner", f"message {index}",
                                     learner_id=learner["id"])

    history = repository.get_chat_history("s1")

    assert [row["message"] for row in history] == ["message 0", "message 1",
                                                   "message 2"]


def test_chat_history_is_limited(learner):
    for index in range(30):
        repository.save_chat_message("s1", "learner", f"m{index}")

    assert len(repository.get_chat_history("s1", limit=5)) == 5


def test_an_anonymous_conversation_can_be_saved():
    """Somebody can try the chatbot before registering, and that conversation
    is still worth keeping for the demonstration."""
    repository.save_chat_message("anon", "learner", "hello", learner_id=None)

    assert len(repository.get_chat_history("anon")) == 1
