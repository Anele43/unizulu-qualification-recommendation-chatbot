"""
schemas.py
==========
The shapes of every request and response the API accepts and returns.

WHY PYDANTIC MODELS AT ALL?
---------------------------
The orchestrator in chatbot.py already returns tidy
dataclasses, so these models might look like duplication. They are not,
and the difference matters:

    A dataclass is an INTERNAL agreement between our own modules.
    A pydantic model is an EXTERNAL contract with whoever calls the API.

Keeping the two separate means:

    1. Untrusted input is validated before it reaches any of our logic. A
       request with a missing message or a made-up language code is
       rejected by FastAPI with a clear 422, and our code never sees it.
    2. We choose what the outside world sees. An internal field we later
       add for debugging does not silently appear in the public API.
    3. FastAPI generates the interactive documentation at /docs from these
       models, including every description written below. That page is
       what the frontend group members work from.
"""

from pydantic import BaseModel, Field, field_validator

from config import SUPPORTED_LANGUAGES


# ===========================================================================
# Requests
# ===========================================================================

class ChatRequest(BaseModel):
    """One message from a learner."""

    message: str = Field(
        ...,
        min_length=1,
        max_length=1000,
        description="What the learner typed, in any of the six supported languages.",
        examples=["I got 72 for maths, 65 for physics and 68 for english"],
    )
    session_id: str = Field(
        default="default",
        min_length=1,
        max_length=100,
        description=(
            "Which conversation this message belongs to. The frontend should "
            "generate one value per learner and send it with every message, "
            "so the chatbot can remember marks given earlier."
        ),
        examples=["learner-001"],
    )
    language: str | None = Field(
        default=None,
        description=(
            "Optional language override, for when the learner picked a "
            "language in the interface rather than letting the chatbot "
            "detect it. One of: " + ", ".join(SUPPORTED_LANGUAGES)
        ),
        examples=["zu"],
    )

    @field_validator("language")
    @classmethod
    def language_must_be_supported(cls, value: str | None) -> str | None:
        """Reject a language code we do not support.

        Rejecting here rather than ignoring it silently means a frontend
        typo such as "zul" instead of "zu" is reported as a mistake during
        development instead of quietly producing English replies that
        nobody can explain later.
        """
        if value is None:
            return None

        if value not in SUPPORTED_LANGUAGES:
            supported = ", ".join(SUPPORTED_LANGUAGES)
            raise ValueError(f"language must be one of: {supported}")

        return value


# ===========================================================================
# Responses
# ===========================================================================

class RecommendationOut(BaseModel):
    """One qualification, scored against one learner."""

    code: str = Field(description="Short code, e.g. BSC-NUR.")
    name: str = Field(description="Full qualification name.")
    faculty: str = Field(description="Faculty id the qualification belongs to.")
    score: float = Field(description="Match score out of 100.")
    eligible: bool = Field(
        description="True only if the learner meets every requirement."
    )
    aps_required: int = Field(description="APS the qualification asks for.")
    aps_achieved: int = Field(description="APS the learner has.")
    missing_subjects: list[str] = Field(
        default_factory=list,
        description="Required subjects the learner did not mention at all.",
    )
    weak_subjects: list[str] = Field(
        default_factory=list,
        description="Required subjects the learner has, but below the level needed.",
    )
    reasons: list[str] = Field(
        default_factory=list,
        description=(
            "Plain-language explanation of the verdict. Ineligible "
            "qualifications are returned WITH their reasons rather than "
            "hidden, so a learner two points short is told so."
        ),
    )


