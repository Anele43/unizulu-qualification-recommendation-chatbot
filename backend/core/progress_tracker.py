"""
progress_tracker.py
===================
Answers two questions the recommender cannot:

    GRADE 10  "I want to be a nurse. Which subjects should I take?"
    GRADE 11+ "Here are this term's marks. Am I still on track for nursing?"

WHY THIS IS A SEPARATE MODULE FROM recommender.py
-------------------------------------------------
The recommender answers "what could I study, given these marks?" - it looks at
every qualification and ranks them. This module answers the opposite question:
"given ONE qualification I have already chosen, how am I doing?"

They use the same data and the same APS rules, but they are different
questions with different outputs, and a learner in grade 10 has no marks for
the recommender to rank anything with.

EVERY NUMBER HERE IS DETERMINISTIC
----------------------------------
No language model is involved in this file. Verdicts, gaps and targets are
computed from qualifications.json and the learner's own marks. The language
model in services/llm_service.py is handed these results to phrase; it is
never asked to work them out. That is what stops the chatbot from inventing
an entry requirement, and it is the single most important architectural line
in the project.
"""

from dataclasses import dataclass, field

from config import ON_TRACK_APS_TOLERANCE
from core.aps_calculator import (
    calculate_aps,
    level_to_minimum_percentage,
    percentage_to_level,
)
from core.recommender import load_qualifications

# Subjects that look like a pair but are not interchangeable. A learner who
# takes the second one cannot meet a requirement for the first.
#
# This is the single most consequential subject choice in the South African
# school system and the one learners most often get wrong: Mathematical
# Literacy is not accepted where Mathematics is required, which closes the
# door on most science, engineering and commerce degrees. A system that
# advises grade 10 learners and stays quiet about this would be failing at
# its main job.
NOT_A_SUBSTITUTE = {
    "mathematics": "mathematical literacy",
}

# Subjects a learner cannot be taking at the same time. Derived from the table
# above so there is one place to add a pair.
#
# This matters when reading marks out of the database. A learner who took
# Mathematics in term 2 and switched to Mathematical Literacy in term 3 has
# rows for both, and treating that as "has both subjects" would silently
# satisfy a Mathematics requirement they no longer meet - the exact mistake
# this whole feature exists to catch. See repository.latest_marks.
MUTUALLY_EXCLUSIVE = {
    subject: alternative for subject, alternative in NOT_A_SUBSTITUTE.items()
} | {
    alternative: subject for subject, alternative in NOT_A_SUBSTITUTE.items()
}


# ===========================================================================
# What this module returns
# ===========================================================================

@dataclass
class SubjectGap:
    """One required subject the learner has not yet met."""

    subject: str
    required_level: int
    current_level: int | None          # None when they are not taking it
    current_percentage: int | None
    needed_percentage: int | None      # the mark that would reach the level
    reason: str                        # "not taken" or "below required level"


@dataclass
class ProgressReport:
    """How one learner is doing against one qualification."""

    qualification_code: str
    qualification_name: str
    faculty: str

    aps_now: int
    aps_required: int
    aps_gap: int                       # positive means short by this much

    status: str                        # meets | on_track | needs_work | off_track
    headline: str                      # one plain sentence

    subject_gaps: list = field(default_factory=list)
    blocking_choices: list = field(default_factory=list)
    strengths: list = field(default_factory=list)
    advice: list = field(default_factory=list)


@dataclass
class SubjectAdvice:
    """Which subjects a learner should take for a qualification."""

    qualification_code: str
    qualification_name: str
    faculty: str
    aps_required: int
    required_subjects: dict = field(default_factory=dict)      # subject -> level
    required_percentages: dict = field(default_factory=dict)   # subject -> percentage
    recommended_subjects: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    advice: list = field(default_factory=list)


# ===========================================================================
# Finding a qualification in the data
# ===========================================================================

def find_by_code(qualification_code: str) -> dict | None:
    """Look up one qualification row by its code, e.g. "BSC-NUR"."""
    code = qualification_code.strip().upper()

    for qualification in load_qualifications().get("qualifications", []):
        if qualification["code"].upper() == code:
            return qualification

    return None


