"""
test_api.py
===========
Automated tests for the FastAPI layer in app.py.

Run with:  python -m pytest -v

These tests use FastAPI's TestClient, which calls the application directly
in-process. No uvicorn server needs to be running, so the whole suite still
works with one command.

The tests here deliberately do NOT re-test chatbot behaviour - that is what
tests/test_chat_service.py is for. These check the things that are the web
layer's own job: that invalid requests are rejected, that a valid request
is converted correctly in both directions, and that a session survives
across separate HTTP requests.
"""

import pytest
from fastapi.testclient import TestClient

from app import app

STRONG_LEARNER = (
    "I got 78 for maths, 72 for physical sciences, 75 for english, "
    "70 for life sciences and 80 for life orientation"
)


@pytest.fixture
def client():
    """A test client, entered as a context manager so start-up code runs.

    Without the context manager FastAPI's lifespan never fires, so the data
    files would not be preloaded and the test would not exercise the same
    path a real request takes.
    """
    with TestClient(app) as test_client:
        yield test_client


# ---------------------------------------------------------------------------
# Supporting endpoints
# ---------------------------------------------------------------------------

def test_health_reports_ok(client):
    response = client.get("/health")
    assert response.status_code == 200

    body = response.json()
    assert body["status"] == "ok"
    assert body["qualifications_loaded"] > 0


def test_health_reports_imported_catalogue_data(client):
    """The supplied catalogue replaces the old structural placeholder data."""
    body = client.get("/health").json()
    assert body["data_is_placeholder"] is False


def test_health_reports_which_languages_have_a_corpus(client):
    body = client.get("/health").json()
    assert "en" in body["languages_with_corpus"]


def test_languages_lists_all_six(client):
    body = client.get("/languages").json()
    assert len(body) == 6
    assert {entry["code"] for entry in body} == {"en", "zu", "xh", "ss", "st", "af"}


def test_languages_flags_which_ones_can_be_understood(client):
    body = client.get("/languages").json()
    by_code = {entry["code"]: entry for entry in body}

    assert by_code["en"]["has_corpus"] is True
    # isiZulu has a draft corpus (still awaiting first-language review).
    assert by_code["zu"]["has_corpus"] is True
    # The other four have no corpus file yet. When the group adds one, this
    # assertion should be updated rather than deleted.
    assert by_code["xh"]["has_corpus"] is False


def test_qualifications_are_listed(client):
    body = client.get("/qualifications").json()
    assert len(body) > 0
    assert all("code" in entry and "min_aps" in entry for entry in body)


def test_faculties_are_listed(client):
    body = client.get("/faculties").json()
    assert len(body) > 0
    assert all("id" in entry and "name" in entry for entry in body)


def test_departments_are_listed_with_faculties(client):
    body = client.get("/departments").json()
    assert len(body) == 36
    assert all("name" in entry and "faculty" in entry for entry in body)


def test_qualifications_include_catalogue_metadata(client):
    body = client.get("/qualifications").json()
    nursing = next(entry for entry in body if entry["code"] == "BSC-NUR")
    assert nursing["department"] == "Nursing Science"
    assert nursing["duration_years"] == 4
    assert nursing["admission_requirements"]


def test_subjects_are_connected_to_qualifications(client):
    body = client.get("/subjects/mathematics/qualifications").json()
    assert body
    assert any(entry["code"] == "BSC-NUR" for entry in body)


def test_subject_alias_finds_qualification_requirements(client):
    body = client.get("/subjects/physical%20science/qualifications").json()
    assert body
    assert any(entry["department"] == "Engineering" for entry in body)


# ---------------------------------------------------------------------------
# POST /chat - the happy path
# ---------------------------------------------------------------------------

def test_chat_returns_a_reply(client):
    response = client.post(
        "/chat", json={"message": "hello", "session_id": "api-hello"}
    )
    assert response.status_code == 200

    body = response.json()
    assert body["reply"] != ""
    assert body["intent"] == "greeting"
    assert body["session_id"] == "api-hello"


def test_chat_defaults_the_session_id(client):
    response = client.post("/chat", json={"message": "hello"})
    assert response.status_code == 200
    assert response.json()["session_id"] == "default"


