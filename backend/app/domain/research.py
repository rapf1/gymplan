"""Research randomization, study arms, and safety overrides (PRD L3, ETH-001..005).

Pure helpers:
* Stratified block allocation (sex x experience), 1:1 balance per block.
* ``statis`` arm disables FR-207 energy correction and FR-103 volume ramp,
  while EVERY safety rule (SAFE-005, SAFE-007, SAFE-008, etc.) stays active.
"""

from __future__ import annotations

import hashlib
import random
import secrets

SAFETY_REASONS = frozenset({"safe_005", "safe_007", "safe_008", "rujuk_ahli_gizi"})


def make_stratum(sex_bmr: str, experience_months: int) -> str:
    level = "pemula" if experience_months < 12 else "menengah"
    return f"{sex_bmr}:{level}"


def make_study_code() -> str:
    """ETH-004: opaque pseudonymous code separate from auth identifiers."""
    return f"GP-{secrets.token_hex(6).upper()}"


def generate_block_arm(
    *,
    stratum: str,
    position: int,
    seed: str,
    block_size: int = 4,
) -> str:
    """Deterministic server-side stratified block randomization (block size 4 or 6)."""
    if block_size not in (4, 6):
        raise ValueError("ukuran blok harus 4 atau 6")
    block_idx = position // block_size
    offset = position % block_size
    half = block_size // 2
    block = ["adaptif"] * half + ["statis"] * half
    digest = hashlib.sha256(f"{seed}:{stratum}:{block_idx}".encode()).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    rng.shuffle(block)
    return block[offset]


def apply_arm_to_correction(arm: str | None, delta_kcal: int, reason: str) -> tuple[int, str]:
    """PRD L3: static arm turns off FR-207 while keeping all SAFE rules active."""
    if arm == "statis" and reason not in SAFETY_REASONS:
        return 0, "statis"
    return delta_kcal, reason


def apply_arm_to_weekly_sets(
    arm: str | None, *, base_sets: int, adaptive_sets: int
) -> int:
    """PRD L3: static arm holds weekly volume at initial base sets (FR-103 off)."""
    if arm == "statis":
        return base_sets
    return adaptive_sets