def _faculty_name(faculty_id: str) -> str:
    """Expand a faculty id into its printed name."""
    for faculty in load_qualifications().get("faculties", []):
        if faculty["id"] == faculty_id:
            return faculty["name"]

    return faculty_id


# ===========================================================================
# PART 1: Grade 10 - which subjects should I take?
# ===========================================================================

def subject_advice(
    qualification_code: str,
    current_subjects: list | None = None,
) -> SubjectAdvice | None:
    """Say which subjects lead to a qualification, in percentages.

    Args:
        qualification_code: e.g. "BSC-NUR".
        current_subjects:   subjects the learner has already chosen or is
                            taking, if they told us. Used to warn about a
                            choice that would block them.

    Returns None for an unknown code, so the caller can say so rather than
    inventing requirements.
    """
    qualification = find_by_code(qualification_code)

    if qualification is None:
        return None

    current = [subject.strip().lower() for subject in (current_subjects or [])]
    required = {
        subject.lower(): level
        for subject, level in qualification.get("required_subjects", {}).items()
    }

    # Levels are meaningless to a learner choosing subjects. Percentages are
    # what appears on their report, so the advice is given in percentages.
    percentages = {
        subject: level_to_minimum_percentage(level)
        for subject, level in required.items()
    }

    warnings = []
    advice = []

    for subject, level in required.items():
        needed = percentages.get(subject)
        target = f"at least {needed}%" if needed is not None else f"level {level}"
        advice.append(f"Take {subject} and aim for {target}.")

        # The Mathematics / Mathematical Literacy trap.
        substitute = NOT_A_SUBSTITUTE.get(subject)
        if substitute and substitute in current:
            warnings.append(
                f"You are taking {substitute}, but {qualification['name']} "
                f"requires {subject}. {substitute.title()} is not accepted in "
                f"its place. If you still can, change to {subject} - this is "
                "very hard to fix after grade 10."
            )

    recommended = [
        subject.lower() for subject in qualification.get("recommended_subjects", [])
    ]

    if recommended:
        advice.append(
            "Not required, but they help: " + ", ".join(recommended) + "."
        )

    advice.append(
        f"You also need an overall APS of {qualification['min_aps']}, which "
        "comes from your best six subjects excluding Life Orientation. Strong "
        "marks in every subject matter, not only the required ones."
    )

    return SubjectAdvice(
        qualification_code=qualification["code"],
        qualification_name=qualification["name"],
        faculty=_faculty_name(qualification["faculty"]),
        aps_required=qualification["min_aps"],
        required_subjects=required,
        required_percentages=percentages,
        recommended_subjects=recommended,
        warnings=warnings,
        advice=advice,
    )


# ===========================================================================
# PART 2: Grade 11 and 12 - am I still on track?
# ===========================================================================

def _classify(aps_gap: int, subject_gaps: list, blocking: list) -> tuple[str, str]:
    """Decide the verdict and its one-sentence headline.

    Four outcomes rather than pass/fail, because "two points short" and
    "fifteen points short" need different advice, and a learner who is
    already there needs to hear that too.
    """
    if blocking:
        return (
            "off_track",
            "Your subject choice currently blocks this qualification, so that "
            "needs sorting out before the marks matter.",
        )

    if aps_gap <= 0 and not subject_gaps:
        return (
            "meets",
            "You are meeting the requirements for this qualification right now. "
            "Keep it up.",
        )

    if aps_gap <= 0 and subject_gaps:
        return (
            "needs_work",
            "Your APS is high enough, but one or more required subjects are "
            "still below the level needed.",
        )

    if aps_gap <= ON_TRACK_APS_TOLERANCE:
        return (
            "on_track",
            f"You are {aps_gap} APS point{'s' if aps_gap != 1 else ''} short, "
            "which is close. A few percent in one or two subjects would do it.",
        )

    return (
        "off_track",
        f"You are {aps_gap} APS points short. That is a real gap, and it will "
        "take steady work over the next terms rather than one good test.",
    )


