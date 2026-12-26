"""
test_calculator.py
==================
The APS calculator page: POST /calculator and GET /calculator/subjects.

The most important property is agreement: the calculator page and the
chatbot must give a learner the same APS and the same programmes for the same
marks, because both are shown on the same site.
"""

import pytest
from fastapi.testclient import TestClient

from core.aps_calculator import calculate_aps
from core.recommender import recommend
from app import app


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client



MARKS = {
    "english": 68, "mathematics": 72, "physical sciences": 65,
    "life sciences": 70, "geography": 60, "isizulu": 75,
    "life orientation": 80,
}


def test_subjects_are_offered_once_each(client):
    subjects = client.get("/calculator/subjects").json()

    assert "mathematics" in subjects
    assert "physical sciences" in subjects
    # "physical science" is the same subject under another spelling.
    assert "physical science" not in subjects
    assert len(subjects) == len(set(subjects))


def test_the_aps_matches_the_aps_calculator(client):
    result = client.post("/calculator", json={"subjects": MARKS}).json()

    assert result["aps"] == calculate_aps(MARKS).total


def test_life_orientation_is_shown_but_not_counted(client):
    result = client.post("/calculator", json={"subjects": MARKS}).json()
    rows = {row["subject"]: row for row in result["subjects"]}

    assert rows["life orientation"]["counted"] is False
    assert rows["mathematics"]["counted"] is True


def test_every_qualifying_programme_is_listed_across_faculties(client):
    """The same programmes the chatbot would list for the same marks."""
    result = client.post("/calculator", json={"subjects": MARKS}).json()
    expected = {r.name for r in recommend(MARKS, [], limit=1000) if r.eligible}

    assert {p["name"] for p in result["qualify"]} == expected
    assert len({p["faculty"] for p in result["qualify"]}) > 1


def test_aps_only_programmes_carry_the_reason(client):
    result = client.post("/calculator", json={"subjects": MARKS}).json()

    for programme in result["aps_only"]:
        assert programme["min_aps"] <= result["aps"]
        assert programme["reasons"]


def test_no_programme_is_listed_twice(client):
    result = client.post("/calculator", json={"subjects": MARKS}).json()
    names = [p["name"] for p in result["qualify"] + result["aps_only"]]

    assert len(names) == len(set(names))


def test_the_alternative_spelling_is_accepted(client):
    marks = {"physical science": 65, "mathematics": 72, "english": 68}
    result = client.post("/calculator", json={"subjects": marks}).json()

    assert "physical sciences" in {row["subject"] for row in result["subjects"]}


@pytest.mark.parametrize("subjects", [
    {},
    {"mathematics": 101},
    {"mathematics": -1},
    {"basket weaving": 80},
])
def test_bad_marks_are_rejected(client, subjects):
    response = client.post("/calculator", json={"subjects": subjects})

    assert response.status_code == 422
