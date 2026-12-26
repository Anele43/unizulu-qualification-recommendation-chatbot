"""Read-only helpers for relationships in the imported academic catalogue."""

from core.recommender import load_qualifications


SUBJECT_ALIASES = {
    "physical science": "physical sciences",
}


def normalise_catalogue_subject(subject: str) -> str:
    """Return the subject spelling used by qualification requirements."""
    name = subject.strip().lower()
    return SUBJECT_ALIASES.get(name, name)


def qualifications_for_subject(subject: str) -> list[dict]:
    """Return catalogue qualifications that require the given subject."""
    requested = normalise_catalogue_subject(subject)
    matches = []

    for qualification in load_qualifications().get("qualifications", []):
        required = {
            normalise_catalogue_subject(name)
            for name in qualification.get("required_subjects", {})
        }
        if requested not in required:
            continue

        matches.append({
            "code": qualification["code"],
            "name": qualification["name"],
            "faculty": qualification["faculty_name"],
            "department": qualification.get("department"),
            "min_aps": qualification["min_aps"],
        })

    return matches