"""
repository.py
=============
Every SQL statement in the system lives in this file.

WHY ALL THE SQL IS IN ONE PLACE
-------------------------------
Nothing above this layer writes SQL. The services call functions with names
like `save_marks` and `latest_marks`, and this module is the only thing that
knows there is a database at all.

That boundary buys three things worth defending in a viva:

    1. Changing the storage - to PostgreSQL, or to a file, or to a mock in a
       test - touches this file and nothing else.
    2. Every query is in one place to review for correctness and for SQL
       injection. There is exactly one rule to check, and it is checked
       below: values always travel as `?` parameters, never as formatted
       strings.
    3. The functions read as the domain, not as the schema, so the service
       layer stays about learners and marks rather than about rows.

PARAMETER BINDING, EVERY TIME
-----------------------------
Every value passed into SQL below goes through a `?` placeholder. This is not
a style preference. Building a query with an f-string means a learner who
registers as

    Robert'); DROP TABLE learners;--

writes their own SQL. With `?`, SQLite receives the value separately from the
statement and treats it as text no matter what is in it.

PRIVACY
-------
Two rules are enforced here rather than trusted to callers:

    * The password hash and salt never leave this module through the ordinary
      learner-reading functions. Exactly one function returns them, it is
      named so that using it stands out, and only auth_service calls it.
    * Every marks function takes a learner_id. There is no function that
      reads marks without saying whose they are, so no route can accidentally
      return one learner's results to another.
"""

import hmac
import sqlite3

from config import OTP_MAX_ATTEMPTS, OTP_MINUTES, RESET_TOKEN_MINUTES
from core.aps_calculator import percentage_to_level
from core.recommender import load_qualifications
from core.security import (
    expiry_iso,
    hash_password,
    hash_token,
    is_expired,
    normalise_email,
    new_session_token,
    now_iso,
)
from db.database import connect


# ===========================================================================
# Errors this module raises
# ===========================================================================
# Named exceptions rather than returning None for everything, so a caller
# cannot confuse "this email is taken" with "this learner does not exist".

class RepositoryError(Exception):
    """Base class, so a caller can catch every error from this layer at once."""


class DuplicateEmailError(RepositoryError):
    """That email address already has an account."""


class UnknownQualificationError(RepositoryError):
    """No qualification in qualifications.json has that code."""


class UnknownSubjectError(RepositoryError):
    """That subject is not one the system recognises."""


# ===========================================================================
# Helpers
# ===========================================================================

def _row(record: sqlite3.Row | None) -> dict | None:
    """Turn a database row into an ordinary dictionary, or None."""
    return dict(record) if record is not None else None


def _rows(records) -> list[dict]:
    """Turn a list of database rows into a list of dictionaries."""
    return [dict(record) for record in records]


def valid_qualification_codes() -> set[str]:
    """Every qualification code the data file defines.

    The database cannot enforce this with a foreign key, because the
    qualification list deliberately lives in JSON so that non-programmers can
    extend it. So the check happens here instead, and the reason it is not a
    foreign key is written down rather than looking like an oversight.
    """
    data = load_qualifications()
    return {q["code"] for q in data.get("qualifications", [])}


def known_subjects() -> set[str]:
    """Every canonical subject name the system understands.

    The catalogue is the source for the full subject list. The extractor's
    alias table is included for compatibility with subject names that have
    not yet been added to the imported catalogue.
    """
    from core.entity_extractor import SUBJECT_ALIASES

    data = load_qualifications()
    catalogue_subjects = {
        subject.lower().strip()
        for subject in data.get("subjects", [])
    }
    return catalogue_subjects | set(SUBJECT_ALIASES.keys())


# ===========================================================================
# PART 1: Learners
# ===========================================================================

