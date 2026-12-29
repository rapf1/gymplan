"""Age eligibility, SAFE-001.

SAFE-001 is a hard product boundary: outside 19-60 the app refuses and stores
nothing. "Stores nothing" is the part that needs enforcing in code, so the
check is pure and the row is only written after it passes.
"""

from __future__ import annotations

import datetime as dt

MIN_AGE = 19
MAX_AGE = 60


def age_on(birth_date: dt.date, today: dt.date) -> int:
    """Whole years elapsed, counting the birthday only once it has occurred."""
    years = today.year - birth_date.year
    if (today.month, today.day) < (birth_date.month, birth_date.day):
        years -= 1
    return years


def is_eligible(birth_date: dt.date, today: dt.date) -> bool:
    """SAFE-001: in range or refused, with no third outcome.

    ``<= MAX_AGE`` is the upper bound that a 61-year-old must fail. It is
    written as its own comparison rather than folded into a single range so a
    future edit cannot silently drop one side (a 61-year-old born in 1965 also
    trips the lower bound, which is how the missing upper bound went unnoticed).
    """
    age = age_on(birth_date, today)
    if age < MIN_AGE:
        return False
    return age <= MAX_AGE