def progress_against(
    qualification_code: str,
    subjects: dict,
) -> ProgressReport | None:
    """Measure one learner's marks against one qualification.

    Args:
        qualification_code: e.g. "BSC-NUR".
        subjects:           {"mathematics": 68, "english": 72}

    Returns None for an unknown code.

    Eligibility is decided the same way recommender.py decides it - APS at or
    above the minimum, and every required subject at or above its level - so
    the two can never give a learner different answers about the same
    qualification.
    """
    qualification = find_by_code(qualification_code)

    if qualification is None:
        return None

    marks = {name.strip().lower(): mark for name, mark in subjects.items()}
    aps = calculate_aps(marks)
    levels = {name: percentage_to_level(mark) for name, mark in marks.items()}

    aps_required = qualification["min_aps"]
    aps_gap = max(0, aps_required - aps.total)

    required = {
        subject.lower(): level
        for subject, level in qualification.get("required_subjects", {}).items()
    }

    subject_gaps = []
    blocking_choices = []
    strengths = []

    for subject, needed_level in required.items():
        needed_percentage = level_to_minimum_percentage(needed_level)

        if subject not in levels:
            # Are they taking something that cannot substitute for it?
            substitute = NOT_A_SUBSTITUTE.get(subject)

            if substitute and substitute in levels:
                blocking_choices.append(
                    f"{qualification['name']} requires {subject}, and you are "
                    f"taking {substitute}. {substitute.title()} is not accepted "
                    f"in its place."
                )
                continue

            subject_gaps.append(
                SubjectGap(
                    subject=subject,
                    required_level=needed_level,
                    current_level=None,
                    current_percentage=None,
                    needed_percentage=needed_percentage,
                    reason="not taken",
                )
            )
            continue

        if levels[subject] < needed_level:
            subject_gaps.append(
                SubjectGap(
                    subject=subject,
                    required_level=needed_level,
                    current_level=levels[subject],
                    current_percentage=marks[subject],
                    needed_percentage=needed_percentage,
                    reason="below required level",
                )
            )
            continue

        strengths.append(
            f"{subject} is at level {levels[subject]}, "
            f"above the level {needed_level} needed"
        )

    status, headline = _classify(aps_gap, subject_gaps, blocking_choices)

    # Concrete, per-subject advice. "Work harder" helps nobody; "push
    # mathematics from 55% to 60%" is something a learner can actually do.
    advice = []

    for gap in subject_gaps:
        if gap.reason == "not taken":
            advice.append(
                f"You are not taking {gap.subject}, which this qualification "
                f"requires at level {gap.required_level}"
                + (f" (about {gap.needed_percentage}%)." if gap.needed_percentage else ".")
            )
        else:
            target = (
                f" - that means getting to about {gap.needed_percentage}%"
                if gap.needed_percentage is not None
                else ""
            )
            advice.append(
                f"{gap.subject.title()} is {gap.current_percentage}% "
                f"(level {gap.current_level}), and level {gap.required_level} "
                f"is required{target}."
            )

    if aps_gap > 0:
        advice.append(
            f"Your APS is {aps.total} and this qualification needs "
            f"{aps_required}. Every subject except Life Orientation counts, so "
            "improving your weakest subjects lifts it fastest."
        )

    if status == "meets":
        advice.append(
            "Nothing needs fixing for this qualification. Holding these marks "
            "through to your final results is the whole job now."
        )

    return ProgressReport(
        qualification_code=qualification["code"],
        qualification_name=qualification["name"],
        faculty=_faculty_name(qualification["faculty"]),
        aps_now=aps.total,
        aps_required=aps_required,
        aps_gap=aps_gap,
        status=status,
        headline=headline,
        subject_gaps=subject_gaps,
        blocking_choices=blocking_choices,
        strengths=strengths,
        advice=advice,
    )


