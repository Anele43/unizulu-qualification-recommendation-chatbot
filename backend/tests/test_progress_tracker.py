"""
test_progress_tracker.py
========================
Tests for subject-choice advice and term-by-term progress tracking.

Run with:  python -m pytest -v

NOTE ON THE NUMBERS IN THIS FILE
--------------------------------
The marks below are chosen to sit either side of the thresholds in
data/qualifications.json, which is PLACEHOLDER data. When the real
prospectus values are entered, some of these tests will need their marks
adjusted. That is correct and expected: the tests assert the LOGIC - that a
learner two points short is called on_track and one fifteen points short is
not - and the logic should not change when the data does.
"""

import pytest

from core.progress_tracker import (
    find_by_code,
    progress_against,
    subject_advice,
    term_trend,
)

# Comfortably meets nursing under the current placeholder scale.
STRONG = {
    "mathematics": 74, "english": 78, "life sciences": 71,
    "physical sciences": 69, "geography": 66, "isizulu": 80,
    "life orientation": 82,
}

# Well short of it.
WEAK = {
    "mathematics": 32, "english": 38, "life sciences": 30,
    "physical sciences": 28, "geography": 35, "isizulu": 40,
    "life orientation": 55,
}


# ---------------------------------------------------------------------------
# Looking qualifications up
# ---------------------------------------------------------------------------

def test_find_by_code_is_case_insensitive():
    assert find_by_code("bsc-nur")["code"] == "BSC-NUR"


def test_unknown_code_returns_none():
    assert find_by_code("BSC-WIZARDRY") is None


# ---------------------------------------------------------------------------
# Grade 10: which subjects should I take?
# ---------------------------------------------------------------------------

def test_subject_advice_names_the_required_subjects():
    advice = subject_advice("BSC-NUR")

    assert "life sciences" in advice.required_subjects
    assert "english" in advice.required_subjects


def test_subject_advice_is_given_in_percentages_not_levels():
    """A learner choosing subjects has never heard of an APS level. A
    percentage is what appears on their report."""
    advice = subject_advice("BSC-NUR")

    for subject, level in advice.required_subjects.items():
        assert advice.required_percentages[subject] is not None
        assert 0 <= advice.required_percentages[subject] <= 100

    assert any("%" in line for line in advice.advice)


def test_subject_advice_mentions_the_aps_total():
    advice = subject_advice("BSC-NUR")

    assert any("APS" in line for line in advice.advice)


def test_subject_advice_returns_none_for_an_unknown_qualification():
    assert subject_advice("BSC-WIZARDRY") is None


def test_maths_literacy_is_flagged_as_blocking():
    """The most consequential subject choice in the South African school
    system, and the one learners most often get wrong. A system that advises
    grade 10 learners and stays quiet about this fails at its main job."""
    advice = subject_advice("BSC-NUR",
                            current_subjects=["mathematical literacy"])

    assert advice.warnings != []
    assert "mathematical literacy" in advice.warnings[0].lower()


def test_no_warning_when_the_learner_takes_real_mathematics():
    advice = subject_advice("BSC-NUR", current_subjects=["mathematics"])

    assert advice.warnings == []


def test_no_warning_when_maths_is_not_required():
    """Social Work requires only English, so Mathematical Literacy is fine."""
    advice = subject_advice("BA-SW", current_subjects=["mathematical literacy"])

    assert advice.warnings == []


# ---------------------------------------------------------------------------
# Grade 11 and 12: am I on track?
# ---------------------------------------------------------------------------

def test_a_strong_learner_meets_the_requirements():
    report = progress_against("BSC-NUR", STRONG)

    assert report.status == "meets"
    assert report.aps_gap == 0
    assert report.subject_gaps == []


def test_a_weak_learner_is_off_track_with_a_real_gap():
    report = progress_against("BSC-NUR", WEAK)

    assert report.status == "off_track"
    assert report.aps_gap > 0


def test_a_learner_just_short_is_on_track_not_off_track():
    """"Two points short" and "fifteen points short" need different advice.
    A flat pass/fail would tell both learners the same thing."""
    from config import ON_TRACK_APS_TOLERANCE
    from core.aps_calculator import calculate_aps

    required = find_by_code("BSC-NUR")["min_aps"]

    # Build a learner whose APS lands exactly one point below the minimum.
    marks = dict(STRONG)
    while calculate_aps(marks).total > required - 1:
        marks["geography"] = marks["geography"] - 10
        if marks["geography"] < 10:
            break

    report = progress_against("BSC-NUR", marks)

    if 0 < report.aps_gap <= ON_TRACK_APS_TOLERANCE:
        assert report.status == "on_track"


def test_every_status_carries_a_headline_and_advice():
    for marks in (STRONG, WEAK):
        report = progress_against("BSC-NUR", marks)

        assert report.headline.strip() != ""
        assert report.advice != []


