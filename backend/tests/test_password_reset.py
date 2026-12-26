"""
test_password_reset.py
======================
Tests for the forgotten-password flow: code, verification, new password.

Run with:  python -m pytest -v

WHAT THESE TESTS ARE REALLY CHECKING
------------------------------------
Not "does the happy path work" - that is the easy half. The properties worth
asserting are the ones that make a six-digit code safe to email:

    * a code works once, and only once
    * a wrong guess is counted, and five of them kill the code
    * an expired code is refused
    * a reset token works once, and only once
    * changing the password ends every existing session
    * the endpoint never reveals whether an email address is registered

Each of those is a way the feature could be quietly broken while still
appearing to work.
"""

import pytest
from fastapi.testclient import TestClient

from config import OTP_MAX_ATTEMPTS
from db import repository
from app import app
from services import auth_service

EMAIL = "reset@example.com"
PASSWORD = "Sfundo2026"


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def learner():
    """A registered learner to reset the password of."""
    record, _ = auth_service.register(
        email=EMAIL, first_name="Sfundo", surname="Nxumalo",
        grade=11, password=PASSWORD,
    )
    return record


def request_code(learner) -> str:
    """Ask for a code and return it.

    start_password_reset hands the code back so the endpoint can echo it in
    development mode. Tests use the same route rather than reading the
    database, so they exercise the real path.
    """
    return auth_service.start_password_reset(learner["email"])


# ---------------------------------------------------------------------------
# Generating the code
# ---------------------------------------------------------------------------

def test_a_code_is_the_configured_length(learner):
    from config import OTP_LENGTH

    code = request_code(learner)

    assert len(code) == OTP_LENGTH
    assert code.isdigit()


def test_codes_are_not_predictable(learner):
    """Uses secrets, not random. A predictable generator would let somebody
    who saw a few codes work out the next one."""
    codes = {request_code(learner) for _ in range(30)}

    # 30 draws from a million should essentially never repeat. Allowing one
    # collision keeps this from failing once in a very long while for a reason
    # that is not a bug.
    assert len(codes) >= 29


def test_no_code_is_generated_for_an_unknown_address():
    assert auth_service.start_password_reset("nobody@example.com") is None


def test_the_code_is_not_stored_in_readable_form(learner):
    """A copy of the database must not be a set of working reset codes."""
    from db.database import connect

    code = request_code(learner)

    with connect() as connection:
        rows = connection.execute(
            "SELECT code_hash FROM password_reset_codes"
        ).fetchall()

    assert all(row["code_hash"] != code for row in rows)


def test_asking_again_retires_the_previous_code(learner):
    """Pressing "send another code" three times must not leave three working
    codes behind."""
    first = request_code(learner)
    request_code(learner)

    with pytest.raises(auth_service.ResetError):
        auth_service.verify_reset_code(EMAIL, first)


# ---------------------------------------------------------------------------
# Verifying the code
# ---------------------------------------------------------------------------

def test_the_right_code_returns_a_reset_token(learner):
    code = request_code(learner)
    token = auth_service.verify_reset_code(EMAIL, code)

    assert token


def test_a_code_can_only_be_used_once(learner):
    code = request_code(learner)
    auth_service.verify_reset_code(EMAIL, code)

    with pytest.raises(auth_service.ResetError):
        auth_service.verify_reset_code(EMAIL, code)


def test_a_wrong_code_is_refused(learner):
    request_code(learner)

    with pytest.raises(auth_service.ResetError) as caught:
        auth_service.verify_reset_code(EMAIL, "000000")

    assert caught.value.reason == "wrong_code"


def test_wrong_guesses_are_counted_and_kill_the_code(learner):
    """This attempt limit, not the length of the code, is what makes six
    digits safe. Without it a million guesses would get through."""
    code = request_code(learner)

    for _ in range(OTP_MAX_ATTEMPTS):
        with pytest.raises(auth_service.ResetError):
            auth_service.verify_reset_code(EMAIL, "000000")

    # Even the CORRECT code no longer works.
    with pytest.raises(auth_service.ResetError) as caught:
        auth_service.verify_reset_code(EMAIL, code)

    assert caught.value.reason in {"too_many_attempts", "no_code"}


def test_an_expired_code_is_refused(learner, monkeypatch):
    monkeypatch.setattr(repository, "expiry_iso",
                        lambda hours=0: "2020-01-01T00:00:00Z")

    code = request_code(learner)

    with pytest.raises(auth_service.ResetError) as caught:
        auth_service.verify_reset_code(EMAIL, code)

    assert caught.value.reason == "expired"


def test_verifying_for_an_unknown_email_looks_like_a_wrong_code():
    """Saying "no such account" here would leak which addresses exist."""
    with pytest.raises(auth_service.ResetError) as caught:
        auth_service.verify_reset_code("nobody@example.com", "123456")

    assert caught.value.reason == "wrong_code"