def term_trend(marks_by_period: list) -> dict:
    """Compare the two most recent reports and say which way marks are going.

    `marks_by_period` is the output of repository.get_marks() - rows carrying
    subject, percentage, grade and term.

    Returns per-subject movement plus an overall direction. This is what makes
    the tracking feel like tracking: "you are 2 points short" is a snapshot,
    "you were 4 short last term and are 2 short now" is progress.
    """
    periods: dict = {}

    for row in marks_by_period:
        key = (row["grade"], row["term"])
        periods.setdefault(key, {})[row["subject"]] = row["percentage"]

    # Newest first, with a final result (term 0) counting as after term 4.
    ordered = sorted(
        periods.keys(),
        key=lambda key: (key[0], 5 if key[1] == 0 else key[1]),
        reverse=True,
    )

    if len(ordered) < 2:
        return {
            "comparable": False,
            "message": (
                "This is your first captured report, so there is nothing to "
                "compare it against yet. Add next term's marks and I can show "
                "you which way you are moving."
            ),
            "changes": {},
            "direction": "unknown",
        }

    current_key, previous_key = ordered[0], ordered[1]
    current, previous = periods[current_key], periods[previous_key]

    changes = {
        subject: current[subject] - previous[subject]
        for subject in current
        if subject in previous
    }

    if not changes:
        return {
            "comparable": False,
            "message": (
                "Your two most recent reports have no subjects in common, so "
                "I cannot compare them."
            ),
            "changes": {},
            "direction": "unknown",
        }

    average = sum(changes.values()) / len(changes)

    if average >= 1:
        direction = "improving"
    elif average <= -1:
        direction = "slipping"
    else:
        direction = "steady"

    improved = sorted(
        (s for s, change in changes.items() if change > 0),
        key=lambda s: changes[s],
        reverse=True,
    )
    dropped = sorted(
        (s for s, change in changes.items() if change < 0),
        key=lambda s: changes[s],
    )

    return {
        "comparable": True,
        "from_period": f"Grade {previous_key[0]} "
                       + ("final" if previous_key[1] == 0 else f"term {previous_key[1]}"),
        "to_period": f"Grade {current_key[0]} "
                     + ("final" if current_key[1] == 0 else f"term {current_key[1]}"),
        "changes": changes,
        "average_change": round(average, 1),
        "direction": direction,
        "improved": improved,
        "dropped": dropped,
        "message": {
            "improving": f"Your marks are up an average of {average:.1f}% "
                         "since your last report.",
            "slipping": f"Your marks are down an average of {abs(average):.1f}% "
                        "since your last report.",
            "steady": "Your marks are roughly where they were last report.",
        }[direction],
    }


# ===========================================================================
# Quick check
# ===========================================================================

if __name__ == "__main__":
    print("=" * 72)
    print("GRADE 10: a learner who wants to do nursing")
    print("=" * 72)
    advice = subject_advice("BSC-NUR")
    print(f"{advice.qualification_name} ({advice.faculty})")
    print(f"APS needed: {advice.aps_required}")
    for line in advice.advice:
        print(f"   - {line}")

    print()
    print("=" * 72)
    print("GRADE 10: the same learner, but taking maths literacy")
    print("=" * 72)
    advice = subject_advice("BSC-NUR", current_subjects=["mathematical literacy",
                                                         "life sciences"])
    for warning in advice.warnings:
        print(f"   WARNING: {warning}")

    print()
    print("=" * 72)
    print("GRADE 11: term by term against nursing")
    print("=" * 72)

    term_one = {"mathematics": 52, "english": 64, "life sciences": 55,
                "physical sciences": 50, "geography": 58, "isizulu": 70,
                "life orientation": 72}
    term_two = {"mathematics": 61, "english": 70, "life sciences": 64,
                "physical sciences": 58, "geography": 65, "isizulu": 74,
                "life orientation": 78}

    for label, marks in [("Term 1", term_one), ("Term 2", term_two)]:
        report = progress_against("BSC-NUR", marks)
        print(f"\n{label}: APS {report.aps_now}/{report.aps_required} "
              f"-> {report.status.upper()}")
        print(f"   {report.headline}")
        for line in report.advice:
            print(f"   - {line}")

    print()
    print("=" * 72)
    print("TREND between the two terms")
    print("=" * 72)
    rows = (
        [{"subject": s, "percentage": p, "grade": 11, "term": 1}
         for s, p in term_one.items()]
        + [{"subject": s, "percentage": p, "grade": 11, "term": 2}
           for s, p in term_two.items()]
    )
    trend = term_trend(rows)
    print(f"{trend['from_period']} -> {trend['to_period']}: {trend['direction']}")
    print(f"   {trend['message']}")
    print(f"   improved: {trend['improved']}")
    print(f"   dropped:  {trend['dropped']}")
