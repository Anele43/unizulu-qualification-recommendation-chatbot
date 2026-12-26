"""
accounts.py
===========
The HTTP routes for accounts, marks, goals and progress.

Kept in its own router rather than in app.py so that main.py stays small
enough to read in one go, and so the two halves of the API - the chatbot and
the learner's record - can be pointed at separately in the documentation.

AS EVERYWHERE ELSE, THERE IS NO LOGIC HERE
------------------------------------------
Each route validates its input (FastAPI does that from the models), works out
who is asking, calls one service or repository function, and converts the
answer to JSON. Every decision lives below this layer.

HOW ACCESS CONTROL WORKS
------------------------
Any route that touches a learner's own data depends on `require_learner`,
which turns the Authorization header into a learner or returns 401. Because
every such route then uses `learner["id"]` from that dependency - and never an
id taken from the URL or the request body - there is no way to ask this API
for somebody else's marks. That is the whole access control model, and it is
short on purpose: a short rule is one you can verify by reading.
"""

from fastapi import APIRouter, Depends, Header, HTTPException, status

from config import OTP_ECHO_IN_RESPONSE, OTP_MINUTES, RESET_TOKEN_MINUTES, SESSION_HOURS
from core.aps_calculator import calculate_aps
from core.progress_tracker import progress_against, subject_advice, term_trend
from db import repository
from models.account_schemas import (
    AuthResponse,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    ResetPasswordRequest,
    VerifyOtpRequest,
    VerifyOtpResponse,
    GradeUpdateRequest,
    LearnerOut,
    LoginRequest,
    MarksResponse,
    MatricStatusRequest,
    ProgressResponse,
    RegisterRequest,
    SaveMarksRequest,
    SetGoalRequest,
    SubjectAdviceResponse,
)
from services import auth_service, email_service

router = APIRouter()


# ===========================================================================
# Working out who is asking
# ===========================================================================

def require_learner(authorization: str | None = Header(default=None)) -> dict:
    """Turn the Authorization header into a learner, or refuse the request.

    Declared as a FastAPI dependency so that adding it to a route signature is
    all it takes to protect that route. A route without it is public, and a
    route with it cannot run without a valid token - there is no third state
    to get wrong.
    """
    token = auth_service.token_from_header(authorization)
    learner = auth_service.current_learner(token)

    if learner is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sign in first. Send 'Authorization: Bearer <token>'.",
            # The header the HTTP specification expects with a 401, so a
            # browser or client library knows what kind of credential to send.
            headers={"WWW-Authenticate": "Bearer"},
        )

    return learner


def optional_learner(authorization: str | None = Header(default=None)) -> dict | None:
    """Like require_learner, but returns None instead of refusing.

    Used by the chatbot, which must work for somebody who has not registered -
    they simply get answers that are not personalised.
    """
    token = auth_service.token_from_header(authorization)

    return auth_service.current_learner(token)


def _next_step(learner: dict) -> str:
    """What the interface should ask this learner for next.

    Returned on registration and login so the frontend does not have to encode
    the grade rules itself. The rules live here, once.
    """
    if learner["grade"] == 12 and not learner.get("matric_status"):
        return "choose_matric_status"

    if learner["grade"] == 12 and learner.get("matric_status") == "completed":
        return "capture_results"

    if repository.get_target(learner["id"]) is None:
        return "choose_goal"

    return "chat"


# ===========================================================================
# Registration and login
# ===========================================================================

@router.post("/auth/register", response_model=AuthResponse,
             status_code=status.HTTP_201_CREATED, tags=["accounts"])
def register(request: RegisterRequest) -> AuthResponse:
    """Create an account and sign the learner in.

    Grade 12 learners must say whether they are still writing matric or have
    finished, because the answer changes everything afterwards: somebody still
    writing gets term-by-term tracking, somebody finished gets a final
    eligibility answer from their results.
    """
    try:
        learner, token = auth_service.register(
            email=request.email,
            first_name=request.first_name,
            surname=request.surname,
            grade=request.grade,
            password=request.password,
            matric_status=request.matric_status,
        )
    except auth_service.EmailTakenError as error:
        # 409 Conflict, not 400: the request was well formed, it just clashes
        # with something that already exists.
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    except auth_service.ValidationError as error:
        # 422 as a number rather than status.HTTP_422_..., because starlette
        # renamed that constant and the number is the same in every version.
        # 422 is also what FastAPI itself returns for a validation failure, so
        # a caller handles our errors and its errors the same way.
        raise HTTPException(422, error.problems) from error

    return AuthResponse(
        learner=LearnerOut(**learner),
        token=token,
        expires_in_hours=SESSION_HOURS,
        next_step=_next_step(learner),
    )