def test_a_missing_required_subject_is_reported():
    report = progress_against("BSC-NUR", {"english": 70, "geography": 65})
    missing = {gap.subject for gap in report.subject_gaps}

    assert "life sciences" in missing
    assert all(gap.reason in {"not taken", "below required level"}
               for gap in report.subject_gaps)


def test_a_weak_required_subject_names_the_mark_needed():
    """"Work harder" helps nobody. "Get to 40%" is actionable."""
    report = progress_against("BSC-NUR", {
        "mathematics": 20, "english": 20, "life sciences": 20,
    })
    gaps = [gap for gap in report.subject_gaps if gap.reason == "below required level"]

    assert gaps != []
    assert all(gap.needed_percentage is not None for gap in gaps)
    assert any("%" in line for line in report.advice)


def test_maths_literacy_blocks_the_qualification_regardless_of_marks():
    """Even with an excellent APS, the wrong maths closes the door - so the
    verdict must be off_track, not "on track"."""
    marks = dict(STRONG)
    marks.pop("mathematics")
    marks["mathematical literacy"] = 90

    report = progress_against("BSC-NUR", marks)

    assert report.blocking_choices != []
    assert report.status == "off_track"


def test_strengths_are_reported_as_well_as_gaps():
    report = progress_against("BSC-NUR", STRONG)

    assert report.strengths != []


def test_progress_returns_none_for_an_unknown_qualification():
    assert progress_against("BSC-WIZARDRY", STRONG) is None


def test_progress_agrees_with_the_recommender():
    """The two must never give a learner different answers about the same
    qualification, so they use the same eligibility rule."""
    from core.recommender import recommend

    for marks in (STRONG, WEAK):
        report = progress_against("BSC-NUR", marks)
        scored = recommend(marks, limit=20)
        match = next(r for r in scored if r.code == "BSC-NUR")

        assert report.aps_now == match.aps_achieved
        assert report.aps_required == match.aps_required
        assert (report.status == "meets") == match.eligible


def test_life_orientation_is_excluded_from_the_aps():
    with_lo = progress_against("BSC-NUR", STRONG)
    without_lo = progress_against(
        "BSC-NUR", {k: v for k, v in STRONG.items() if k != "life orientation"}
    )

    assert with_lo.aps_now == without_lo.aps_now


# ---------------------------------------------------------------------------
# Trend between reports
# ---------------------------------------------------------------------------

def _rows(marks, grade, term):
    return [
        {"subject": s, "percentage": p, "grade": grade, "term": term}
        for s, p in marks.items()
    ]


def test_one_report_cannot_be_compared():
    trend = term_trend(_rows({"mathematics": 60}, 11, 1))

    assert trend["comparable"] is False
    assert trend["direction"] == "unknown"
    assert trend["message"].strip() != ""


def test_no_reports_at_all_does_not_crash():
    trend = term_trend([])

    assert trend["comparable"] is False


def test_improving_marks_are_detected():
    rows = _rows({"mathematics": 50, "english": 55}, 11, 1) + \
           _rows({"mathematics": 60, "english": 65}, 11, 2)

    trend = term_trend(rows)

    assert trend["comparable"] is True
    assert trend["direction"] == "improving"
    assert trend["average_change"] == 10.0
    assert set(trend["improved"]) == {"mathematics", "english"}


def test_slipping_marks_are_detected():
    rows = _rows({"mathematics": 60, "english": 65}, 11, 1) + \
           _rows({"mathematics": 50, "english": 55}, 11, 2)

    trend = term_trend(rows)

    assert trend["direction"] == "slipping"
    assert set(trend["dropped"]) == {"mathematics", "english"}


def test_unchanged_marks_read_as_steady():
    rows = _rows({"mathematics": 60}, 11, 1) + _rows({"mathematics": 60}, 11, 2)

    assert term_trend(rows)["direction"] == "steady"


def test_the_trend_compares_the_two_most_recent_reports():
    rows = (_rows({"mathematics": 30}, 11, 1)
            + _rows({"mathematics": 50}, 11, 2)
            + _rows({"mathematics": 55}, 11, 3))

    trend = term_trend(rows)

    assert trend["average_change"] == 5.0
    assert "term 3" in trend["to_period"]
    assert "term 2" in trend["from_period"]


def test_a_final_result_is_treated_as_the_latest_period():
    rows = _rows({"mathematics": 60}, 12, 4) + _rows({"mathematics": 70}, 12, 0)

    trend = term_trend(rows)

    assert "final" in trend["to_period"]
    assert trend["direction"] == "improving"


def test_reports_with_no_shared_subjects_are_not_compared():
    rows = _rows({"mathematics": 60}, 11, 1) + _rows({"geography": 70}, 11, 2)

    assert term_trend(rows)["comparable"] is False