class ChatResponse(BaseModel):
    """Everything the pipeline decided about one message.

    `reply` is the only field a learner needs to see. The others are what
    let the demonstration show why the chatbot answered as it did, and let
    the frontend build a richer interface than a plain text bubble.
    """

    reply: str = Field(description="The text to show the learner.")

    language: str = Field(description="Language code the reply is written in.")
    language_name: str = Field(description="Human-readable language name.")
    language_confident: bool = Field(
        description=(
            "False when the language was guessed rather than detected. The "
            "frontend can use this to offer a language picker."
        )
    )

    intent: str = Field(description="Which intent the classifier settled on.")
    intent_confidence: float = Field(
        description="0.0 to 1.0. Low values mean the chatbot was unsure."
    )

    subjects: dict[str, int] = Field(
        default_factory=dict,
        description=(
            "Every subject and mark the chatbot knows for this session, "
            "accumulated across all messages, not just the latest one."
        ),
    )
    interests: list[str] = Field(
        default_factory=list,
        description="Interest tags recognised across the conversation.",
    )
    aps: int = Field(
        default=0,
        description="APS calculated from the subjects above. 0 when none are known.",
    )

    recommendations: list[RecommendationOut] = Field(
        default_factory=list,
        description="Populated only when the chatbot actually recommended something.",
    )
    qualification: str | None = Field(
        default=None,
        description=(
            "Code of the qualification this message was about, when the "
            "learner named one. Null otherwise."
        ),
    )

    action: str | None = Field(
        default=None,
        description=(
            "Set when the chatbot needs the interface to DO something rather "
            "than only show text. Currently only 'collect_report', which asks "
            "the frontend to show a marks table so the learner fills in a "
            "proper form instead of typing marks into a chat box."
        ),
    )
    action_data: dict = Field(
        default_factory=dict,
        description="Details for `action`, e.g. which grade the report is for.",
    )

    used_llm: bool = Field(
        default=False,
        description=(
            "True when Claude wrote the wording. False means the reply came "
            "from the templates in responses.json - which happens with no API "
            "key, with no internet, or when the call failed. The facts are the "
            "same either way; only the phrasing differs."
        ),
    )

    learner_id: int | None = Field(
        default=None,
        description="The signed-in learner, or null for an anonymous chat.",
    )
    target: str | None = Field(
        default=None,
        description="Code of the qualification this learner is working towards.",
    )
    progress: dict | None = Field(
        default=None,
        description=(
            "Their standing against that target, so the interface can keep a "
            "progress badge on screen. Null when no goal or no marks."
        ),
    )

    session_id: str = Field(description="Echoed back so the caller can confirm it.")
    trace: list[str] = Field(
        default_factory=list,
        description=(
            "One line per pipeline stage, in order, saying what it decided. "
            "This exists for the demonstration and the documentation: it is "
            "how we show the marker which module made which decision."
        ),
    )


# ===========================================================================
# Small read-only responses
# ===========================================================================

class HealthResponse(BaseModel):
    """Answer to 'is the backend up and did its data load?'"""

    status: str = Field(description="'ok' when the service is ready.")
    version: str = Field(description="API version from config.py.")
    languages_with_corpus: list[str] = Field(
        description=(
            "Languages that have an intent corpus file and can therefore "
            "have their QUESTIONS understood. Languages missing from this "
            "list are still detected, and marks in them still work."
        )
    )
    qualifications_loaded: int = Field(
        description="How many qualifications were read from the data file."
    )
    data_is_placeholder: bool = Field(
        description=(
            "True while qualifications.json still carries its placeholder "
            "note. Must be false before submission."
        )
    )


class LanguageOut(BaseModel):
    """One supported language, for a frontend language picker."""

    code: str = Field(description="Two-letter code used everywhere in the system.")
    name: str = Field(description="Language name as learners would recognise it.")
    has_corpus: bool = Field(
        description="Whether questions in this language can be understood yet."
    )


class QualificationOut(BaseModel):
    """One qualification as the data file describes it, with no learner applied."""

    code: str
    name: str
    faculty: str
    faculty_name: str | None = None
    department: str | None = None
    department_code: str | None = None
    duration_years: int | None = None
    min_aps: int = Field(description="Minimum APS from the imported catalogue.")
    admission_requirements: str | None = None
    required_subjects: dict[str, int] = Field(
        default_factory=dict,
        description="Subject name to minimum level parsed from the catalogue.",
    )
    recommended_subjects: list[str] = Field(default_factory=list)
    interests: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# The APS calculator page
# ---------------------------------------------------------------------------

class CalculatorRequest(BaseModel):
    """Marks typed into the APS calculator page. No account involved."""

    subjects: dict[str, int] = Field(
        ...,
        description="Subject name -> percentage, 0 to 100.",
        examples=[{"english": 68, "mathematics": 72, "physical sciences": 65,
                   "life sciences": 70, "geography": 60, "isizulu": 75,
                   "life orientation": 80}],
    )

    @field_validator("subjects")
    @classmethod
    def marks_must_be_sensible(cls, value: dict[str, int]) -> dict[str, int]:
        """Reject what would give a wrong APS rather than an error message:
        no subjects, a percentage outside 0-100, or a subject the system
        does not recognise (its mark would silently count for nothing)."""
        # Imported here: aps_service imports the database layer, which the
        # rest of this schemas module has no reason to load.
        from core.catalogue import normalise_catalogue_subject
        from services.aps_service import calculator_subjects

        if not value:
            raise ValueError("choose at least one subject")

        if len(value) > 12:
            raise ValueError("at most 12 subjects")

        known = set(calculator_subjects())

        for subject, percentage in value.items():
            if not 0 <= percentage <= 100:
                raise ValueError(f"{subject}: a percentage must be between 0 and 100")

            if normalise_catalogue_subject(subject) not in known:
                raise ValueError(f"'{subject}' is not a subject the system recognises")

        return value