@router.post("/auth/login", response_model=AuthResponse, tags=["accounts"])
def login(request: LoginRequest) -> AuthResponse:
    """Sign in with an email and password.

    A wrong password and an unknown email produce the identical 401 with the
    identical message, so this endpoint cannot be used to discover which email
    addresses have accounts.
    """
    try:
        learner, token = auth_service.login(request.email, request.password)
    except auth_service.InvalidCredentialsError as error:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, str(error),
            headers={"WWW-Authenticate": "Bearer"},
        ) from error

    return AuthResponse(
        learner=LearnerOut(**learner),
        token=token,
        expires_in_hours=SESSION_HOURS,
        next_step=_next_step(learner),
    )


@router.post("/auth/logout", tags=["accounts"])
def logout(authorization: str | None = Header(default=None)) -> dict:
    """End this session. The token stops working immediately."""
    token = auth_service.token_from_header(authorization)

    if token:
        auth_service.logout(token)

    return {"status": "signed out"}


@router.get("/me", response_model=LearnerOut, tags=["accounts"])
def me(learner: dict = Depends(require_learner)) -> LearnerOut:
    """Who am I? Used by the frontend to restore a session on page load."""
    return LearnerOut(**learner)


@router.patch("/me/matric-status", response_model=LearnerOut, tags=["accounts"])
def set_matric_status(
    request: MatricStatusRequest,
    learner: dict = Depends(require_learner),
) -> LearnerOut:
    """Record whether a grade 12 learner is still writing or has finished.

    This is the page the learner sees straight after registering in grade 12.
    """
    if learner["grade"] != 12:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Matric status only applies to grade 12 learners.",
        )

    updated = repository.update_matric_status(
        learner["id"], request.matric_status
    )

    return LearnerOut(**updated)


@router.patch("/me/grade", response_model=LearnerOut, tags=["accounts"])
def set_grade(
    request: GradeUpdateRequest,
    learner: dict = Depends(require_learner),
) -> LearnerOut:
    """Move up a grade, at the start of a new school year.

    Previous grades' marks are kept. That is the point: the system can show a
    learner how grade 11 compared with grade 10.
    """
    updated = repository.update_learner_grade(learner["id"], request.grade)

    return LearnerOut(**updated)


@router.delete("/me", tags=["accounts"])
def delete_account(learner: dict = Depends(require_learner)) -> dict:
    """Delete this account and every mark belonging to it.

    One statement in the repository, because every child table declares
    ON DELETE CASCADE. Included because a system holding minors' academic
    records should be able to honour "delete my data" properly, and because
    being able to demonstrate it is worth more than claiming it.
    """
    repository.delete_learner(learner["id"])

    return {"status": "deleted", "detail": "Your account and all marks are gone."}


# ===========================================================================
# Forgotten password - a three-step flow
# ===========================================================================

@router.post("/auth/forgot-password", response_model=ForgotPasswordResponse,
             tags=["accounts"])
def forgot_password(request: ForgotPasswordRequest) -> ForgotPasswordResponse:
    """Step 1 of 3. Email a one-time code.

    ALWAYS answers the same way, whether or not the address has an account.
    Saying "no account with that email" would let anybody test a list of
    addresses and learn which ones are registered here - which is exactly the
    list they would want before trying passwords.
    """
    code = auth_service.start_password_reset(request.email)

    return ForgotPasswordResponse(
        message=(
            "If that email address has an account, a reset code is on its way. "
            f"It expires in {OTP_MINUTES} minutes."
        ),
        delivery="email" if email_service.is_configured() else "console",
        # Only ever filled in when the developer has explicitly switched it on
        # in .env. Off by default, because anybody who knew an email address
        # could otherwise reset that account.
        dev_code=code if (OTP_ECHO_IN_RESPONSE and code) else None,
    )


@router.post("/auth/verify-otp", response_model=VerifyOtpResponse,
             tags=["accounts"])
def verify_otp(request: VerifyOtpRequest) -> VerifyOtpResponse:
    """Step 2 of 3. Exchange a correct code for a single-use reset token.

    Five wrong attempts retires the code. That attempt limit, not the length
    of the code, is what makes six digits safe.
    """
    try:
        token = auth_service.verify_reset_code(request.email, request.code)
    except auth_service.ResetError as error:
        # 400 rather than 401: this is not a failed sign-in, it is a code that
        # was wrong, stale, or used up, and the message says which.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error

    return VerifyOtpResponse(
        reset_token=token,
        expires_in_minutes=RESET_TOKEN_MINUTES,
    )


@router.post("/auth/reset-password", tags=["accounts"])
def reset_password(request: ResetPasswordRequest) -> dict:
    """Step 3 of 3. Set the new password.

    Every existing session for that learner is ended by this. If somebody else
    had got into the account, changing the password has to push them out -
    otherwise the reset fixes nothing.
    """
    try:
        auth_service.finish_password_reset(
            request.reset_token, request.new_password
        )
    except auth_service.ValidationError as error:
        raise HTTPException(422, error.problems) from error
    except auth_service.ResetError as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error

    return {
        "status": "password changed",
        "detail": (
            "Your password has been changed and you have been signed out "
            "everywhere. Sign in with the new password."
        ),
    }


# ===========================================================================
# Marks
# ===========================================================================

