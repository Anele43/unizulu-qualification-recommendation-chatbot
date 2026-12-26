"""
test_llm_service.py
===================
Tests for the Claude integration: rewording replies and the backup
intent classifier.

Run with:  python -m pytest -v

NOTHING HERE CALLS THE API
--------------------------
Not one test in this file makes a network request. A test suite that called a
paid API would be slow, would cost money, and would fail whenever the wifi
did.

What is actually worth testing is not the model's wording - which is different
every time and therefore untestable - but the two things our own code is
responsible for:

    1. The FACTS block contains everything true and nothing private.
    2. Every failure falls back to the template reply instead of breaking.

The second one is the reason the chatbot can be demonstrated on a bad
connection, so it is tested for every failure mode the SDK can raise.
"""

import pytest

from services import llm_service

SYSTEM_REPLY = (
    "Based on an APS of 28, here's what I found:\n\n"
    "Bachelor of Nursing Science\nNot yet: APS 28, needs 30"
)


# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------

def test_no_api_key_means_unavailable(monkeypatch):
    monkeypatch.setattr(llm_service, "LLM_ENABLED", True)
    monkeypatch.setattr(llm_service, "ANTHROPIC_API_KEY", "")

    available, reason = llm_service.is_available()

    assert available is False
    assert "API_KEY" in reason


def test_the_feature_can_be_switched_off_even_with_a_key(monkeypatch):
    """LLM_ENABLED=false in .env, for demonstrating offline or for proving the
    system does not depend on the network."""
    monkeypatch.setattr(llm_service, "LLM_ENABLED", False)
    monkeypatch.setattr(llm_service, "ANTHROPIC_API_KEY", "not-a-real-key")

    available, reason = llm_service.is_available()

    assert available is False
    assert "LLM_ENABLED" in reason


def test_a_key_plus_enabled_means_available(monkeypatch):
    monkeypatch.setattr(llm_service, "LLM_ENABLED", True)
    monkeypatch.setattr(llm_service, "ANTHROPIC_API_KEY", "not-a-real-key")

    available, _ = llm_service.is_available()

    assert available is True


def test_generate_returns_none_when_unavailable(monkeypatch):
    """The whole fallback contract in one line: None means "use the template"."""
    monkeypatch.setattr(llm_service, "LLM_ENABLED", False)

    assert llm_service.generate("hello", "{}", "en") is None


# ---------------------------------------------------------------------------
# The FACTS block - what goes to the API
# ---------------------------------------------------------------------------

def test_facts_include_the_system_reply_the_model_must_convey():
    """The strongest guarantee against invention: the model is handed the
    answer our own code produced and told to say the same things.

    Parsed as JSON rather than searched as text, because the facts block IS
    JSON - its newlines are escaped, so a substring check on the raw string
    would fail even when the reply is present.
    """
    import json

    facts = json.loads(
        llm_service.build_facts(system_reply=SYSTEM_REPLY, language="en")
    )

    assert facts["SYSTEM_REPLY"] == SYSTEM_REPLY


def test_facts_include_the_qualification_catalogue():
    facts = llm_service.build_facts(system_reply="x", language="en")

    assert "BSC-NUR" in facts
    assert "Bachelor of Nursing Science" in facts


def test_facts_carry_the_placeholder_data_warning():
    """So the model does not present invented APS numbers as definitive."""
    facts = llm_service.build_facts(system_reply="x", language="en")

    assert "PLACEHOLDER" in facts


def test_facts_carry_the_language_hint():
    facts = llm_service.build_facts(system_reply="x", language="zu")

    assert "isiZulu" in facts


def test_facts_include_the_learners_marks_and_aps():
    facts = llm_service.build_facts(
        system_reply="x", language="en",
        subjects={"mathematics": 61}, aps=28,
    )

    assert "mathematics" in facts
    assert "61" in facts
    assert "28" in facts


# ---------------------------------------------------------------------------
# Privacy - data minimisation
# ---------------------------------------------------------------------------

def test_the_first_name_is_sent():
    facts = llm_service.build_facts(
        system_reply="x", language="en", first_name="Sfundo",
    )

    assert "Sfundo" in facts


def test_build_facts_has_no_parameter_for_surname_or_email():
    """Data minimisation enforced by the function signature rather than by
    remembering. There is no way to pass a surname or an email to the API,
    because build_facts does not accept one.

    These learners are mostly under 18 and this is their academic record, so
    "we only send what the job needs" has to be structural, not a habit."""
    import inspect

    parameters = set(inspect.signature(llm_service.build_facts).parameters)

    assert "surname" not in parameters
    assert "email" not in parameters
    assert "learner_id" not in parameters
    assert "password" not in parameters


def test_a_surname_cannot_leak_through_the_learner_fields():
    facts = llm_service.build_facts(
        system_reply="x", language="en",
        first_name="Sfundo", grade=11,
        subjects={"mathematics": 61},
    )

    assert "Nxumalo" not in facts
    assert "@" not in facts.replace("www.unizulu.ac.za", "")