def create_learner(
    email: str,
    first_name: str,
    surname: str,
    grade: int,
    password: str,
    matric_status: str | None = None,
) -> dict:
    """Create an account and return the learner's public details.

    The password is hashed here and the plain text is never stored, logged or
    returned. Raises DuplicateEmailError if the address is already registered.
    """
    email = normalise_email(email)
    password_hash, password_salt = hash_password(password)
    timestamp = now_iso()

    # matric_status only means anything in grade 12. Forcing it to NULL for
    # grades 10 and 11 keeps the database from holding a value that cannot be
    # true, rather than relying on readers to ignore it.
    if grade != 12:
        matric_status = None

    try:
        with connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO learners (
                    email, first_name, surname, grade, matric_status,
                    password_hash, password_salt, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    email, first_name.strip(), surname.strip(), grade,
                    matric_status, password_hash, password_salt,
                    timestamp, timestamp,
                ),
            )
            learner_id = cursor.lastrowid
    except sqlite3.IntegrityError as error:
        # The UNIQUE constraint on email is the only one a caller can trip
        # here, so this is safe to translate into a specific error.
        raise DuplicateEmailError(
            "An account with that email address already exists."
        ) from error

    return get_learner(learner_id)


def get_learner(learner_id: int) -> dict | None:
    """Read one learner's public details by id. No password material."""
    with connect() as connection:
        record = connection.execute(
            """
            SELECT id, email, first_name, surname, grade, matric_status,
                   created_at, updated_at
            FROM learners WHERE id = ?
            """,
            (learner_id,),
        ).fetchone()

    return _row(record)


def get_learner_by_email(email: str) -> dict | None:
    """Read one learner's public details by email. No password material."""
    with connect() as connection:
        record = connection.execute(
            """
            SELECT id, email, first_name, surname, grade, matric_status,
                   created_at, updated_at
            FROM learners WHERE email = ?
            """,
            (normalise_email(email),),
        ).fetchone()

    return _row(record)


def get_password_material(email: str) -> dict | None:
    """Read the stored hash and salt for one email. FOR LOGIN ONLY.

    This is the single function in the system that can see password material,
    and it is named so that any other use of it is obvious in a code review.
    services/auth_service.py is the only intended caller.
    """
    with connect() as connection:
        record = connection.execute(
            "SELECT id, password_hash, password_salt FROM learners WHERE email = ?",
            (normalise_email(email),),
        ).fetchone()

    return _row(record)


def update_learner_grade(learner_id: int, grade: int) -> dict | None:
    """Move a learner into a new grade, e.g. at the start of a school year."""
    with connect() as connection:
        connection.execute(
            """
            UPDATE learners
            SET grade = ?,
                matric_status = CASE WHEN ? = 12 THEN matric_status ELSE NULL END,
                updated_at = ?
            WHERE id = ?
            """,
            (grade, grade, now_iso(), learner_id),
        )

    return get_learner(learner_id)


def update_matric_status(learner_id: int, matric_status: str) -> dict | None:
    """Record whether a grade 12 learner is still writing or has finished.

    This is the question the system asks a matric learner straight after they
    register, because the answer changes everything that follows: somebody
    still writing gets term-by-term tracking, somebody finished gets a final
    eligibility answer.
    """
    with connect() as connection:
        connection.execute(
            "UPDATE learners SET matric_status = ?, updated_at = ? WHERE id = ?",
            (matric_status, now_iso(), learner_id),
        )

    return get_learner(learner_id)


def delete_learner(learner_id: int) -> None:
    """Erase a learner and everything belonging to them.

    One statement, because every child table in schema.sql declares
    ON DELETE CASCADE. That is what makes "delete my account" verifiable
    rather than a promise - there is no list of tables here to forget to
    update when a new one is added.
    """
    with connect() as connection:
        connection.execute("DELETE FROM learners WHERE id = ?", (learner_id,))


def count_learners() -> int:
    """How many accounts exist. For /health and the tests."""
    with connect() as connection:
        record = connection.execute("SELECT COUNT(*) AS total FROM learners").fetchone()

    return record["total"]


# ===========================================================================
# PART 2: The qualification a learner is aiming at
# ===========================================================================

