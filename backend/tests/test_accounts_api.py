"""
test_accounts_api.py
====================
Tests for the account, marks, goal and progress endpoints.

Run with:  python -m pytest -v

The access-control tests in the last section are the ones that matter most.
Everything else in this project is a wrong answer at worst; a mistake there
shows one learner another learner's marks.
"""

import pytest
from fastapi.testclient import TestClient

from app import app

REPORT = {
    "mathematics": 62, "english": 70, "life sciences": 58,
    "physical sciences": 55, "geography": 60, "isizulu": 68,
    "life orientation": 74,
}

STRONG_REPORT = {
    "mathematics": 74, "english": 78, "life sciences": 71,
    "physical sciences": 69, "geography": 66, "isizulu": 80,
    "life orientation": 82,
}


@pytest.fixture
def client():
    """A test client with start-up run, so the database exists."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def signed_in(client):
    """A registered grade 11 learner. Returns (client, headers, learner)."""
    response = client.post("/auth/register", json={
        "email": "api@example.com",
        "first_name": "Sfundo",
        "surname": "Nxumalo",
        "grade": 11,
        "password": "Sfundo2026",
    })
    assert response.status_code == 201

    body = response.json()
    headers = {"Authorization": f"Bearer {body['token']}"}

    return client, headers, body["learner"]


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

def test_register_returns_a_learner_and_a_token(client):
    response = client.post("/auth/register", json={
        "email": "new@example.com", "first_name": "Ayanda", "surname": "Zulu",
        "grade": 10, "password": "Ayanda2026",
    })

    assert response.status_code == 201
    body = response.json()
    assert body["learner"]["first_name"] == "Ayanda"
    assert body["token"]
    assert body["expires_in_hours"] > 0


def test_register_never_returns_password_material(client):
    """The reason LearnerOut exists as a separate model."""
    response = client.post("/auth/register", json={
        "email": "nopw@example.com", "first_name": "A", "surname": "B",
        "grade": 11, "password": "Sfundo2026",
    })

    text = response.text
    assert "password_hash" not in text
    assert "password_salt" not in text
    assert "Sfundo2026" not in text


def test_grade_12_must_say_writing_or_completed(client):
    response = client.post("/auth/register", json={
        "email": "g12@example.com", "first_name": "A", "surname": "B",
        "grade": 12, "password": "Sfundo2026",
    })

    assert response.status_code == 422


def test_grade_12_completed_is_asked_for_results_next(client):
    response = client.post("/auth/register", json={
        "email": "done@example.com", "first_name": "A", "surname": "B",
        "grade": 12, "password": "Sfundo2026", "matric_status": "completed",
    })

    assert response.json()["next_step"] == "capture_results"


def test_a_new_learner_with_no_goal_is_asked_to_choose_one(client):
    response = client.post("/auth/register", json={
        "email": "goal@example.com", "first_name": "A", "surname": "B",
        "grade": 11, "password": "Sfundo2026",
    })

    assert response.json()["next_step"] == "choose_goal"


BAD_REGISTRATIONS = [
    ("bad email", {"email": "nope", "first_name": "A", "surname": "B",
                   "grade": 11, "password": "Sfundo2026"}),
    ("short password", {"email": "a@b.com", "first_name": "A", "surname": "B",
                        "grade": 11, "password": "abc1"}),
    ("grade 9", {"email": "a@b.com", "first_name": "A", "surname": "B",
                 "grade": 9, "password": "Sfundo2026"}),
    ("grade 13", {"email": "a@b.com", "first_name": "A", "surname": "B",
                  "grade": 13, "password": "Sfundo2026"}),
    ("empty first name", {"email": "a@b.com", "first_name": "", "surname": "B",
                          "grade": 11, "password": "Sfundo2026"}),
    ("no password", {"email": "a@b.com", "first_name": "A", "surname": "B",
                     "grade": 11}),
]


@pytest.mark.parametrize("label, payload", BAD_REGISTRATIONS)
def test_bad_registrations_are_rejected(client, label, payload):
    assert client.post("/auth/register", json=payload).status_code == 422


def test_duplicate_email_is_a_conflict(signed_in):
    client, _, _ = signed_in

    response = client.post("/auth/register", json={
        "email": "API@example.com", "first_name": "Someone", "surname": "Else",
        "grade": 10, "password": "Another2026",
    })

    assert response.status_code == 409


# ---------------------------------------------------------------------------
# Login and logout
# ---------------------------------------------------------------------------

def test_login_with_the_right_password(signed_in):
    client, _, _ = signed_in

    response = client.post("/auth/login", json={
        "email": "api@example.com", "password": "Sfundo2026",
    })

    assert response.status_code == 200
    assert response.json()["token"]


def test_login_is_case_insensitive_on_email(signed_in):
    client, _, _ = signed_in

    response = client.post("/auth/login", json={
        "email": "API@EXAMPLE.COM", "password": "Sfundo2026",
    })

    assert response.status_code == 200


def test_wrong_password_and_unknown_email_are_indistinguishable(signed_in):
    """A different message for each would tell an attacker which email
    addresses have accounts - the list they want before guessing passwords."""
    client, _, _ = signed_in

    wrong = client.post("/auth/login", json={
        "email": "api@example.com", "password": "WrongPassword1",
    })
    unknown = client.post("/auth/login", json={
        "email": "nobody@example.com", "password": "Sfundo2026",
    })

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["detail"] == unknown.json()["detail"]


def test_logout_invalidates_the_token(signed_in):
    client, headers, _ = signed_in

    assert client.post("/auth/logout", headers=headers).status_code == 200
    assert client.get("/me", headers=headers).status_code == 401


def test_me_returns_the_signed_in_learner(signed_in):
    client, headers, learner = signed_in

    assert client.get("/me", headers=headers).json()["id"] == learner["id"]


# ---------------------------------------------------------------------------
# Matric status and grade
# ---------------------------------------------------------------------------

def test_matric_status_can_be_set_after_registering(client):
    response = client.post("/auth/register", json={
        "email": "m@example.com", "first_name": "A", "surname": "B",
        "grade": 12, "password": "Sfundo2026", "matric_status": "writing",
    })
    headers = {"Authorization": f"Bearer {response.json()['token']}"}

    updated = client.patch("/me/matric-status",
                           json={"matric_status": "completed"}, headers=headers)

    assert updated.status_code == 200
    assert updated.json()["matric_status"] == "completed"


def test_matric_status_is_refused_below_grade_12(signed_in):
    client, headers, _ = signed_in

    response = client.patch("/me/matric-status",
                            json={"matric_status": "writing"}, headers=headers)

    assert response.status_code == 400


def test_moving_up_a_grade(signed_in):
    client, headers, _ = signed_in

    response = client.patch("/me/grade", json={"grade": 12}, headers=headers)

    assert response.status_code == 200
    assert response.json()["grade"] == 12


# ---------------------------------------------------------------------------
# Marks
# ---------------------------------------------------------------------------

def test_subjects_endpoint_lists_the_recognised_subjects(client):
    body = client.get("/subjects").json()

    assert "mathematics" in body["subjects"]
    assert "life orientation" in body["subjects"]


def test_saving_and_reading_marks(signed_in):
    client, headers, _ = signed_in

    saved = client.post("/me/marks", json={
        "grade": 11, "term": 1, "subjects": REPORT,
    }, headers=headers)

    assert saved.status_code == 201
    body = saved.json()
    assert body["aps"] > 0
    assert len(body["latest"]) == len(REPORT)
    assert body["periods"][0]["term"] == 1


def test_marks_come_back_with_their_aps_level(signed_in):
    client, headers, _ = signed_in

    client.post("/me/marks", json={
        "grade": 11, "term": 1, "subjects": {"mathematics": 72},
    }, headers=headers)

    marks = client.get("/me/marks", headers=headers).json()["marks"]

    assert marks[0]["level"] == 7


def test_resubmitting_a_report_corrects_it(signed_in):
    client, headers, _ = signed_in

    client.post("/me/marks", json={"grade": 11, "term": 1,
                                   "subjects": {"mathematics": 62}},
                headers=headers)
    body = client.post("/me/marks", json={"grade": 11, "term": 1,
                                          "subjects": {"mathematics": 71}},
                       headers=headers).json()

    assert body["latest"]["mathematics"] == 71
    assert len(body["marks"]) == 1


BAD_MARKS = [
    ("mark over 100", {"grade": 11, "term": 1, "subjects": {"mathematics": 120}}),
    ("negative mark", {"grade": 11, "term": 1, "subjects": {"mathematics": -5}}),
    ("no subjects", {"grade": 11, "term": 1, "subjects": {}}),
    ("term 9", {"grade": 11, "term": 9, "subjects": {"mathematics": 60}}),
    ("grade 9", {"grade": 9, "term": 1, "subjects": {"mathematics": 60}}),
]


@pytest.mark.parametrize("label, payload", BAD_MARKS)
def test_bad_marks_are_rejected(signed_in, label, payload):
    client, headers, _ = signed_in

    assert client.post("/me/marks", json=payload,
                       headers=headers).status_code == 422


def test_an_unknown_subject_is_rejected_not_silently_dropped(signed_in):
    """A silently missing subject produces a wrong APS, which is worse than
    an error message."""
    client, headers, _ = signed_in

    response = client.post("/me/marks", json={
        "grade": 11, "term": 1, "subjects": {"quantum basketweaving": 80},
    }, headers=headers)

    assert response.status_code == 422


def test_a_final_matric_result_uses_term_zero(signed_in):
    client, headers, _ = signed_in

    response = client.post("/me/marks", json={
        "grade": 12, "term": 0, "subjects": {"mathematics": 74},
    }, headers=headers)

    assert response.status_code == 201


def test_deleting_one_report(signed_in):
    client, headers, _ = signed_in

    client.post("/me/marks", json={"grade": 11, "term": 1, "subjects": REPORT},
                headers=headers)
    response = client.delete("/me/marks/11/1", headers=headers)

    assert response.status_code == 200
    assert response.json()["rows_removed"] == len(REPORT)


# ---------------------------------------------------------------------------
# Goals and progress
# ---------------------------------------------------------------------------

def test_setting_and_reading_a_goal(signed_in):
    client, headers, _ = signed_in

    assert client.put("/me/goal", json={"qualification_code": "BSC-NUR"},
                      headers=headers).status_code == 200
    assert client.get("/me/goal",
                      headers=headers).json()["qualification_code"] == "BSC-NUR"


def test_an_unknown_goal_is_a_404(signed_in):
    client, headers, _ = signed_in

    response = client.put("/me/goal",
                          json={"qualification_code": "BSC-WIZARDRY"},
                          headers=headers)

    assert response.status_code == 404


def test_progress_needs_a_goal_first(signed_in):
    client, headers, _ = signed_in

    client.post("/me/marks", json={"grade": 11, "term": 1, "subjects": REPORT},
                headers=headers)

    assert client.get("/me/progress", headers=headers).status_code == 409


def test_progress_needs_marks_first(signed_in):
    client, headers, _ = signed_in

    client.put("/me/goal", json={"qualification_code": "BSC-NUR"},
               headers=headers)

    assert client.get("/me/progress", headers=headers).status_code == 409


def test_progress_reports_the_gap_and_a_verdict(signed_in):
    client, headers, _ = signed_in

    client.put("/me/goal", json={"qualification_code": "BSC-NUR"},
               headers=headers)
    client.post("/me/marks", json={"grade": 11, "term": 1, "subjects": REPORT},
                headers=headers)

    body = client.get("/me/progress", headers=headers).json()

    assert body["qualification_code"] == "BSC-NUR"
    assert body["status"] in {"meets", "on_track", "needs_work", "off_track"}
    assert body["headline"].strip() != ""
    assert body["aps_required"] > 0


def test_progress_includes_a_trend_once_two_reports_exist(signed_in):
    client, headers, _ = signed_in

    client.put("/me/goal", json={"qualification_code": "BSC-NUR"},
               headers=headers)
    client.post("/me/marks", json={"grade": 11, "term": 1,
                                   "subjects": {k: v - 8 for k, v in REPORT.items()}},
                headers=headers)

    first = client.get("/me/progress", headers=headers).json()
    assert first["trend"]["comparable"] is False

    client.post("/me/marks", json={"grade": 11, "term": 2, "subjects": REPORT},
                headers=headers)

    second = client.get("/me/progress", headers=headers).json()
    assert second["trend"]["comparable"] is True
    assert second["trend"]["direction"] == "improving"


def test_a_strong_learner_meets_their_goal(signed_in):
    client, headers, _ = signed_in

    client.put("/me/goal", json={"qualification_code": "BSC-NUR"},
               headers=headers)
    client.post("/me/marks", json={"grade": 12, "term": 0,
                                   "subjects": STRONG_REPORT},
                headers=headers)

    assert client.get("/me/progress", headers=headers).json()["status"] == "meets"


def test_subject_advice_is_public(client):
    """A grade 10 learner deciding subjects should not have to register first
    for the one piece of advice that matters most to them."""
    response = client.get("/qualifications/BSC-NUR/subjects")

    assert response.status_code == 200
    body = response.json()
    assert body["required_percentages"]
    assert body["advice"]


def test_subject_advice_404s_for_an_unknown_code(client):
    assert client.get("/qualifications/BSC-WIZARDRY/subjects").status_code == 404


# ---------------------------------------------------------------------------
# Access control - the section that matters most
# ---------------------------------------------------------------------------

PROTECTED = [
    ("GET", "/me"),
    ("GET", "/me/marks"),
    ("POST", "/me/marks"),
    ("GET", "/me/goal"),
    ("PUT", "/me/goal"),
    ("GET", "/me/progress"),
    ("DELETE", "/me"),
    ("PATCH", "/me/grade"),
    ("PATCH", "/me/matric-status"),
]


@pytest.mark.parametrize("method, path", PROTECTED)
def test_every_personal_endpoint_needs_a_token(client, method, path):
    response = client.request(method, path, json={})

    assert response.status_code == 401


@pytest.mark.parametrize("method, path", PROTECTED)
def test_a_rubbish_token_is_refused(client, method, path):
    response = client.request(method, path, json={},
                              headers={"Authorization": "Bearer rubbish"})

    assert response.status_code == 401


def test_a_malformed_authorization_header_is_refused(client):
    for header in ["token123", "Basic abc", "Bearer", "Bearer "]:
        response = client.get("/me", headers={"Authorization": header})

        assert response.status_code == 401


def test_one_learner_cannot_see_anothers_marks(client):
    """The access control model: every route uses the learner id from the
    token, never one from the URL or the body, so there is nothing to tamper
    with."""
    first = client.post("/auth/register", json={
        "email": "first@example.com", "first_name": "First", "surname": "L",
        "grade": 11, "password": "Sfundo2026",
    }).json()
    second = client.post("/auth/register", json={
        "email": "second@example.com", "first_name": "Second", "surname": "L",
        "grade": 11, "password": "Another2026",
    }).json()

    first_headers = {"Authorization": f"Bearer {first['token']}"}
    second_headers = {"Authorization": f"Bearer {second['token']}"}

    client.post("/me/marks", json={"grade": 11, "term": 1, "subjects": REPORT},
                headers=first_headers)

    # The second learner sees nothing of the first learner's record.
    assert client.get("/me/marks", headers=second_headers).json()["latest"] == {}
    assert client.get("/me/marks", headers=first_headers).json()["latest"] != {}


def test_deleting_an_account_erases_the_marks_with_it(signed_in):
    client, headers, _ = signed_in

    client.post("/me/marks", json={"grade": 11, "term": 1, "subjects": REPORT},
                headers=headers)

    assert client.delete("/me", headers=headers).status_code == 200

    # The token dies with the account.
    assert client.get("/me/marks", headers=headers).status_code == 401

    # And signing in again is impossible, because the account is gone.
    assert client.post("/auth/login", json={
        "email": "api@example.com", "password": "Sfundo2026",
    }).status_code == 401
