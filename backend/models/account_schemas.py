"""
account_schemas.py
==================
Request and response shapes for accounts, marks and progress.

Kept separate from schemas.py, which holds the chatbot's own shapes, because
these are a different part of the system with a different audience: schemas.py
describes the conversation, this file describes the learner's record.

WHAT IS DELIBERATELY NOT IN ANY RESPONSE HERE
---------------------------------------------
No model in this file has a `password`, `password_hash` or `password_salt`
field. That is not an omission to be fixed later - it is the reason these
models exist. `password` appears on the two REQUEST models where a learner
types one, and nowhere else. Because FastAPI serialises responses through
these models, a password can never leak into a response even if a future
function returns a row that contains one.
"""

from pydantic import BaseModel, Field, field_validator

from config import (
    FINAL_RESULT_TERM,
    MIN_PASSWORD_LENGTH,
    VALID_GRADES,
    VALID_TERMS,
)
from core.security import EMAIL_PATTERN


def _check_email(value: str) -> str:
    """Validate an email address against the project's one pattern.

    Pydantic's EmailStr would need the `email-validator` package. We already
    have a pattern in core/security.py, used by the service layer, so
    reusing it means one definition of "a valid email" in the project instead
    of two that can disagree - and one fewer dependency to install and
    explain.
    """
    cleaned = value.strip()

    if not EMAIL_PATTERN.match(cleaned):
        raise ValueError("must be a valid email address")

    return cleaned.lower()

GRADE_DESCRIPTION = (
    "School grade: 10, 11 or 12. Grade 10 is where subject choice happens, "
    "so it is the earliest grade this system is useful for."
)

MATRIC_DESCRIPTION = (
    "'writing' if they are still sitting matric, 'completed' if they have "
    "final results. Required for grade 12, ignored for grades 10 and 11."
)


# ===========================================================================
# Registration and login
# ===========================================================================

class RegisterRequest(BaseModel):
    """Everything needed to create an account."""

    email: str = Field(
        max_length=254,
        description="The learner's email address. Also their username.",
        examples=["sfundo@example.com"],
    )
    first_name: str = Field(
        min_length=1, max_length=60,
        description="First name. This is the only name the chatbot ever uses.",
        examples=["Sfundo"],
    )
    surname: str = Field(
        min_length=1, max_length=60,
        description=(
            "Surname. Stored for the learner's record and never sent to the "
            "language model."
        ),
        examples=["Nxumalo"],
    )
    grade: int = Field(description=GRADE_DESCRIPTION, examples=[11])
    password: str = Field(
        min_length=MIN_PASSWORD_LENGTH, max_length=128,
        description=(
            f"At least {MIN_PASSWORD_LENGTH} characters, with at least one "
            "letter and one number. Stored only as an scrypt hash."
        ),
        examples=["Sfundo2026"],
    )
    matric_status: str | None = Field(
        default=None, description=MATRIC_DESCRIPTION, examples=["writing"],
    )

    @field_validator("email")
    @classmethod
    def email_must_be_valid(cls, value: str) -> str:
        return _check_email(value)

    @field_validator("grade")
    @classmethod
    def grade_must_be_supported(cls, value: int) -> int:
        """Reject a grade outside 10-12 with a message that says which."""
        if value not in VALID_GRADES:
            grades = ", ".join(str(g) for g in VALID_GRADES)
            raise ValueError(f"grade must be one of: {grades}")

        return value

    @field_validator("matric_status")
    @classmethod
    def status_must_be_known(cls, value: str | None) -> str | None:
        if value is not None and value not in {"writing", "completed"}:
            raise ValueError("matric_status must be 'writing' or 'completed'")

        return value


class LoginRequest(BaseModel):
    """An email and a password."""

    email: str = Field(max_length=254, examples=["sfundo@example.com"])
    password: str = Field(min_length=1, max_length=128, examples=["Sfundo2026"])

    @field_validator("email")
    @classmethod
    def email_must_be_valid(cls, value: str) -> str:
        return _check_email(value)


class LearnerOut(BaseModel):
    """A learner's own details, as the API returns them.

    Note what is absent: no password hash, no salt. See the module docstring.
    """

    id: int
    email: str
    first_name: str
    surname: str
    grade: int
    matric_status: str | None = None
    created_at: str


class AuthResponse(BaseModel):
    """The answer to registering or logging in."""

    learner: LearnerOut
    token: str = Field(
        description=(
            "Send this on every later request as the header "
            "'Authorization: Bearer <token>'. It is only shown once, here - "
            "the server stores a hash of it, not the token itself."
        )
    )
    expires_in_hours: int = Field(
        description="How long the token lasts before a fresh login is needed."
    )
    next_step: str | None = Field(
        default=None,
        description=(
            "What the interface should ask for next. 'choose_matric_status' "
            "for a new grade 12 account, 'capture_results' for a matric "
            "learner who has finished, 'choose_goal' otherwise."
        ),
    )


