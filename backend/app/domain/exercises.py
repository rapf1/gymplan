"""Exercise catalog & substitution rules (FR-004, FR-005, FR-113, D-01).

Pure helpers shared between the catalog API (T-030), substitution/filtering
(T-031), and plan creation (POST /v1/plans) so media licensing, muscle naming,
and injury/equipment/level filtering live in one place.
"""

from __future__ import annotations

FORBIDDEN_MEDIA_MARKERS = ("free-exercise-db", "yuhonas/free-exercise-db")

MUSCLE_ALIASES: dict[str, str] = {
    "quads": "quadriceps",
}

MAX_SUBSTITUTES = 5  # FR-005


def canonical_muscle(name: str) -> str:
    """Normalise legacy engine muscle name ('quads') to PRD D1 ('quadriceps')."""
    cleaned = name.strip().lower()
    return MUSCLE_ALIASES.get(cleaned, cleaned)


def is_forbidden_media_url(url: str | None) -> bool:
    """D-01: images from free-exercise-db have unknown provenance and are banned."""
    if not url:
        return False
    lowered = url.lower()
    return any(marker in lowered for marker in FORBIDDEN_MEDIA_MARKERS)


def safe_media_url(url: str | None, license_note: str | None) -> str | None:
    """Return a media URL only when licensed, safe-scheme, and not banned (D-01)."""
    if not url or not license_note or is_forbidden_media_url(url):
        return None
    stripped = url.strip()
    lowered = stripped.lower()
    if lowered.startswith("https://"):
        return stripped
    # Same-origin relative path only: reject protocol-relative ('//') and '/\\'.
    if stripped.startswith("/") and not stripped.startswith(("//", "/\\")):
        return stripped
    return None


def allowed_levels(experience_months: int) -> frozenset[str]:
    """Beginners (<12 months) get beginner exercises; intermediate gets both."""
    if experience_months < 12:
        return frozenset({"pemula"})
    return frozenset({"pemula", "menengah"})


def filter_reasons(
    exercise: dict[str, object],
    *,
    equipment: set[str],
    experience_months: int,
    active_pain_areas: set[str],
) -> list[str]:
    """Explain which FR-113 filters reject ``exercise`` (empty list = allowed)."""
    reasons: list[str] = []
    if not exercise.get("reviewed_at"):
        reasons.append("belum_diperiksa")
    ex_equip = str(exercise.get("equipment", "")).strip().lower()
    if ex_equip not in equipment:
        reasons.append("alat")
    if str(exercise.get("level", "")) not in allowed_levels(experience_months):
        reasons.append("level")
    excluded = {str(area).strip().lower() for area in exercise.get("excluded_areas", ())}
    hit = sorted(excluded & active_pain_areas)
    if hit:
        reasons.append(f"cedera:{','.join(hit)}")
    return reasons