# ---------------------------------------------------------------------------
# Setting the new password
# ---------------------------------------------------------------------------

def test_the_password_actually_changes(learner):
    code = request_code(learner)
    token = auth_service.verify_reset_code(EMAIL, code)

    auth_service.finish_password_reset(token, "BrandNew2026")

    # The new one works...
    record, _ = auth_service.login(EMAIL, "BrandNew2026")
    assert record["id"] == learner["id"]


def test_the_old_password_stops_working(learner):
    code = request_code(learner)
    token = auth_service.verify_reset_code(EMAIL, code)
    auth_service.finish_password_reset(token, "BrandNew2026")

    with pytest.raises(auth_service.InvalidCredentialsError):
        auth_service.login(EMAIL, PASSWORD)


def test_a_reset_token_can_only_be_used_once(learner):
    code = request_code(learner)
    token = auth_service.verify_reset_code(EMAIL, code)

    auth_service.finish_password_reset(token, "BrandNew2026")

    with pytest.raises(auth_service.ResetError):
        auth_service.finish_password_reset(token, "Another2026")


def test_a_rubbish_reset_token_is_refused(learner):
    with pytest.raises(auth_service.ResetError):
        auth_service.finish_password_reset("not-a-real-token", "BrandNew2026")


def test_a_weak_new_password_is_refused(learner):
    code = request_code(learner)
    token = auth_service.verify_reset_code(EMAIL, code)

    with pytest.raises(auth_service.ValidationError):
        auth_service.finish_password_reset(token, "short")


def test_changing_the_password_signs_the_learner_out_everywhere(learner):
    """If somebody else had got into the account, the reset has to push them
    out. Otherwise it fixes nothing and the intruder keeps their token."""
    phone = repository.create_auth_session(learner["id"])
    laptop = repository.create_auth_session(learner["id"])

    code = request_code(learner)
    token = auth_service.verify_reset_code(EMAIL, code)
    auth_service.finish_password_reset(token, "BrandNew2026")

    assert repository.learner_for_token(phone) is None
    assert repository.learner_for_token(laptop) is None


def test_the_reset_does_not_touch_the_learners_marks(learner):
    repository.save_marks(learner["id"], grade=11, term=1,
                          subjects={"mathematics": 68, "english": 72})

    code = request_code(learner)
    token = auth_service.verify_reset_code(EMAIL, code)
    auth_service.finish_password_reset(token, "BrandNew2026")

    assert repository.latest_marks(learner["id"])["mathematics"] == 68


# ---------------------------------------------------------------------------
# The endpoints
# ---------------------------------------------------------------------------

def test_forgot_password_answers_identically_for_known_and_unknown(client, learner):
    """The whole reason this endpoint returns a vague message. A different
    answer would let anybody test a list of addresses and learn which ones
    are registered here."""
    known = client.post("/auth/forgot-password", json={"email": EMAIL})
    unknown = client.post("/auth/forgot-password",
                          json={"email": "nobody@example.com"})

    assert known.status_code == unknown.status_code == 200
    assert known.json()["message"] == unknown.json()["message"]


def test_the_code_is_not_in_the_response_by_default(client, learner):
    """OTP_ECHO_IN_RESPONSE is off unless somebody deliberately turns it on.
    With it on, anybody who knew an email address could reset that account."""
    body = client.post("/auth/forgot-password", json={"email": EMAIL}).json()

    assert body["dev_code"] is None


def test_a_malformed_email_is_rejected(client):
    response = client.post("/auth/forgot-password", json={"email": "not-an-email"})

    assert response.status_code == 422


def test_a_non_numeric_code_is_rejected(client, learner):
    response = client.post("/auth/verify-otp",
                           json={"email": EMAIL, "code": "abcdef"})

    assert response.status_code == 422


def test_spaces_in_a_pasted_code_are_tolerated(client, learner):
    """People paste "483 921" straight out of the email. Refusing that because
    of a space would be a pointless obstacle."""
    code = request_code(learner)
    spaced = " ".join(code)

    response = client.post("/auth/verify-otp",
                           json={"email": EMAIL, "code": spaced})

    assert response.status_code == 200


def test_the_whole_flow_over_http(client, learner):
    code = request_code(learner)

    verified = client.post("/auth/verify-otp",
                           json={"email": EMAIL, "code": code})
    assert verified.status_code == 200

    token = verified.json()["reset_token"]

    changed = client.post("/auth/reset-password",
                          json={"reset_token": token,
                                "new_password": "BrandNew2026"})
    assert changed.status_code == 200

    signed_in = client.post("/auth/login",
                            json={"email": EMAIL, "password": "BrandNew2026"})
    assert signed_in.status_code == 200