class MatricStatusRequest(BaseModel):
    """The question a grade 12 learner is asked right after registering."""

    matric_status: str = Field(description=MATRIC_DESCRIPTION, examples=["completed"])

    @field_validator("matric_status")
    @classmethod
    def status_must_be_known(cls, value: str) -> str:
        if value not in {"writing", "completed"}:
            raise ValueError("matric_status must be 'writing' or 'completed'")

        return value


class GradeUpdateRequest(BaseModel):
    """Moving a learner up a grade at the start of a school year."""

    grade: int = Field(description=GRADE_DESCRIPTION, examples=[12])

    @field_validator("grade")
    @classmethod
    def grade_must_be_supported(cls, value: int) -> int:
        if value not in VALID_GRADES:
            grades = ", ".join(str(g) for g in VALID_GRADES)
            raise ValueError(f"grade must be one of: {grades}")

        return value


# ===========================================================================
# Forgotten password
# ===========================================================================

class ForgotPasswordRequest(BaseModel):
    """Step 1: ask for a code to be emailed."""

    email: str = Field(max_length=254, examples=["sfundo@example.com"])

    @field_validator("email")
    @classmethod
    def email_must_be_valid(cls, value: str) -> str:
        return _check_email(value)


class ForgotPasswordResponse(BaseModel):
    """Deliberately says the same thing whether the address exists or not.

    Telling somebody "no account with that email" hands them a way to work out
    which of their guesses are real accounts. So this endpoint always answers
    as though a code were on its way.
    """

    message: str
    delivery: str = Field(
        description=(
            "'email' when a mail server is configured, 'console' when the "
            "code was printed to the server terminal instead."
        )
    )
    dev_code: str | None = Field(
        default=None,
        description=(
            "ONLY populated when OTP_ECHO_IN_RESPONSE is true in .env, which "
            "is off by default and must stay off outside development. It "
            "exists so the reset flow can be demonstrated with no mail "
            "account at all."
        ),
    )


class VerifyOtpRequest(BaseModel):
    """Step 2: prove you received the code."""

    email: str = Field(max_length=254, examples=["sfundo@example.com"])
    code: str = Field(
        min_length=4,
        # Generous on purpose. A learner pasting "483 921" straight out of the
        # email sends 11 characters, and Field length limits are checked
        # BEFORE the validator below gets a chance to strip the spaces - so a
        # tight limit here rejects a perfectly good code. The real length
        # check happens after cleaning.
        max_length=32,
        description="The code from the email. Spaces and dashes are ignored.",
        examples=["483921"],
    )

    @field_validator("email")
    @classmethod
    def email_must_be_valid(cls, value: str) -> str:
        return _check_email(value)

    @field_validator("code")
    @classmethod
    def code_must_be_digits(cls, value: str) -> str:
        """Strip the spacing learners paste in, then insist on digits.

        Somebody copying "483 921" out of an email should not be told their
        code is wrong because of a space. Cleaning first and checking the
        length afterwards is what makes that work - see the note on
        max_length above.
        """
        cleaned = "".join(character for character in value if character.isdigit())

        if not cleaned:
            raise ValueError("the code should be digits")

        if not 4 <= len(cleaned) <= 10:
            raise ValueError("the code should be 4 to 10 digits")

        return cleaned


class VerifyOtpResponse(BaseModel):
    """A single-use token that authorises exactly one password change."""

    reset_token: str
    expires_in_minutes: int


class ResetPasswordRequest(BaseModel):
    """Step 3: set the new password."""

    reset_token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(
        min_length=MIN_PASSWORD_LENGTH, max_length=128,
        description=(
            f"At least {MIN_PASSWORD_LENGTH} characters, with a letter and a "
            "number."
        ),
    )


# ===========================================================================
# Marks
# ===========================================================================

