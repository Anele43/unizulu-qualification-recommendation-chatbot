"""
app.py
======
The FastAPI application: the web layer, and nothing else. This is the file
you run to get the link.

WHY THIS FILE IS DELIBERATELY THIN
----------------------------------
There is no chatbot logic here. Every endpoint does three things and
stops: validate the request (FastAPI does it from the models in
models/schemas.py), call one method on the service, convert the
result to JSON. All the reasoning lives in
chatbot.py.

That separation is what makes the system testable and explainable:

    - The pipeline can be demonstrated and tested with no server running,
      which is how the tests in tests/ work.
    - Swapping FastAPI for anything else would not touch a line of
      chatbot logic.
    - On a component diagram this file is one box with one arrow into the
      service layer, which is exactly what a layered architecture should
      look like.

Run it, from the backend folder, with either:
    python app.py                   (or the Run button in VS Code)
    uvicorn app:app --reload

Then open http://127.0.0.1:8000 for the website, or
http://127.0.0.1:8000/docs for an interactive page that lets you send
messages to the chatbot without a frontend.
"""

from contextlib import asynccontextmanager
from dataclasses import asdict

# No sys.path workaround is needed any more. app.py sits in the backend
# folder itself, and Python always puts the folder of the script it runs on
# the import path - so "from chatbot import ..." and "from core ..." work the
# same whether this file is started by the Run button, `python app.py` or
# uvicorn.
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from config import (
    API_TITLE,
    API_VERSION,
    CORS_ORIGINS,
    FRONTEND_DIR,
    SUPPORTED_LANGUAGES,
)
from api import accounts
from core.corpus_loader import load_all, load_language
from core.catalogue import qualifications_for_subject
from core.recommender import load_qualifications
from db.database import init_database, table_names
from models.schemas import (
    CalculatorRequest,
    ChatRequest,
    ChatResponse,
    HealthResponse,
    LanguageOut,
    QualificationOut,
)
from services import aps_service, llm_service
from chatbot import ChatService

# One service instance for the whole application. It holds the
# conversation sessions, so there must be exactly one - a new instance per
# request would forget every learner's marks between messages.
chat_service = ChatService()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load every data file once, at start-up, before serving traffic.

    The loaders cache their results, so whichever request arrives first
    would otherwise pay the cost of reading the files. Doing it here also
    means a broken or missing data file shows up in the terminal when we
    start the server, not half way through a live demonstration.
    """
    # Create the database if this is the first run. Safe every time:
    # schema.sql uses CREATE TABLE IF NOT EXISTS throughout.
    init_database()

    corpora = load_all()
    qualifications = load_qualifications()

    ready = [code for code, intents in corpora.items() if intents]
    missing = [code for code, intents in corpora.items() if not intents]

    print(f"[startup] {API_TITLE} {API_VERSION}")
    print(f"[startup] intent corpus loaded for: {', '.join(ready) or 'none'}")

    if missing:
        print(
            f"[startup] NO corpus yet for: {', '.join(missing)} "
            "- questions in these languages cannot be understood yet, "
            "though marks in them still work"
        )

    print(
        f"[startup] {len(qualifications.get('qualifications', []))} "
        "qualifications loaded"
    )

    print(f"[startup] database ready with tables: {', '.join(table_names())}")

    # Say plainly whether Claude is in play. Without this, "why are the replies
    # so plain?" is a mystery instead of a line in the terminal.
    available, reason = llm_service.is_available()

    if available:
        print(f"[startup] Claude ENABLED ({llm_service.LLM_MODEL}) - rewording "
              "replies and backing up the intent classifier")
    else:
        print(
            f"[startup] language model OFF ({reason}) - replies come from the "
            "templates in responses.json, which is a complete answer either way"
        )

    if "note" in qualifications:
        print(
            "[startup] WARNING: qualifications.json is still PLACEHOLDER "
            "data - replace it from the official UNIZULU prospectus before "
            "submission"
        )

    yield

    print("[shutdown] goodbye")


app = FastAPI(
    title=API_TITLE,
    version=API_VERSION,
    lifespan=lifespan,
    description=(
        "Multilingual chatbot API for the UNIZULU Intelligent Qualification "
        "Recommendation System. Send a learner's message to POST /chat and "
        "get back a reply in the same language, plus the reasoning behind "
        "it.\n\n"
        "Qualification, faculty, department and subject catalogue data is "
        "loaded from the imported UNIZULU catalogue. Non-English content "
        "remains unverified. See CLAUDE.md."
    ),
)

# The frontend runs on a different port during development, so the browser
# treats it as a different origin and blocks the request without this.
# CORS_ORIGINS is "*" for now and must be narrowed before any public
# deployment - see config.py.
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Accounts, marks, goals and progress live in their own router so that this
# file stays readable and the two halves of the API can be documented apart.
app.include_router(accounts.router)


# ===========================================================================
# The chatbot
# ===========================================================================

@app.post("/chat", response_model=ChatResponse, tags=["chat"])
def chat(
    request: ChatRequest,
    learner: dict | None = Depends(accounts.optional_learner),
) -> ChatResponse:
    """Send one learner message through the whole pipeline and get a reply.

    The reply comes back in the language the message was written in. Marks
    mentioned in any message are remembered for the rest of the session,
    so a learner can send their subjects once and then ask several
    questions about them.

    Signing in is OPTIONAL. Send 'Authorization: Bearer <token>' and the
    chatbot loads that learner's saved marks and chosen qualification, so it
    already knows their results and can answer "am I on track?". Without a
    token the chatbot still works, just without the personal history - which
    matters because a grade 10 learner deciding subjects should not have to
    register before getting an answer.
    """
    result = chat_service.handle_message(
        message=request.message,
        session_id=request.session_id,
        language=request.language,
        learner=learner,
    )

    # asdict() turns the orchestrator's dataclasses - including the nested
    # Recommendation objects - into plain dictionaries, and pydantic then
    # checks them against ChatResponse. If the orchestrator ever returns a
    # shape the API does not expect, this raises during development rather
    # than sending malformed JSON to the frontend.
    return ChatResponse.model_validate(asdict(result))


@app.delete("/chat/session/{session_id}", tags=["chat"])
def reset_session(session_id: str) -> dict:
    """Forget one conversation. This is the 'start over' button.

    Deleting a session that does not exist is deliberately not an error:
    the caller asked for it to be gone, and it is gone.
    """
    chat_service.reset_session(session_id)
    return {"status": "reset", "session_id": session_id}


# ===========================================================================
# Supporting information
# ===========================================================================

@app.get("/health", response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    """Report that the service is up and say what data it actually loaded.

    More useful than a bare "ok": it reports which languages have a corpus
    and whether the placeholder data is still in place, so the state of the
    project is visible without reading the code.
    """
    qualifications = load_qualifications()

    return HealthResponse(
        status="ok",
        version=API_VERSION,
        languages_with_corpus=[
            code for code in SUPPORTED_LANGUAGES if load_language(code)
        ],
        qualifications_loaded=len(qualifications.get("qualifications", [])),
        data_is_placeholder="note" in qualifications,
    )


@app.get("/languages", response_model=list[LanguageOut], tags=["system"])
def languages() -> list[LanguageOut]:
    """List the six supported languages, for a frontend language picker.

    `has_corpus` tells the frontend which languages can have their
    QUESTIONS understood. The others are still detected correctly, and
    marks written in them still work through the subject alias table.
    """
    return [
        LanguageOut(
            code=code,
            name=name,
            has_corpus=bool(load_language(code)),
        )
        for code, name in SUPPORTED_LANGUAGES.items()
    ]


@app.get("/qualifications", response_model=list[QualificationOut], tags=["system"])
def qualifications() -> list[QualificationOut]:
    """List every qualification in the data file, with no learner applied.

    The frontend uses this to show a browsable catalogue. The records include
    faculty, department, duration and admission requirement text imported from
    the supplied UNIZULU catalogue.
    """
    data = load_qualifications()

    return [
        QualificationOut.model_validate(qualification)
        for qualification in data.get("qualifications", [])
    ]


@app.get("/faculties", tags=["system"])
def faculties() -> list[dict]:
    """List the faculties, straight from the data file."""
    return load_qualifications().get("faculties", [])


@app.get("/departments", tags=["system"])
def departments() -> list[dict]:
    """List departments and the faculty each department belongs to."""
    return load_qualifications().get("departments", [])


@app.get("/subjects/{subject}/qualifications", tags=["system"])
def subject_qualifications(subject: str) -> list[dict]:
    """List qualifications whose imported requirements include a subject."""
    return qualifications_for_subject(subject)


@app.get("/calculator/subjects", tags=["calculator"])
def calculator_subjects() -> list[str]:
    """The subjects the APS calculator's drop-downs offer, each spelled once."""
    return aps_service.calculator_subjects()