def set_target(learner_id: int, qualification_code: str) -> dict:
    """Record the qualification a learner is working towards.

    Previous choices are kept with is_current = 0 rather than deleted, so a
    learner changing their mind leaves a history. Raises
    UnknownQualificationError for a code the data file does not define -
    better to reject it than to store a target nothing can ever match.
    """
    qualification_code = qualification_code.strip().upper()

    if qualification_code not in valid_qualification_codes():
        raise UnknownQualificationError(
            f"'{qualification_code}' is not a qualification in qualifications.json."
        )

    with connect() as connection:
        connection.execute(
            "UPDATE learner_targets SET is_current = 0 WHERE learner_id = ?",
            (learner_id,),
        )
        connection.execute(
            """
            INSERT INTO learner_targets (learner_id, qualification_code,
                                         is_current, chosen_at)
            VALUES (?, ?, 1, ?)
            """,
            (learner_id, qualification_code, now_iso()),
        )

    return {"learner_id": learner_id, "qualification_code": qualification_code}


def get_target(learner_id: int) -> str | None:
    """The qualification code this learner is currently aiming at, or None."""
    with connect() as connection:
        record = connection.execute(
            """
            SELECT qualification_code FROM learner_targets
            WHERE learner_id = ? AND is_current = 1
            ORDER BY id DESC LIMIT 1
            """,
            (learner_id,),
        ).fetchone()

    return record["qualification_code"] if record else None


def get_target_history(learner_id: int) -> list[dict]:
    """Every qualification this learner has aimed at, newest first."""
    with connect() as connection:
        records = connection.execute(
            """
            SELECT qualification_code, is_current, chosen_at
            FROM learner_targets WHERE learner_id = ?
            ORDER BY id DESC
            """,
            (learner_id,),
        ).fetchall()

    return _rows(records)


# ===========================================================================
# PART 3: Marks
# ===========================================================================

def save_marks(
    learner_id: int,
    grade: int,
    term: int,
    subjects: dict,
) -> list[dict]:
    """Save one report's marks. Returns what was stored.

    `subjects` is {canonical subject name: percentage}, e.g.
    {"mathematics": 72, "english": 65}.

    Re-submitting the same grade and term CORRECTS the existing rows instead
    of adding duplicates, using SQLite's ON CONFLICT clause against the
    UNIQUE (learner_id, subject, grade, term) constraint in schema.sql. That
    is what makes fixing a typo work the way a learner expects.

    Raises UnknownSubjectError rather than quietly dropping a subject it does
    not recognise - a silently missing subject produces a wrong APS, which is
    worse than an error message.
    """
    recognised = known_subjects()
    cleaned = {}

    for subject, percentage in subjects.items():
        name = subject.strip().lower()

        if name not in recognised:
            raise UnknownSubjectError(
                f"'{subject}' is not a subject the system recognises. "
                f"Known subjects: {', '.join(sorted(recognised))}."
            )

        cleaned[name] = int(percentage)

    timestamp = now_iso()

    with connect() as connection:
        for subject, percentage in cleaned.items():
            connection.execute(
                """
                INSERT INTO marks (learner_id, subject, percentage, grade,
                                   term, recorded_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (learner_id, subject, grade, term)
                DO UPDATE SET percentage = excluded.percentage,
                              recorded_at = excluded.recorded_at
                """,
                (learner_id, subject, percentage, grade, term, timestamp),
            )

    return get_marks(learner_id, grade=grade, term=term)


def get_marks(
    learner_id: int,
    grade: int | None = None,
    term: int | None = None,
) -> list[dict]:
    """Read a learner's marks, optionally narrowed to one grade and term.

    The APS level is calculated here rather than read from a column, because
    the database stores only the percentage. One fact, one source.
    """
    query = """
        SELECT subject, percentage, grade, term, recorded_at
        FROM marks WHERE learner_id = ?
    """
    values: list = [learner_id]

    if grade is not None:
        query += " AND grade = ?"
        values.append(grade)

    if term is not None:
        query += " AND term = ?"
        values.append(term)

    query += " ORDER BY grade DESC, term DESC, subject"

    with connect() as connection:
        records = connection.execute(query, tuple(values)).fetchall()

    results = _rows(records)

    for result in results:
        result["level"] = percentage_to_level(result["percentage"])

    return results