# ---------------------------------------------------------------------------
# The system prompt - the rules that keep the model honest
# ---------------------------------------------------------------------------

def test_the_system_prompt_forbids_inventing_requirements():
    prompt = llm_service.SYSTEM_PROMPT.lower()

    assert "only source of truth" in prompt
    assert "never" in prompt
    assert "prospectus" in prompt


def test_the_system_prompt_forbids_recalculating_our_numbers():
    prompt = llm_service.SYSTEM_PROMPT.lower()

    assert "recalculate" in prompt


def test_the_system_prompt_forbids_asking_for_personal_details():
    prompt = llm_service.SYSTEM_PROMPT.lower()

    assert "surname" in prompt
    assert "password" in prompt


# ---------------------------------------------------------------------------
# A fake Claude, so nothing here calls the real API
# ---------------------------------------------------------------------------

class FakeBlock:
    """One content block of a Claude reply."""

    def __init__(self, text):
        self.type = "text"
        self.text = text


class FakeResponse:
    """Just enough of an anthropic Message for our code."""

    def __init__(self, text=None, stop_reason="end_turn"):
        self.content = [FakeBlock(text)] if text is not None else []
        self.stop_reason = stop_reason


def _fake_client(monkeypatch, behaviour):
    """Point llm_service at a client whose messages.create() runs
    `behaviour(**kwargs)` - it may return a response or raise."""
    monkeypatch.setattr(llm_service, "LLM_ENABLED", True)
    monkeypatch.setattr(llm_service, "ANTHROPIC_API_KEY", "fake-claude-key")

    class FakeMessages:
        def create(self, **kwargs):
            return behaviour(**kwargs)

    class FakeClient:
        messages = FakeMessages()

    monkeypatch.setattr(llm_service, "_client", lambda: FakeClient())


def _capture(monkeypatch):
    """A client that records the request and then stops."""
    captured = {}

    def behaviour(**kwargs):
        captured.update(kwargs)
        raise RuntimeError("stop here - we only wanted the request")

    _fake_client(monkeypatch, behaviour)
    return captured


def _raising(monkeypatch, error):
    def behaviour(**_):
        raise error

    _fake_client(monkeypatch, behaviour)


def _returning(monkeypatch, response):
    _fake_client(monkeypatch, lambda **_: response)


def _last_user_text(captured):
    return captured["messages"][-1]["content"]


def _fake_http_response(status):
    """The SDK's status errors need the HTTP response they came from."""
    import httpx

    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return httpx.Response(status, request=request)


# ---------------------------------------------------------------------------
# Language gating and conversation history
# ---------------------------------------------------------------------------

def test_a_language_the_model_is_not_cleared_for_falls_back_to_english(monkeypatch):
    """LLM_REPLY_LANGUAGES is the switch for a group that has not had its
    live isiZulu replies checked by a first-language speaker."""
    captured = _capture(monkeypatch)
    monkeypatch.setattr(llm_service, "LLM_REPLY_LANGUAGES", {"en"})

    llm_service.generate("sawubona", "{}", "zu")

    assert "English" in _last_user_text(captured)
    assert "isiZulu" not in _last_user_text(captured)


def test_history_is_replayed_with_claude_roles(monkeypatch):
    """Claude only accepts "user" and "assistant"."""
    captured = _capture(monkeypatch)

    llm_service.generate("and the second one?", "{}", "en", history=[
        {"role": "learner", "message": "what can I study?"},
        {"role": "bot", "message": "Nursing or Education."},
    ])

    roles = [m["role"] for m in captured["messages"]]

    assert roles == ["user", "assistant", "user"]


def test_history_never_starts_with_the_chatbot(monkeypatch):
    """Claude rejects a conversation whose first message is not the user's."""
    captured = _capture(monkeypatch)

    llm_service.generate("hi", "{}", "en", history=[
        {"role": "bot", "message": "Welcome!"},
        {"role": "learner", "message": "what can I study?"},
    ])

    assert captured["messages"][0]["role"] == "user"


# ---------------------------------------------------------------------------
# Every failure must fall back, not break
# ---------------------------------------------------------------------------

def test_an_unexpected_error_falls_back(monkeypatch):
    """The broad catch exists for the demonstration: no failure of an optional
    feature should become a failed request in front of a marker."""
    _raising(monkeypatch, RuntimeError("something odd"))

    assert llm_service.generate("hello", "{}", "en") is None


def test_a_network_failure_falls_back(monkeypatch):
    import anthropic
    import httpx

    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    _raising(monkeypatch, anthropic.APIConnectionError(request=request))

    assert llm_service.generate("hello", "{}", "en") is None


def test_a_timeout_falls_back(monkeypatch):
    import anthropic
    import httpx

    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    _raising(monkeypatch, anthropic.APITimeoutError(request=request))

    assert llm_service.generate("hello", "{}", "en") is None