def test_chat_serialises_recommendations_as_json(client):
    """Regression guard for a real trap: format_recommendations reads
    attributes off the Recommendation dataclasses, while the JSON response
    needs plain dictionaries. The conversion must therefore happen AFTER the
    reply is built. Converting first raises AttributeError; forgetting to
    convert at all raises "Object of type Recommendation is not JSON
    serializable". Both faults show up here."""
    response = client.post(
        "/chat", json={"message": STRONG_LEARNER, "session_id": "api-recs"}
    )
    assert response.status_code == 200

    recommendations = response.json()["recommendations"]
    assert recommendations != []

    first = recommendations[0]
    assert isinstance(first, dict)
    assert isinstance(first["eligible"], bool)
    assert isinstance(first["reasons"], list)
    assert isinstance(first["score"], (int, float))


def test_chat_returns_the_pipeline_trace(client):
    body = client.post(
        "/chat", json={"message": "hello", "session_id": "api-trace"}
    ).json()
    assert isinstance(body["trace"], list)
    assert body["trace"] != []


def test_chat_accepts_a_language_override(client):
    body = client.post(
        "/chat",
        json={"message": "hello", "session_id": "api-override", "language": "zu"},
    ).json()
    assert body["language"] == "zu"
    assert body["language_name"] == "isiZulu"


# ---------------------------------------------------------------------------
# POST /chat - invalid input must be rejected by the schema, not by our code
# ---------------------------------------------------------------------------

def test_empty_message_is_rejected(client):
    response = client.post("/chat", json={"message": "", "session_id": "api-bad"})
    assert response.status_code == 422


def test_missing_message_is_rejected(client):
    response = client.post("/chat", json={"session_id": "api-bad"})
    assert response.status_code == 422


def test_unsupported_language_code_is_rejected(client):
    """A frontend typo such as "zul" for "zu" must be reported as a mistake,
    not silently answered in English."""
    response = client.post(
        "/chat",
        json={"message": "hello", "session_id": "api-bad", "language": "zul"},
    )
    assert response.status_code == 422


def test_overlong_message_is_rejected(client):
    response = client.post(
        "/chat", json={"message": "a" * 2000, "session_id": "api-bad"}
    )
    assert response.status_code == 422


def test_wrong_type_for_message_is_rejected(client):
    response = client.post(
        "/chat", json={"message": 12345, "session_id": "api-bad"}
    )
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Sessions across separate HTTP requests
# ---------------------------------------------------------------------------

def test_marks_survive_between_requests(client):
    """The whole reason session_id exists: two separate HTTP requests must
    belong to one conversation."""
    client.post("/chat", json={"message": STRONG_LEARNER, "session_id": "api-mem"})
    body = client.post(
        "/chat", json={"message": "what can I study", "session_id": "api-mem"}
    ).json()

    assert body["subjects"]["mathematics"] == 78
    assert body["recommendations"] != []


def test_sessions_are_independent(client):
    client.post("/chat", json={"message": STRONG_LEARNER, "session_id": "api-a"})
    body = client.post(
        "/chat", json={"message": "what can I study", "session_id": "api-b"}
    ).json()

    assert body["subjects"] == {}


def test_deleting_a_session_forgets_the_marks(client):
    client.post("/chat", json={"message": STRONG_LEARNER, "session_id": "api-del"})

    deleted = client.delete("/chat/session/api-del")
    assert deleted.status_code == 200

    body = client.post(
        "/chat", json={"message": "what can I study", "session_id": "api-del"}
    ).json()
    assert body["subjects"] == {}


def test_deleting_an_unknown_session_is_not_an_error(client):
    """The caller asked for it to be gone, and it is gone."""
    response = client.delete("/chat/session/never-existed")
    assert response.status_code == 200


# ---------------------------------------------------------------------------
# The documentation endpoints the frontend group works from
# ---------------------------------------------------------------------------

def test_interactive_docs_are_served(client):
    assert client.get("/docs").status_code == 200


def test_openapi_schema_is_valid(client):
    body = client.get("/openapi.json").json()
    assert "/chat" in body["paths"]


@pytest.mark.parametrize("page", [
    "/pages/register.html", "/pages/login.html",
    "/pages/forgot-password.html", "/pages/dashboard.html",
])
def test_removed_account_pages_redirect_to_the_chatbot(client, page):
    """The site has no accounts. An old link or a cached page pointing at one
    of the removed pages must land on the chatbot, not a "not found" error."""
    response = client.get(page, follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/pages/chatbot.html"