@router.get("/subjects", tags=["marks"])
def subjects() -> dict:
    """The subject names the system recognises, for building the marks table.

    The frontend should render its report form from this list rather than from
    a hardcoded copy, so a subject added to entity_extractor.py appears in the
    form with no frontend change.
    """
    return {"subjects": sorted(repository.known_subjects())}


@router.post("/me/marks", response_model=MarksResponse,
             status_code=status.HTTP_201_CREATED, tags=["marks"])
def save_marks(
    request: SaveMarksRequest,
    learner: dict = Depends(require_learner),
) -> MarksResponse:
    """Save one report's marks for the signed-in learner.

    Sending the same grade and term again corrects the stored marks instead of
    duplicating them, so fixing a typo is just submitting the form again.

    Note the learner_id comes from the token, never from the request body.
    There is no way to write marks into somebody else's record.
    """
    try:
        repository.save_marks(
            learner_id=learner["id"],
            grade=request.grade,
            term=request.term,
            subjects=request.subjects,
        )
    except repository.UnknownSubjectError as error:
        # 422: the request was understood, but one subject name is not one we
        # recognise. See the note on the 422 in register() above.
        raise HTTPException(422, str(error)) from error

    return _marks_response(learner["id"])


@router.get("/me/marks", response_model=MarksResponse, tags=["marks"])
def get_marks(learner: dict = Depends(require_learner)) -> MarksResponse:
    """Every mark on record for the signed-in learner."""
    return _marks_response(learner["id"])


@router.delete("/me/marks/{grade}/{term}", tags=["marks"])
def delete_marks(
    grade: int,
    term: int,
    learner: dict = Depends(require_learner),
) -> dict:
    """Remove one captured report."""
    removed = repository.delete_marks(learner["id"], grade, term)

    return {"status": "deleted", "rows_removed": removed}


def _marks_response(learner_id: int) -> MarksResponse:
    """Build the marks payload. Shared by the three routes above."""
    latest = repository.latest_marks(learner_id)

    return MarksResponse(
        marks=repository.get_marks(learner_id),
        latest=latest,
        aps=calculate_aps(latest).total if latest else 0,
        periods=repository.list_report_periods(learner_id),
    )


# ===========================================================================
# Goals and progress
# ===========================================================================

@router.put("/me/goal", tags=["progress"])
def set_goal(
    request: SetGoalRequest,
    learner: dict = Depends(require_learner),
) -> dict:
    """Record the qualification this learner is working towards.

    PUT rather than POST because setting it twice has the same effect as
    setting it once - it replaces the current goal rather than adding another.
    """
    try:
        repository.set_target(learner["id"], request.qualification_code)
    except repository.UnknownQualificationError as error:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, str(error)
        ) from error

    return {
        "status": "saved",
        "qualification_code": repository.get_target(learner["id"]),
    }


@router.get("/me/goal", tags=["progress"])
def get_goal(learner: dict = Depends(require_learner)) -> dict:
    """The current goal, and every goal this learner has had."""
    return {
        "qualification_code": repository.get_target(learner["id"]),
        "history": repository.get_target_history(learner["id"]),
    }


@router.get("/me/progress", response_model=ProgressResponse, tags=["progress"])
def progress(learner: dict = Depends(require_learner)) -> ProgressResponse:
    """Am I still on track for the qualification I chose?

    This is the endpoint the grade 11 and 12 tracking is built on. Every
    number in the answer is calculated by core/progress_tracker.py from
    the learner's own marks - no language model is involved, so the verdict
    cannot drift between one request and the next.
    """
    target = repository.get_target(learner["id"])

    if target is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "No goal set yet. PUT /me/goal with a qualification_code first.",
        )

    latest = repository.latest_marks(learner["id"])

    if not latest:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "No marks on record yet. POST /me/marks with a report first.",
        )

    report = progress_against(target, latest)

    if report is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"'{target}' is no longer in the qualification data.",
        )

    return ProgressResponse(
        qualification_code=report.qualification_code,
        qualification_name=report.qualification_name,
        faculty=report.faculty,
        aps_now=report.aps_now,
        aps_required=report.aps_required,
        aps_gap=report.aps_gap,
        status=report.status,
        headline=report.headline,
        subject_gaps=[gap.__dict__ for gap in report.subject_gaps],
        blocking_choices=report.blocking_choices,
        strengths=report.strengths,
        advice=report.advice,
        # Which way the marks moved. Null until two reports exist, which is
        # what turns a snapshot into tracking.
        trend=term_trend(repository.get_marks(learner["id"])),
    )


@router.get("/qualifications/{qualification_code}/subjects",
            response_model=SubjectAdviceResponse, tags=["progress"])
def qualification_subjects(qualification_code: str) -> SubjectAdviceResponse:
    """Which subjects lead to this qualification. The grade 10 answer.

    Public, with no sign-in needed, because a grade 10 learner deciding
    subjects should not have to register first to get the one piece of advice
    that matters most to them.
    """
    advice = subject_advice(qualification_code)

    if advice is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"No qualification with code '{qualification_code}'.",
        )

    return SubjectAdviceResponse(**advice.__dict__)