def latest_marks(learner_id: int) -> dict:
    """The most recent mark for each subject: {subject: percentage}.

    This is what the recommender and the chatbot use as "the learner's
    current marks", so the definition of "most recent" matters:

        later grade beats earlier grade, and within a grade a later term
        beats an earlier one - except term 0, the final matric result, which
        beats every term because it is the outcome the terms were leading to.

    Ordering in SQL and taking the first row per subject in Python keeps the
    rule visible. A window function would do it in one query and would be
    harder to read aloud in a viva.
    """
    with connect() as connection:
        records = connection.execute(
            """
            SELECT subject, percentage, grade, term
            FROM marks WHERE learner_id = ?
            ORDER BY grade DESC,
                     CASE WHEN term = 0 THEN 5 ELSE term END DESC
            """,
            (learner_id,),
        ).fetchall()

    from core.progress_tracker import MUTUALLY_EXCLUSIVE

    latest: dict = {}

    for record in records:
        subject = record["subject"]

        # The first row seen for a subject is its most recent, because of the
        # ORDER BY above. Later rows for the same subject are older.
        if subject in latest:
            continue

        # A learner who switched from Mathematics to Mathematical Literacy has
        # rows for both. Because we are reading newest-first, whichever they
        # are taking NOW has already been added, so the older one is skipped.
        # Without this the learner appears to be taking both, and a
        # Mathematics requirement they have stopped meeting is silently
        # satisfied by a mark from two terms ago.
        alternative = MUTUALLY_EXCLUSIVE.get(subject)

        if alternative and alternative in latest:
            continue

        latest[subject] = record["percentage"]

    return latest


def list_report_periods(learner_id: int) -> list[dict]:
    """Which reports this learner has captured, newest first.

    Lets the interface show "Grade 11, Term 2 - 7 subjects" without pulling
    every mark, and lets the chatbot ask for the report that is missing.
    """
    with connect() as connection:
        records = connection.execute(
            """
            SELECT grade, term, COUNT(*) AS subject_count,
                   MAX(recorded_at) AS recorded_at
            FROM marks WHERE learner_id = ?
            GROUP BY grade, term
            ORDER BY grade DESC, CASE WHEN term = 0 THEN 5 ELSE term END DESC
            """,
            (learner_id,),
        ).fetchall()

    return _rows(records)


def delete_marks(learner_id: int, grade: int, term: int) -> int:
    """Remove one captured report. Returns how many rows went."""
    with connect() as connection:
        cursor = connection.execute(
            "DELETE FROM marks WHERE learner_id = ? AND grade = ? AND term = ?",
            (learner_id, grade, term),
        )

    return cursor.rowcount


# ===========================================================================
# PART 4: Login sessions
# ===========================================================================

def create_auth_session(learner_id: int) -> str:
    """Start a login session. Returns the RAW token, which is not stored.

    The caller hands this string to the learner's browser. The database only
    ever sees its hash, so this is the one and only moment the token exists
    in a readable form.
    """
    token = new_session_token()

    with connect() as connection:
        connection.execute(
            """
            INSERT INTO auth_sessions (token_hash, learner_id, created_at,
                                       expires_at)
            VALUES (?, ?, ?, ?)
            """,
            (hash_token(token), learner_id, now_iso(), expiry_iso()),
        )

    return token


def learner_for_token(token: str) -> dict | None:
    """Find the learner a token belongs to, or None if it is invalid.

    An expired session is deleted as it is found, so expiry cleans itself up
    during normal use rather than needing a scheduled job.
    """
    if not token:
        return None

    token_digest = hash_token(token)

    with connect() as connection:
        record = connection.execute(
            "SELECT learner_id, expires_at FROM auth_sessions WHERE token_hash = ?",
            (token_digest,),
        ).fetchone()

    if record is None:
        return None

    if is_expired(record["expires_at"]):
        delete_auth_session(token)
        return None

    return get_learner(record["learner_id"])


