"""
aps_calculator.py
=================
Converts high school percentages into APS (Admission Point Score).

South African universities do not work in percentages. They convert each
subject mark to a level from 1 to 7 (some scales go to 8), then add the
levels together to produce an APS total.

The conversion table lives in data/qualifications.json rather than
in this file, so the group can correct it without touching Python.

IMPORTANT: Life Orientation is normally excluded from the APS total, or
counted at reduced weight. Confirm UNIZULU's exact rule against the
prospectus and adjust EXCLUDED_SUBJECTS below.
"""

import json
from dataclasses import dataclass, field

from config import DATA_DIR

# Subjects that do not count towards the APS total.
# VERIFY THIS against the official UNIZULU prospectus.
EXCLUDED_SUBJECTS = {"life orientation"}

_qualifications_cache: dict | None = None


def load_data() -> dict:
    """Read qualifications.json once and keep it in memory."""
    global _qualifications_cache

    if _qualifications_cache is None:
        path = DATA_DIR / "qualifications.json"
        with open(path, encoding="utf-8") as f:
            _qualifications_cache = json.load(f)

    return _qualifications_cache


def percentage_to_level(percentage: float) -> int:
    """Convert one subject percentage into its APS level.

    Example:
        72  ->  7
        45  ->  4
    """
    # Clamp out-of-range input rather than crashing on a typo.
    if percentage < 0:
        percentage = 0
    if percentage > 100:
        percentage = 100

    scale = load_data()["aps_scale"]

    # JSON keys are always strings, so look up by the string form.
    return scale.get(str(int(percentage)), 1)


def level_to_minimum_percentage(level: int) -> int | None:
    """The lowest percentage that reaches a given APS level, or None.

    The reverse of percentage_to_level, and it exists because levels are not
    what learners think in. A qualification requiring "mathematics at level 4"
    means nothing to a grade 10 learner; "you need at least 40% for
    mathematics" is advice they can act on.

    Returns None for a level the scale never reaches, so a caller can say "we
    cannot work that out" instead of printing a wrong target.
    """
    scale = load_data()["aps_scale"]

    # Every percentage that reaches the required level; the lowest of them is
    # the threshold. Reading the scale rather than assuming the bands are ten
    # wide means a corrected scale corrects this answer too.
    reaching = [
        int(percentage)
        for percentage, mapped_level in scale.items()
        if mapped_level >= level
    ]

    return min(reaching) if reaching else None


@dataclass
class APSResult:
    """The outcome of an APS calculation."""

    total: int
    levels: dict = field(default_factory=dict)   # subject -> level
    excluded: list = field(default_factory=list)  # subjects left out


def calculate_aps(subjects: dict) -> APSResult:
    """Turn a dictionary of subject percentages into an APS total.

    Example:
        calculate_aps({"mathematics": 72, "english": 65})
        -> APSResult(total=13, levels={"mathematics": 7, "english": 6})

    Excluded subjects are still reported in `levels` so the learner can
    see them, but they are left out of `total`.
    """
    levels = {}
    excluded = []
    total = 0

    for subject, percentage in subjects.items():
        name = subject.lower().strip()
        level = percentage_to_level(percentage)
        levels[name] = level

        if name in EXCLUDED_SUBJECTS:
            excluded.append(name)
            continue

        total += level

    return APSResult(total=total, levels=levels, excluded=excluded)


# ===========================================================================
# Quick check
# ===========================================================================

if __name__ == "__main__":
    learner = {
        "mathematics": 72,
        "physical sciences": 65,
        "english": 68,
        "isiZulu": 80,
        "life sciences": 58,
        "life orientation": 75,
    }

    result = calculate_aps(learner)

    print("Subject levels")
    for subject, level in result.levels.items():
        mark = "(excluded)" if subject in result.excluded else ""
        print(f"   {subject:<20} level {level}  {mark}")

    print(f"\nAPS total: {result.total}")