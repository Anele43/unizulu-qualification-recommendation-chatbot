"""
recommender.py
==============
Matches a learner's subjects, marks and interests against the
qualifications UNIZULU offers.

SCORING APPROACH
----------------
Each qualification is scored out of 100 across three components:

    APS         (50)  does the learner meet the points requirement,
                      and by how comfortable a margin
    Subjects    (35)  do they have the required subjects at the
                      required levels
    Interests   (15)  does the field match what they said they enjoy

A qualification the learner does NOT qualify for is still returned, but
flagged as not eligible with the reason given. This is deliberate: a
learner who is two points short should be told that, not silently shown
nothing.
"""

import json
from dataclasses import dataclass, field

from config import DATA_DIR
from core.aps_calculator import calculate_aps, percentage_to_level

_data_cache: dict | None = None


def load_qualifications() -> dict:
    """Read qualifications.json once and keep it in memory."""
    global _data_cache

    if _data_cache is None:
        path = DATA_DIR / "qualifications.json"
        with open(path, encoding="utf-8") as f:
            _data_cache = json.load(f)

    return _data_cache


@dataclass
class Recommendation:
    """One qualification, scored against one learner."""

    code: str
    name: str
    faculty: str
    score: float                              # 0 - 100
    eligible: bool
    aps_required: int
    aps_achieved: int
    missing_subjects: list = field(default_factory=list)
    weak_subjects: list = field(default_factory=list)
    reasons: list = field(default_factory=list)


def _score_subjects(qualification: dict, levels: dict) -> tuple[float, list, list]:
    """Check required subjects and return (score out of 35, missing, weak)."""
    required = qualification.get("required_subjects", {})

    if not required:
        return 35.0, [], []

    missing = []
    weak = []
    met = 0

    for subject, min_level in required.items():
        subject = subject.lower()

        if subject not in levels:
            missing.append(subject)
            continue

        if levels[subject] < min_level:
            weak.append(f"{subject} (level {levels[subject]}, need {min_level})")
            continue

        met += 1

    score = (met / len(required)) * 35
    return score, missing, weak


def _score_interests(qualification: dict, interests: list) -> float:
    """Score how well the field matches stated interests, out of 15."""
    if not interests:
        return 0.0

    tags = [t.lower() for t in qualification.get("interests", [])]
    if not tags:
        return 0.0

    hits = sum(1 for interest in interests if interest.lower() in tags)
    return min(hits / len(tags), 1.0) * 15


def recommend(
    subjects: dict,
    interests: list | None = None,
    limit: int = 5,
) -> list[Recommendation]:
    """Score every qualification against one learner.

    Args:
        subjects:  {"mathematics": 72, "english": 65}
        interests: ["technology", "helping people"]
        limit:     how many results to return

    Returns recommendations sorted best-first. Eligible ones always
    come before ineligible ones.
    """
    interests = interests or []

    data = load_qualifications()
    aps = calculate_aps(subjects)

    # .strip() as well as .lower(), to match calculate_aps() exactly (see
    # aps_calculator.py). When the two disagreed, a subject written with a
    # trailing space counted towards the APS total but was still reported
    # as a MISSING required subject - the learner was told they lacked a
    # subject whose mark had just been added up.
    levels = {
        name.lower().strip(): percentage_to_level(mark)
        for name, mark in subjects.items()
    }

    results = []

    for qualification in data["qualifications"]:
        aps_required = qualification["min_aps"]

        # --- APS component, out of 50 -----------------------------------
        if aps.total >= aps_required:
            # Base 44 for meeting the requirement, plus up to 6 more for
            # a comfortable margin. Without this, every qualification the
            # learner qualifies for scores identically and the ranking
            # carries no information.
            margin = aps.total - aps_required
            aps_score = 44.0 + min(margin, 6)
        else:
            # Partial credit so a near-miss still ranks above a far-miss.
            shortfall = aps_required - aps.total
            aps_score = max(0.0, 50.0 - (shortfall * 5))

        # --- Subject component, out of 35 ------------------------------
        subject_score, missing, weak = _score_subjects(qualification, levels)

        # --- Interest component, out of 15 -----------------------------
        interest_score = _score_interests(qualification, interests)

        total_score = aps_score + subject_score + interest_score

        eligible = (
            aps.total >= aps_required
            and not missing
            and not weak
        )

        reasons = []
        if aps.total < aps_required:
            reasons.append(f"APS {aps.total}, needs {aps_required}")
        if missing:
            reasons.append(f"missing: {', '.join(missing)}")
        if weak:
            reasons.append(f"below required level: {', '.join(weak)}")
        if eligible:
            reasons.append("meets all requirements")

        results.append(
            Recommendation(
                code=qualification["code"],
                name=qualification["name"],
                faculty=qualification["faculty"],
                score=round(total_score, 1),
                eligible=eligible,
                aps_required=aps_required,
                aps_achieved=aps.total,
                missing_subjects=missing,
                weak_subjects=weak,
                reasons=reasons,
            )
        )

    # Eligible first, then by score. The minus sign sorts descending.
    results.sort(key=lambda r: (not r.eligible, -r.score))

    return results[:limit]


# ===========================================================================
# Quick check
# ===========================================================================

if __name__ == "__main__":
    learner_subjects = {
        "mathematics": 72,
        "physical sciences": 65,
        "english": 68,
        "isizulu": 80,
        "life sciences": 58,
        "life orientation": 75,
    }

    learner_interests = ["technology", "problem solving"]

    print(f"Subjects: {learner_subjects}")
    print(f"Interests: {learner_interests}")
    print()

    for rec in recommend(learner_subjects, learner_interests):
        status = "ELIGIBLE" if rec.eligible else "not yet"
        print(f"{rec.score:>5}  {status:<9} {rec.name}")
        print(f"         APS {rec.aps_achieved}/{rec.aps_required} - {'; '.join(rec.reasons)}")
        print()