def delete_auth_session(token: str) -> None:
    """Log out one session."""
    with connect() as connection:
        connection.execute(
            "DELETE FROM auth_sessions WHERE token_hash = ?",
            (hash_token(token),),
        )


def delete_expired_sessions() -> int:
    """Clear out every session that has timed out. Returns how many went.

    String comparison works for expiry because every timestamp is ISO-8601
    UTC, a format where alphabetical order and chronological order are the
    same thing. That is the whole reason for the format choice.
    """
    with connect() as connection:
        cursor = connection.execute(
            "DELETE FROM auth_sessions WHERE expires_at <= ?", (now_iso(),)
        )

    return cursor.rowcount


# ===========================================================================
# PART 5: Password reset codes
# ===========================================================================

def create_reset_code(learner_id: int, code: str) -> None:
    """Store a one-time code, as a hash, and retire any earlier ones.

    Retiring the previous codes matters: a learner who presses "send code"
    three times should not leave three working codes behind. Only the newest
    can be used.
    """
    with connect() as connection:
        connection.execute(
            "UPDATE password_reset_codes SET used = 1 WHERE learner_id = ? AND used = 0",
            (learner_id,),
        )
        connection.execute(
            """
            INSERT INTO password_reset_codes (learner_id, code_hash, created_at,
                                              expires_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                learner_id,
                hash_token(code),
                now_iso(),
                expiry_iso(hours=OTP_MINUTES / 60),
            ),
        )


def check_reset_code(learner_id: int, code: str) -> tuple[bool, str]:
    """Check a code. Returns (accepted, reason if not).

    A wrong guess is COUNTED. After OTP_MAX_ATTEMPTS the code is retired even
    though it has not expired, which is what makes six digits safe: an
    attacker gets five tries out of a million, not a million tries.
    """
    with connect() as connection:
        record = connection.execute(
            """
            SELECT id, code_hash, attempts, expires_at
            FROM password_reset_codes
            WHERE learner_id = ? AND used = 0
            ORDER BY id DESC LIMIT 1
            """,
            (learner_id,),
        ).fetchone()

        if record is None:
            return False, "no_code"

        if is_expired(record["expires_at"]):
            connection.execute(
                "UPDATE password_reset_codes SET used = 1 WHERE id = ?",
                (record["id"],),
            )
            return False, "expired"

        if record["attempts"] >= OTP_MAX_ATTEMPTS:
            connection.execute(
                "UPDATE password_reset_codes SET used = 1 WHERE id = ?",
                (record["id"],),
            )
            return False, "too_many_attempts"

        # compare_digest rather than ==, for the same timing reason as
        # password checking. See core/security.verify_password.
        if not hmac.compare_digest(hash_token(code), record["code_hash"]):
            connection.execute(
                "UPDATE password_reset_codes SET attempts = attempts + 1 WHERE id = ?",
                (record["id"],),
            )
            return False, "wrong_code"

        # Correct. Retire it so it cannot be used twice.
        connection.execute(
            "UPDATE password_reset_codes SET used = 1 WHERE id = ?",
            (record["id"],),
        )

    return True, "ok"


def create_reset_token(learner_id: int) -> str:
    """Exchange a verified code for a short-lived token. Returns the RAW token.

    Only its hash is stored, exactly as with login tokens.
    """
    token = new_session_token()

    with connect() as connection:
        connection.execute(
            """
            INSERT INTO password_reset_tokens (token_hash, learner_id,
                                               created_at, expires_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                hash_token(token),
                learner_id,
                now_iso(),
                expiry_iso(hours=RESET_TOKEN_MINUTES / 60),
            ),
        )

    return token


def consume_reset_token(token: str) -> int | None:
    """Spend a reset token. Returns the learner id, or None if it is no good.

    "Consume" is the point: the row is deleted as it is read, so one token
    changes one password, once.
    """
    if not token:
        return None

    digest = hash_token(token)

    with connect() as connection:
        record = connection.execute(
            "SELECT learner_id, expires_at FROM password_reset_tokens WHERE token_hash = ?",
            (digest,),
        ).fetchone()

        if record is None:
            return None

        connection.execute(
            "DELETE FROM password_reset_tokens WHERE token_hash = ?", (digest,)
        )

        if is_expired(record["expires_at"]):
            return None

    return record["learner_id"]