class SaveMarksRequest(BaseModel):
    """One report card: a grade, a term, and a subject-to-percentage map.

    Sending the same grade and term again CORRECTS the stored marks rather
    than adding duplicates, so fixing a typo is just submitting the form
    again.
    """

    grade: int = Field(description=GRADE_DESCRIPTION, examples=[11])
    term: int = Field(
        description=(
            f"1-4 for a school term, or {FINAL_RESULT_TERM} for a final "
            "National Senior Certificate result, which belongs to the year "
            "rather than to any single term."
        ),
        examples=[2],
    )
    subjects: dict[str, int] = Field(
        description=(
            "Canonical subject name to percentage, e.g. "
            '{"mathematics": 68, "english": 72}. Call GET /subjects for the '
            "list of names the system recognises."
        ),
        examples=[{"mathematics": 68, "english": 72, "life sciences": 64}],
    )

    @field_validator("grade")
    @classmethod
    def grade_must_be_supported(cls, value: int) -> int:
        if value not in VALID_GRADES:
            grades = ", ".join(str(g) for g in VALID_GRADES)
            raise ValueError(f"grade must be one of: {grades}")

        return value

    @field_validator("term")
    @classmethod
    def term_must_be_supported(cls, value: int) -> int:
        allowed = (FINAL_RESULT_TERM,) + VALID_TERMS

        if value not in allowed:
            terms = ", ".join(str(t) for t in allowed)
            raise ValueError(f"term must be one of: {terms}")

        return value

    @field_validator("subjects")
    @classmethod
    def marks_must_be_percentages(cls, value: dict) -> dict:
        """Every mark must be 0-100, and there must be at least one.

        Checked here as well as by the CHECK constraint in schema.sql. Both on
        purpose: this produces a helpful 422 naming the subject, the database
        constraint is the backstop that cannot be bypassed.
        """
        if not value:
            raise ValueError("at least one subject and mark is required")

        for subject, mark in value.items():
            if not 0 <= mark <= 100:
                raise ValueError(
                    f"the mark for '{subject}' is {mark}; marks must be 0-100"
                )

        return value


class MarkOut(BaseModel):
    """One stored mark, with its APS level worked out."""

    subject: str
    percentage: int
    level: int = Field(
        description=(
            "The APS level this percentage converts to. Calculated on read "
            "from the scale in qualifications.json, never stored, so a "
            "corrected scale corrects every historical record at once."
        )
    )
    grade: int
    term: int
    recorded_at: str


class ReportPeriodOut(BaseModel):
    """A summary of one captured report, for a list view."""

    grade: int
    term: int
    subject_count: int
    recorded_at: str


class MarksResponse(BaseModel):
    """A learner's marks, plus what the system makes of them."""

    marks: list[MarkOut]
    latest: dict[str, int] = Field(
        description=(
            "The most recent mark for each subject. A later grade beats an "
            "earlier one, a later term beats an earlier one, and a final "
            "matric result beats every term."
        )
    )
    aps: int = Field(description="APS from the latest marks, Life Orientation excluded.")
    periods: list[ReportPeriodOut]


# ===========================================================================
# Goals and progress
# ===========================================================================

class SetGoalRequest(BaseModel):
    """The qualification a learner is working towards."""

    qualification_code: str = Field(
        description="A code from GET /qualifications, e.g. 'BSC-NUR'.",
        examples=["BSC-NUR"],
    )


class SubjectGapOut(BaseModel):
    """One required subject the learner has not met yet."""

    subject: str
    required_level: int
    current_level: int | None = None
    current_percentage: int | None = None
    needed_percentage: int | None = Field(
        default=None,
        description=(
            "The percentage that would reach the required level. Advice is "
            "given in percentages because that is what appears on a report; "
            "an APS level means nothing to a learner."
        ),
    )
    reason: str


class ProgressResponse(BaseModel):
    """How a learner is doing against the qualification they chose."""

    qualification_code: str
    qualification_name: str
    faculty: str

    aps_now: int
    aps_required: int
    aps_gap: int = Field(description="How many APS points short. 0 means they meet it.")

    status: str = Field(
        description=(
            "meets - already qualifies. on_track - within a few points. "
            "needs_work - a real gap but reachable. off_track - a large gap, "
            "or a subject choice that blocks the qualification entirely."
        )
    )
    headline: str
    subject_gaps: list[SubjectGapOut] = []
    blocking_choices: list[str] = Field(
        default=[],
        description=(
            "Subject choices that rule this qualification out regardless of "
            "marks - most often taking Mathematical Literacy where "
            "Mathematics is required."
        ),
    )
    strengths: list[str] = []
    advice: list[str] = []
    trend: dict | None = Field(
        default=None,
        description=(
            "Which way the marks moved between the two most recent reports. "
            "Null until at least two reports exist."
        ),
    )


class SubjectAdviceResponse(BaseModel):
    """Which subjects lead to a qualification. The grade 10 answer."""

    qualification_code: str
    qualification_name: str
    faculty: str
    aps_required: int
    required_subjects: dict[str, int] = Field(description="Subject to APS level.")
    required_percentages: dict[str, int | None] = Field(
        description="Subject to the percentage that reaches that level."
    )
    recommended_subjects: list[str] = []
    warnings: list[str] = Field(
        default=[],
        description=(
            "Choices that would block this qualification. The important one is "
            "Mathematical Literacy where Mathematics is required - it is the "
            "most consequential subject choice in the school system and the "
            "one learners most often get wrong."
        ),
    )
    advice: list[str] = []
