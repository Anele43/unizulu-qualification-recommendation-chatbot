"""
aps_service.py
==============
The APS calculator page: marks in, APS and matching programmes out.

No account and no conversation - a learner picks their subjects, types their
percentages and gets an answer. Every number comes from the same code the
chatbot uses (aps_calculator for the APS, recommender for eligibility), so the
calculator page and the chatbot can never disagree about the same marks.
"""

from core.aps_calculator import EXCLUDED_SUBJECTS, calculate_aps
from core.catalogue import normalise_catalogue_subject
from core.recommender import load_qualifications, recommend
from db import repository


def calculator_subjects() -> list[str]:
    """The subjects a learner can pick, each spelled once.

    The system knows some subjects under two spellings ("physical science"
    and "physical sciences"). A drop-down listing both would let a learner
    enter the same subject twice, so each is folded to the catalogue's own
    spelling - the one the programme requirements use.
    """
    return sorted({normalise_catalogue_subject(s) for s in repository.known_subjects()})


def calculate(marks: dict[str, int]) -> dict:
    """Work out the APS for `marks` and every programme it leads to.

    `marks` is {subject: percentage}. Returns the APS, each subject's level,
    and two lists of programmes:

        qualify   the APS and every subject requirement are met
        aps_only  the APS is enough, but a subject requirement is not met -
                  shown with the reason, because "you are one subject away"
                  is worth knowing
    """
    subjects = {
        normalise_catalogue_subject(name): int(percentage)
        for name, percentage in marks.items()
    }

    aps = calculate_aps(subjects)
    data = load_qualifications()
    by_code = {q["code"]: q for q in data.get("qualifications", [])}
    faculties = {f["id"]: f["name"] for f in data.get("faculties", [])}

    scored = recommend(subjects, [], limit=len(by_code))

    qualify, aps_only, seen = [], [], set()

    for result in scored:
        # The catalogue lists a few programmes twice; show each name once.
        if result.name in seen:
            continue
        seen.add(result.name)

        row = by_code.get(result.code, {})
        entry = {
            "code": result.code,
            "name": result.name,
            "faculty": row.get("faculty"),
            "faculty_name": faculties.get(row.get("faculty"), row.get("faculty_name")),
            "min_aps": result.aps_required,
            "duration_years": row.get("duration_years"),
        }

        if result.eligible:
            qualify.append(entry)
        elif aps.total >= result.aps_required:
            aps_only.append({**entry, "reasons": result.reasons})

    return {
        "aps": aps.total,
        "subjects": [
            {
                "subject": name,
                "percentage": subjects[name],
                "level": aps.levels[name],
                "counted": name not in EXCLUDED_SUBJECTS,
            }
            for name in subjects
        ],
        "faculty_order": [f["id"] for f in data.get("faculties", [])],
        "qualify": qualify,
        "aps_only": aps_only,
    }
