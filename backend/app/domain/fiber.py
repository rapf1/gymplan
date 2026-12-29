"""Fibre and water targets (FR-206, PRD E4 / AKG 2019).

Transcribed from the AKG table in PRD E4 [PEDOMAN]. Kept as data so the numbers
can be checked against the regulation without reading code paths.
"""

from __future__ import annotations

# age band -> (fibre pria, fibre wanita, water pria, water wanita)
AKG: tuple[tuple[int, int, int, int, int, int], ...] = (
    (19, 29, 37, 32, 2500, 2350),
    (30, 49, 36, 30, 2500, 2350),
    (50, 60, 30, 25, 2500, 2350),
)


def _band(age: int) -> tuple[int, int, int, int, int]:
    for low, high, fibre_m, fibre_f, water_m, water_f in AKG:
        if low <= age <= high:
            return fibre_m, fibre_f, water_m, water_f
    raise ValueError(f"usia {age} di luar rentang AKG dewasa 19-60")


def fiber_and_water(age: int, sex: str) -> tuple[int, int]:
    """(fibre grams, water millilitres) for an adult in the AKG table."""
    fibre_m, fibre_f, water_m, water_f = _band(age)
    if sex == "pria":
        return fibre_m, water_m
    return fibre_f, water_f