"""
test_recommender.py
===================
Automated tests for the recommendation engine.

NOTE: these tests run against the PLACEHOLDER data currently in
qualifications.json. When the group replaces it with real prospectus
data, the expected values here must be updated to match.

Run with:  python -m pytest -v
"""

from core.recommender import recommend


# A learner who comfortably qualifies for most things.
STRONG_LEARNER = {
    "mathematics": 72,
    "physical sciences": 65,
    "english": 68,
    "isizulu": 80,
    "life sciences": 58,
    "life orientation": 75,
}

# A learner who is short on points.
WEAK_LEARNER = {
    "mathematical literacy": 45,
    "english": 42,
    "history": 48,
    "life orientation": 55,
}


# ---------------------------------------------------------------------------
# Basic behaviour
# ---------------------------------------------------------------------------

def test_returns_results():
    assert len(recommend(STRONG_LEARNER)) > 0


def test_respects_limit():
    assert len(recommend(STRONG_LEARNER, limit=3)) == 3


def test_scores_never_exceed_100():
    for rec in recommend(STRONG_LEARNER, ["technology"]):
        assert rec.score <= 100


def test_scores_are_never_negative():
    for rec in recommend(WEAK_LEARNER):
        assert rec.score >= 0


# ---------------------------------------------------------------------------
# Ranking
# ---------------------------------------------------------------------------

def test_results_are_sorted_best_first():
    results = recommend(STRONG_LEARNER, ["technology"])
    scores = [r.score for r in results]
    assert scores == sorted(scores, reverse=True)


def test_eligible_ranked_above_ineligible():
    results = recommend(WEAK_LEARNER, limit=20)
    seen_ineligible = False
    for rec in results:
        if not rec.eligible:
            seen_ineligible = True
        elif seen_ineligible:
            raise AssertionError("an eligible result appeared after an ineligible one")


def test_interests_change_the_ranking():
    """A learner interested in technology should see Computer Science
    rank higher than the same learner with no stated interests."""
    with_interest = recommend(STRONG_LEARNER, ["technology", "problem solving"], limit=20)
    without = recommend(STRONG_LEARNER, [], limit=20)

    cs_with = next(r.score for r in with_interest if r.code == "BSC-CS")
    cs_without = next(r.score for r in without if r.code == "BSC-CS")

    assert cs_with > cs_without


def test_comfortable_margin_outranks_borderline():
    """Two qualifications the learner qualifies for should not tie
    purely because both were passed - margin must separate them."""
    results = recommend(STRONG_LEARNER, limit=20)
    education = next(r for r in results if r.code == "BED-FP")
    nursing = next(r for r in results if r.code == "BSC-NUR")

    # Education needs APS 26, Nursing needs 30. Same learner, so the
    # lower requirement should score higher on the APS component.
    assert education.score > nursing.score


# ---------------------------------------------------------------------------
# Eligibility and explanations
# ---------------------------------------------------------------------------

def test_weak_learner_is_not_eligible_for_everything():
    results = recommend(WEAK_LEARNER, limit=20)
    assert any(not r.eligible for r in results)


def test_every_result_explains_itself():
    """The chatbot must be able to tell a learner WHY, so no result
    may come back with an empty reasons list."""
    for rec in recommend(WEAK_LEARNER, limit=20):
        assert len(rec.reasons) > 0


def test_missing_subject_is_reported():
    """This learner has no mathematics, which Computer Science requires."""
    results = recommend(WEAK_LEARNER, limit=20)
    cs = next(r for r in results if r.code == "BSC-CS")
    assert "mathematics" in cs.missing_subjects
    assert cs.eligible is False


def test_aps_shortfall_is_reported():
    results = recommend(WEAK_LEARNER, limit=20)
    ineligible = [r for r in results if not r.eligible]
    assert any("APS" in " ".join(r.reasons) for r in ineligible)


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

def test_no_subjects_does_not_crash():
    results = recommend({}, limit=20)
    assert all(r.eligible is False for r in results)


def test_no_interests_does_not_crash():
    assert len(recommend(STRONG_LEARNER, None)) > 0

# ---------------------------------------------------------------------------
# Regression: subject keys must be normalised the same way everywhere
# ---------------------------------------------------------------------------

def test_untidy_subject_keys_are_not_reported_as_missing():
    """Bug: recommend() lowercased subject names while calculate_aps()
    lowercased AND stripped them. A subject written with a trailing space
    was therefore counted towards the APS total but still reported as a
    MISSING required subject - the learner was told they lacked a subject
    whose mark had just been added up."""
    tidy = recommend({"mathematics": 78, "english": 75}, limit=10)
    untidy = recommend({" Mathematics ": 78, "English": 75}, limit=10)

    by_code = {r.code: r for r in tidy}
    for result in untidy:
        assert result.missing_subjects == by_code[result.code].missing_subjects
        assert result.eligible == by_code[result.code].eligible
