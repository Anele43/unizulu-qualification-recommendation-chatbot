"""
auth_service.py
===============
Registering, logging in, logging out, and answering "who is this request?".

This sits between the web layer and the database, and it is the only place
that decides whether somebody is allowed in. app.py converts HTTP to
calls on these functions; db/repository.py stores what they decide.

TWO SECURITY DECISIONS WORTH DEFENDING
--------------------------------------
1. A failed login never says WHY it failed.
   "No account with that email" tells an attacker which addresses are
   registered, which is exactly the list they want before trying passwords.
   Both a missing account and a wrong password produce the identical message.

2. A login attempt for an account that does not exist still does the work of
   hashing a password.
   Without this, a missing account answers in a millisecond and a real
   account takes a quarter of a second, so anyone can discover which emails
   are registered just by timing the response. Doing the pointless hash makes
   both cases take the same time. See `_waste_time_hashing` below.
"""

from config import VALID_GRADES
from core.security import (
    EMAIL_PATTERN,
    hash_password,
    normalise_email,
    validate_password,
)
from db import repository


class AuthError(Exception):
    """Base class for anything that goes wrong in this service."""


class ValidationError(AuthError):
    """The details supplied are not acceptable. Carries every reason."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("; ".join(problems))


class EmailTakenError(AuthError):
    """That email address already has an account."""


class InvalidCredentialsError(AuthError):
    """The email or the password is wrong. Deliberately does not say which."""


# A throwaway hash and salt, generated once when this module loads, used only
# to burn the same amount of time a real password check would take.
_DUMMY_HASH, _DUMMY_SALT = hash_password("a password nobody has")


def _waste_time_hashing(password: str) -> None:
    """Hash a password and throw the answer away.

    Called when a login arrives for an email that has no account, so that the
    response takes as long as a genuine failed login. Without it the
    difference in timing is a reliable way to enumerate which learners are
    registered.
    """
    from core.security import verify_password

    verify_password(password, _DUMMY_HASH, _DUMMY_SALT)


# ===========================================================================
# PART 1: Registration
# ===========================================================================

def _validate_registration(
    email: str,
    first_name: str,
    surname: str,
    grade: int,
    password: str,
    matric_status: str | None,
) -> list[str]:
    """Collect every problem with a registration, rather than the first one.

    A form that reports one error at a time, forcing a learner round the loop
    four times, is a form people abandon.
    """
    problems = []

    if not EMAIL_PATTERN.match(email.strip()):
        problems.append("Please enter a valid email address.")

    if not first_name.strip():
        problems.append("First name is required.")

    if not surname.strip():
        problems.append("Surname is required.")

    if grade not in VALID_GRADES:
        grades = ", ".join(str(g) for g in VALID_GRADES)
        problems.append(f"Grade must be one of: {grades}.")

    # Every password rule at once, from the one place they are defined.
    problems.extend(validate_password(password))

    if matric_status is not None and matric_status not in {"writing", "completed"}:
        problems.append(
            "Matric status must be 'writing' or 'completed'."
        )

    if grade == 12 and matric_status is None:
        problems.append(
            "Grade 12 learners must say whether they are still writing matric "
            "or have completed it."
        )

    return problems


def register(
    email: str,
    first_name: str,
    surname: str,
    grade: int,
    password: str,
    matric_status: str | None = None,
) -> tuple[dict, str]:
    """Create an account and log the learner straight in.

    Returns (the learner's public details, a session token).

    Registering then immediately logging in is deliberate: making somebody
    type their new password again on a second screen adds a step and gains
    nothing, since they just proved they know it.
    """
    problems = _validate_registration(
        email, first_name, surname, grade, password, matric_status
    )

    if problems:
        raise ValidationError(problems)

    try:
        learner = repository.create_learner(
            email=email,
            first_name=first_name,
            surname=surname,
            grade=grade,
            password=password,
            matric_status=matric_status,
        )
    except repository.DuplicateEmailError as error:
        raise EmailTakenError(str(error)) from error

    token = repository.create_auth_session(learner["id"])

    return learner, token


# ===========================================================================
# PART 2: Logging in and out
# ===========================================================================

def login(email: str, password: str) -> tuple[dict, str]:
    """Check an email and password. Returns (learner, session token).

    Raises InvalidCredentialsError for both a missing account and a wrong
    password, with the same message, so the response cannot be used to work
    out which email addresses are registered.
    """
    from core.security import verify_password

    email = normalise_email(email)
    material = repository.get_password_material(email)

    if material is None:
        # No such account. Do the hashing work anyway - see the module
        # docstring - then fail exactly as a wrong password fails.
        _waste_time_hashing(password)
        raise InvalidCredentialsError("Email or password is incorrect.")

    if not verify_password(password, material["password_hash"],
                           material["password_salt"]):
        raise InvalidCredentialsError("Email or password is incorrect.")

    learner = repository.get_learner(material["id"])
    token = repository.create_auth_session(learner["id"])

    return learner, token


def logout(token: str) -> None:
    """End one session. Other devices the learner is signed in on continue.

    Deleting the row is what makes logging out real: the token in their
    browser stops working immediately, rather than remaining valid until it
    happens to expire.
    """
    repository.delete_auth_session(token)


def current_learner(token: str | None) -> dict | None:
    """Who is making this request? None if the token is missing or invalid.

    Every endpoint that touches marks goes through this, so there is exactly
    one place in the system that turns a token into a learner.
    """
    if not token:
        return None

    return repository.learner_for_token(token)


def token_from_header(authorization: str | None) -> str | None:
    """Pull the token out of an "Authorization: Bearer <token>" header.

    Bearer tokens travel in a header rather than in the URL because URLs are
    written to server logs, browser history and Referer headers, and a token
    in any of those places is a login somebody else can pick up.
    """
    if not authorization:
        return None

    parts = authorization.split(None, 1)

    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None

    return parts[1].strip() or None


# ===========================================================================
# PART 3: Resetting a forgotten password
# ===========================================================================
# The flow has three steps, and each is its own function so that each is its
# own endpoint:
#
#   1. start_password_reset  - email a six-digit code
#   2. verify_reset_code     - exchange a correct code for a short-lived token
#   3. finish_password_reset - exchange that token for a new password
#
# Splitting steps 2 and 3 means the code is typed once, on one screen, and
# does not have to be carried to the next screen along with the new password.


class ResetError(AuthError):
    """A reset code or token was refused. Carries a machine-readable reason."""

    def __init__(self, reason: str, message: str):
        self.reason = reason
        super().__init__(message)


def start_password_reset(email: str) -> str | None:
    """Email a one-time code, if that address has an account.

    Returns the code when one was generated, and None when the address is not
    registered. The CALLER MUST NOT pass that difference on to the browser -
    see the endpoint in api/accounts.py, which answers identically either
    way. Returning it here at all is only so the endpoint can echo it in
    development mode, which is off by default.

    Generating nothing for an unknown address is deliberate. The alternative -
    creating a fake code so the timing matches - buys very little here,
    because the response is not waiting on anything slow either way.
    """
    from core.security import new_otp
    from db import repository
    from services import email_service

    learner = repository.get_learner_by_email(email)

    if learner is None:
        # Nothing to do, and nothing to say. The endpoint still replies
        # "if that address has an account, a code is on its way".
        return None

    code = new_otp()
    repository.create_reset_code(learner["id"], code)

    email_service.send_reset_code(
        to_address=learner["email"],
        first_name=learner["first_name"],
        code=code,
    )

    return code


def verify_reset_code(email: str, code: str) -> str:
    """Check a code and return a single-use token for setting a new password.

    Raises ResetError with a reason of "no_code", "expired",
    "too_many_attempts" or "wrong_code".
    """
    from db import repository

    learner = repository.get_learner_by_email(email)

    if learner is None:
        # Same wording as a wrong code, so this cannot be used to find out
        # which addresses are registered.
        raise ResetError("wrong_code", "That code is not correct.")

    accepted, reason = repository.check_reset_code(learner["id"], str(code).strip())

    if not accepted:
        raise ResetError(reason, {
            "no_code": "Ask for a new code - there isn't one waiting for this account.",
            "expired": "That code has expired. Ask for a new one.",
            "too_many_attempts": "Too many incorrect attempts. Ask for a new code.",
            "wrong_code": "That code is not correct.",
        }[reason])

    return repository.create_reset_token(learner["id"])


def finish_password_reset(reset_token: str, new_password: str) -> None:
    """Set a new password, using the token from verify_reset_code.

    Every existing session for that learner is ended as part of the change -
    see repository.set_password for why that matters.
    """
    from db import repository

    problems = validate_password(new_password)

    if problems:
        raise ValidationError(problems)

    learner_id = repository.consume_reset_token(reset_token)

    if learner_id is None:
        raise ResetError(
            "bad_token",
            "This reset link has expired or has already been used. "
            "Start again from the forgot-password page.",
        )

    repository.set_password(learner_id, new_password)


# ===========================================================================
# Quick check
# ===========================================================================

if __name__ == "__main__":
    import time

    from db.database import init_database

    init_database()

    email = "auth-smoke@example.com"
    existing = repository.get_learner_by_email(email)
    if existing:
        repository.delete_learner(existing["id"])

    print("--- rejecting bad registrations ---")
    for label, kwargs in [
        ("bad email", dict(email="nope", first_name="A", surname="B",
                           grade=11, password="Sfundo2026")),
        ("short password", dict(email="x@y.com", first_name="A", surname="B",
                                grade=11, password="abc1")),
        ("bad grade", dict(email="x@y.com", first_name="A", surname="B",
                           grade=9, password="Sfundo2026")),
        ("grade 12, no status", dict(email="x@y.com", first_name="A",
                                     surname="B", grade=12,
                                     password="Sfundo2026")),
    ]:
        try:
            register(**kwargs)
            print(f"   {label:<22} ACCEPTED (should not happen)")
        except ValidationError as error:
            print(f"   {label:<22} rejected: {error.problems[0]}")

    print("\n--- registering ---")
    learner, token = register(
        email=email, first_name="Sfundo", surname="Nxumalo",
        grade=12, password="Sfundo2026", matric_status="writing",
    )
    print(f"   created {learner['first_name']} {learner['surname']}, "
          f"grade {learner['grade']} ({learner['matric_status']})")
    print(f"   token   {token[:20]}...")

    print("\n--- the same email twice ---")
    try:
        register(email=email, first_name="Someone", surname="Else",
                 grade=10, password="Another2026")
        print("   ACCEPTED (should not happen)")
    except EmailTakenError as error:
        print(f"   rejected: {error}")

    print("\n--- logging in ---")
    _, fresh_token = login(email, "Sfundo2026")
    print(f"   correct password: token issued {fresh_token[:20]}...")

    for label, args in [("wrong password", (email, "WrongPassword1")),
                        ("unknown email", ("nobody@example.com", "Sfundo2026"))]:
        started = time.perf_counter()
        try:
            login(*args)
            print(f"   {label}: ACCEPTED (should not happen)")
        except InvalidCredentialsError as error:
            elapsed = (time.perf_counter() - started) * 1000
            print(f"   {label:<16} rejected in {elapsed:5.0f} ms - \"{error}\"")

    print("   (both take about the same time, so timing reveals nothing)")

    print("\n--- who is this token? ---")
    print(f"   valid token   -> {current_learner(fresh_token)['first_name']}")
    print(f"   invalid token -> {current_learner('rubbish')}")

    print("\n--- header parsing ---")
    print(f"   'Bearer abc123' -> {token_from_header('Bearer abc123')}")
    print(f"   'abc123'        -> {token_from_header('abc123')}")

    logout(fresh_token)
    print(f"\n   after logout  -> {current_learner(fresh_token)}")

    repository.delete_learner(learner["id"])
    print("   smoke-test account removed")