@app.post("/calculator", tags=["calculator"])
def calculator(request: CalculatorRequest) -> dict:
    """Work out an APS from subject percentages and list every programme it
    leads to: the ones fully met, and the ones where the APS is enough but a
    subject requirement is not. No account needed."""
    return aps_service.calculate(request.subjects)


# ===========================================================================
# Running the server directly - handy during development
# ===========================================================================

if __name__ == "__main__":
    import uvicorn

    # reload=True restarts the server whenever a file is saved, which is
    # what you want while building. Never use it in a real deployment.
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=True)


# ===========================================================================
# Serving the website
# ===========================================================================
# Mounted LAST, on purpose. Starlette matches routes in the order they were
# registered, so this catch-all at "/" only sees requests that did not match
# an API route above. Registering it earlier would swallow /chat and /health.
#
# html=True makes "/" serve index.html, so http://127.0.0.1:8000 opens the
# landing page and the API lives underneath it on the same origin - which is
# why the frontend never has to deal with CORS.

# The site used to have account pages. A bookmark, an open tab or a cached
# copy of an old page can still point at them, so they send the visitor to
# the chatbot instead of a "not found" error.
REMOVED_PAGES = (
    "/pages/register.html",
    "/pages/login.html",
    "/pages/forgot-password.html",
    "/pages/dashboard.html",
)

for removed_page in REMOVED_PAGES:
    app.add_api_route(
        removed_page,
        lambda: RedirectResponse("/pages/chatbot.html", status_code=307),
        methods=["GET"],
        include_in_schema=False,
    )


class RevalidatedStaticFiles(StaticFiles):
    """Static files the browser must re-check before reusing.

    Without this a browser may keep showing an old copy of a page or script
    after it has been edited - an old button pointing at a removed page, say.
    "no-cache" still lets the browser keep its copy; it only has to ask the
    server whether the copy is current, which costs one small request.
    """

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


if FRONTEND_DIR.exists():
    app.mount(
        "/",
        RevalidatedStaticFiles(directory=FRONTEND_DIR, html=True),
        name="frontend",
    )
else:
    print(f"[startup] NOTE: no frontend folder at {FRONTEND_DIR} - API only")