def set_password(learner_id: int, new_password: str) -> None:
    """Replace a learner's password and sign them out everywhere.

    Ending every session is the part people forget. If somebody else had got
    into the account, changing the password has to push them out - otherwise
    the reset fixes nothing and the intruder keeps their working token.
    """
    password_hash, password_salt = hash_password(new_password)

    with connect() as connection:
        connection.execute(
            """
            UPDATE learners
            SET password_hash = ?, password_salt = ?, updated_at = ?
            WHERE id = ?
            """,
            (password_hash, password_salt, now_iso(), learner_id),
        )
        connection.execute(
            "DELETE FROM auth_sessions WHERE learner_id = ?", (learner_id,)
        )


# ===========================================================================
# PART 6: Chat history
# ===========================================================================

def save_chat_message(
    session_key: str,
    role: str,
    message: str,
    learner_id: int | None = None,
    language: str | None = None,
    intent: str | None = None,
    used_llm: bool = False,
) -> None:
    """Record one line of conversation.

    learner_id may be None: somebody can use the chatbot before registering,
    and that conversation is still worth keeping for the demonstration.
    """
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO chat_messages (learner_id, session_key, role, message,
                                       language, intent, used_llm, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                learner_id, session_key, role, message, language, intent,
                1 if used_llm else 0, now_iso(),
            ),
        )


def get_chat_history(session_key: str, limit: int = 20) -> list[dict]:
    """The most recent messages in one conversation, oldest first.

    Fetched newest-first with a LIMIT so a long conversation does not read
    the whole table, then reversed, because a transcript reads forwards.
    """
    with connect() as connection:
        records = connection.execute(
            """
            SELECT role, message, language, intent, used_llm, created_at
            FROM chat_messages WHERE session_key = ?
            ORDER BY id DESC LIMIT ?
            """,
            (session_key, limit),
        ).fetchall()

    return list(reversed(_rows(records)))


# ===========================================================================
# Quick check
# ===========================================================================

if __name__ == "__main__":
    from db.database import init_database

    init_database()

    email = "smoke-test@example.com"

    existing = get_learner_by_email(email)
    if existing:
        delete_learner(existing["id"])
        print("removed the previous smoke-test account")

    learner = create_learner(
        email=email,
        first_name="Smoke",
        surname="Test",
        grade=11,
        password="Sfundo2026",
    )
    print(f"created learner {learner['id']}: {learner['first_name']} "
          f"grade {learner['grade']}")

    set_target(learner["id"], "BSC-NUR")
    print(f"target: {get_target(learner['id'])}")

    save_marks(learner["id"], grade=11, term=1, subjects={
        "mathematics": 62, "english": 70, "life sciences": 58,
        "physical sciences": 55, "life orientation": 74,
    })
    save_marks(learner["id"], grade=11, term=2, subjects={
        "mathematics": 68, "english": 72, "life sciences": 64,
        "physical sciences": 60, "life orientation": 76,
    })
    print(f"reports captured: {list_report_periods(learner['id'])}")
    print(f"latest marks:     {latest_marks(learner['id'])}")

    print("\ncorrecting a typo in term 2 maths (68 -> 71)")
    save_marks(learner["id"], grade=11, term=2, subjects={"mathematics": 71})
    print(f"latest marks:     {latest_marks(learner['id'])}")

    token = create_auth_session(learner["id"])
    print(f"\nsession token works: {learner_for_token(token) is not None}")
    print(f"nonsense token rejected: {learner_for_token('not-a-token') is None}")

    delete_learner(learner["id"])
    print(f"\nafter delete, learner gone: {get_learner(learner['id']) is None}")
    print(f"after delete, marks gone:   {get_marks(learner['id']) == []}")
    print(f"after delete, token dead:   {learner_for_token(token) is None}")
