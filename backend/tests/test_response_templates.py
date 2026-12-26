"""
test_response_templates.py
==========================
Guards on responses.json, mainly its DRAFT isiZulu section.

The isiZulu wording itself cannot be tested by code - that needs a
first-language speaker. What can be tested is that the section is complete
and that no template has lost or invented a placeholder, which would print
"{aps}" to a learner or silently drop their APS from the sentence.
"""

import string

import pytest

from core.response_generator import load_templates, render

# isiZulu uses a bare number here where English uses "4 faculties".
SWAPPED = {"recommendation_all_eligible", "list_by_aps"}


def _fields(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


def test_every_english_template_has_an_isizulu_version():
    templates = load_templates()
    assert set(templates["en"]) == set(templates["zu"])


@pytest.mark.parametrize("key", sorted(load_templates()["en"]))
def test_isizulu_placeholders_match_english(key):
    templates = load_templates()
    expected = set().union(*(_fields(t) for t in templates["en"][key]))

    if key in SWAPPED:
        expected = (expected - {"faculties"}) | {"faculty_count"}

    for template in templates["zu"][key]:
        assert _fields(template) <= expected


def test_the_isizulu_section_is_marked_as_a_draft():
    """Project rule: AI-generated isiZulu must never look final."""
    assert "NOT VERIFIED" in load_templates()["zu_status"]


def test_isizulu_is_rendered_for_isizulu():
    assert render("greeting", "zu").startswith("Sawubona")


def test_a_missing_language_falls_back_to_english():
    assert render("thanks", "xh") in load_templates()["en"]["thanks"]


def test_an_isizulu_question_gets_an_isizulu_answer():
    from chatbot import ChatService

    result = ChatService().handle_message("Ngifaka kanjani isicelo?", session_id="t-zu-apply")

    assert result.language == "zu"
    assert "Izicelo zonyaka wokuqala" in result.reply
