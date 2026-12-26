"""
test_security.py
================
Tests for password hashing, session tokens and timestamps.

Run with:  python -m pytest -v

These are the tests that matter most if the system is ever put in front of
real learners, because everything else in the project is a wrong answer at
worst, while a mistake here exposes people's accounts.
"""

import pytest

from core.security import (
    expiry_iso,
    hash_password,
    hash_token,
    is_expired,
    new_session_token,
    normalise_email,
    now_iso,
    validate_password,
    verify_password,
)


# ---------------------------------------------------------------------------
# Password rules
# ---------------------------------------------------------------------------

ACCEPTABLE = ["Sfundo2026", "unizulu99", "aB3defgh", "mylongpassword7"]

REJECTED = [
    ("", "empty"),
    ("abc1", "too short"),
    ("abcdefgh", "no digit"),
    ("12345678", "no letter"),
    ("password", "common"),
    ("password1", "common"),
]


@pytest.mark.parametrize("password", ACCEPTABLE)
def test_good_passwords_are_accepted(password):
    assert validate_password(password) == []


@pytest.mark.parametrize("password, why", REJECTED)
def test_bad_passwords_are_rejected(password, why):
    assert validate_password(password) != [], f"should have been rejected: {why}"


def test_all_problems_are_reported_at_once():
    """A form that reports one error at a time is a form people abandon."""
    problems = validate_password("abc")

    assert len(problems) >= 2


def test_minimum_length_is_eight():
    """The project requirement: at least 8 characters."""
    assert validate_password("aB3defg") != []     # 7
    assert validate_password("aB3defgh") == []    # 8


# ---------------------------------------------------------------------------
# Hashing
# ---------------------------------------------------------------------------

def test_hash_does_not_contain_the_password():
    digest, salt = hash_password("Sfundo2026")

    assert "Sfundo2026" not in digest
    assert "Sfundo2026" not in salt
    assert "sfundo2026" not in digest.lower()


def test_correct_password_verifies():
    digest, salt = hash_password("Sfundo2026")

    assert verify_password("Sfundo2026", digest, salt) is True


def test_wrong_password_is_rejected():
    digest, salt = hash_password("Sfundo2026")

    assert verify_password("Sfundo2027", digest, salt) is False
    assert verify_password("", digest, salt) is False
    assert verify_password("sfundo2026", digest, salt) is False   # case matters


def test_the_same_password_hashes_differently_every_time():
    """This is what the random salt is for.

    Without a salt, two learners who chose the same password would have
    identical rows, so cracking one would crack both - and an attacker could
    precompute a table once and reuse it against every database.
    """
    first_hash, first_salt = hash_password("Sfundo2026")
    second_hash, second_salt = hash_password("Sfundo2026")

    assert first_hash != second_hash
    assert first_salt != second_salt


def test_a_hash_cannot_be_verified_with_the_wrong_salt():
    digest, _ = hash_password("Sfundo2026")
    _, other_salt = hash_password("Sfundo2026")

    assert verify_password("Sfundo2026", digest, other_salt) is False


def test_corrupt_salt_denies_access_rather_than_crashing():
    """Failing closed is the right default: a bad row locks somebody out
    rather than letting anybody in."""
    digest, _ = hash_password("Sfundo2026")

    assert verify_password("Sfundo2026", digest, "not-hex") is False


# ---------------------------------------------------------------------------
# Session tokens
# ---------------------------------------------------------------------------

def test_tokens_are_long_and_unique():
    tokens = {new_session_token() for _ in range(200)}

    assert len(tokens) == 200
    assert all(len(token) >= 32 for token in tokens)


def test_token_hash_is_stable_and_hides_the_token():
    token = new_session_token()

    assert hash_token(token) == hash_token(token)
    assert token not in hash_token(token)


def test_different_tokens_hash_differently():
    assert hash_token("aaa") != hash_token("bbb")


# ---------------------------------------------------------------------------
# Email
# ---------------------------------------------------------------------------

def test_email_is_normalised_so_one_person_is_one_account():
    assert normalise_email("  SFUNDO@Example.COM ") == "sfundo@example.com"


# ---------------------------------------------------------------------------
# Timestamps
# ---------------------------------------------------------------------------

def test_timestamps_are_iso_utc():
    stamp = now_iso()

    assert stamp.endswith("Z")
    assert len(stamp) == 20
    assert stamp[4] == "-" and stamp[10] == "T"


def test_iso_timestamps_sort_chronologically():
    """The reason for the format: string comparison is date comparison, which
    is what lets SQL find expired sessions with a plain <= comparison."""
    assert "2026-09-16T01:00:00Z" < "2026-09-16T02:00:00Z"
    assert "2026-09-09T23:00:00Z" < "2026-09-16T01:00:00Z"


def test_past_timestamps_are_expired():
    assert is_expired("2020-01-01T00:00:00Z") is True


def test_future_timestamps_are_not_expired():
    assert is_expired(expiry_iso(hours=5)) is False


def test_unparseable_expiry_counts_as_expired():
    """Fail closed. A corrupt row must not create a session that never ends."""
    assert is_expired("not a date") is True
    assert is_expired("") is True
    assert is_expired(None) is True