@pytest.mark.parametrize("error_name, status", [
    ("BadRequestError", 400),        # e.g. a wrong model id
    ("AuthenticationError", 401),    # a bad key
    ("PermissionDeniedError", 403),
    ("RateLimitError", 429),
    ("InternalServerError", 500),
])
def test_an_api_error_falls_back(monkeypatch, error_name, status):
    import anthropic

    error_class = getattr(anthropic, error_name)
    _raising(monkeypatch, error_class(
        "x", response=_fake_http_response(status), body=None,
    ))

    assert llm_service.generate("hello", "{}", "en") is None


def test_a_refusal_falls_back(monkeypatch):
    """Claude can decline a request. Rather than adding a second model to
    fall back to, we use the template reply we already have - simpler,
    instant, and always correct."""
    _returning(monkeypatch, FakeResponse(text="I can't", stop_reason="refusal"))

    assert llm_service.generate("hello", "{}", "en") is None


def test_a_reply_cut_off_by_the_token_limit_falls_back(monkeypatch):
    """A cut-off reply may have dropped a fact it was told to convey."""
    _returning(monkeypatch, FakeResponse(text="You should", stop_reason="max_tokens"))

    assert llm_service.generate("hello", "{}", "en") is None


def test_an_empty_reply_falls_back(monkeypatch):
    _returning(monkeypatch, FakeResponse(text=None))

    assert llm_service.generate("hello", "{}", "en") is None


def test_a_good_reply_is_returned(monkeypatch):
    _returning(monkeypatch, FakeResponse(
        text="You're two points short - push maths a little.",
    ))

    reply = llm_service.generate("am I on track?", "{}", "en")

    assert reply == "You're two points short - push maths a little."


def test_the_configured_model_is_the_one_requested(monkeypatch):
    """Guards against a stale model id sneaking in."""
    captured = _capture(monkeypatch)

    llm_service.generate("hello", "{}", "en")

    assert captured["model"] == llm_service.LLM_MODEL
    assert captured["max_tokens"] > 0
    # The system prompt must be sent on every call; it is what holds the rules.
    assert "only source of truth" in captured["system"].lower()


# ---------------------------------------------------------------------------
# The backup intent classifier
# ---------------------------------------------------------------------------

def test_the_classifier_is_off_without_a_key(monkeypatch):
    monkeypatch.setattr(llm_service, "LLM_ENABLED", True)
    monkeypatch.setattr(llm_service, "ANTHROPIC_API_KEY", "")

    assert llm_service.classify_intent("how do i apply") is None


def test_the_classifier_can_be_switched_off_on_its_own(monkeypatch):
    """LLM_INTENT_BACKUP=false keeps the rewording but shows the marker what
    the Python classifier does unaided."""
    _returning(monkeypatch, FakeResponse(text="ask_how_to_apply"))
    monkeypatch.setattr(llm_service, "LLM_INTENT_BACKUP", False)

    assert llm_service.classify_intent("how do i apply") is None


def test_the_classifier_accepts_one_of_our_intent_names(monkeypatch):
    _returning(monkeypatch, FakeResponse(text="ask_how_to_apply"))

    assert llm_service.classify_intent("hw do i aply") == "ask_how_to_apply"


def test_the_classifier_tidies_quotes_and_full_stops(monkeypatch):
    _returning(monkeypatch, FakeResponse(text=' "ask_how_to_apply". '))

    assert llm_service.classify_intent("hw do i aply") == "ask_how_to_apply"


def test_the_classifier_rejects_an_invented_intent(monkeypatch):
    """Claude may only choose from OUR list. An intent with no handler would
    otherwise reach the routing table."""
    _returning(monkeypatch, FakeResponse(text="order_pizza"))

    assert llm_service.classify_intent("do you sell pizza") is None


def test_the_classifier_rejects_a_sentence(monkeypatch):
    _returning(monkeypatch, FakeResponse(
        text="I think this is ask_how_to_apply because they want to apply.",
    ))

    assert llm_service.classify_intent("hw do i aply") is None


def test_fallback_from_the_classifier_means_no_answer(monkeypatch):
    _returning(monkeypatch, FakeResponse(text="fallback"))

    assert llm_service.classify_intent("do you sell pizza") is None


def test_the_classifier_falls_back_on_an_api_failure(monkeypatch):
    _raising(monkeypatch, RuntimeError("no network"))

    assert llm_service.classify_intent("hw do i aply") is None


def test_the_classifier_is_shown_our_intents_and_only_the_message(monkeypatch):
    """Privacy: the classifier gets the learner's message and nothing else -
    no name, no marks. And the menu is read from the corpus, so Claude sees
    exactly the intents the chatbot can handle."""
    captured = _capture(monkeypatch)

    llm_service.classify_intent("hw do i aply")

    sent = _last_user_text(captured)

    assert "ask_how_to_apply" in sent
    assert "greeting" in sent
    assert "hw do i aply" in sent
    assert len(captured["messages"]) == 1
    assert captured["max_tokens"] == llm_service.LLM_CLASSIFIER_MAX_TOKENS
