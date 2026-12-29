"""Clearance validity and re-screening triggers (SAFE-003, SAFE-004).

Pure date arithmetic, no I/O: the caller passes "today" so the result is
testable and the rule engine stays free of the system clock.
"""

from __future__ import annotations

import datetime as dt

CLEARANCE_MONTHS = 12  # SAFE-003
RESCREEN_GAP_DAYS = 90  # SAFE-004


def today_utc() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


def add_years(day: dt.date, years: int) -> dt.date:
    """Add years, clamping 29 February to the end of the month.

    Plain ``replace(year=...)`` raises on 2028-02-29 + 1 year, which would turn
    a legitimate clearance into a 500.
    """
    try:
        return day.replace(year=day.year + years)
    except ValueError:
        return day.replace(year=day.year + years, month=2, day=28)


def expiry_for(cleared_on: dt.date) -> dt.date:
    """SAFE-003: a clearance is valid for 12 months (i.e. one year)."""
    return add_years(cleared_on, CLEARANCE_MONTHS // 12)


def clearance_is_active(cleared_on: dt.date, today: dt.date) -> bool:
    """Valid up to and including the expiry date."""
    return today <= expiry_for(cleared_on)


def needs_rescreening(
    last_screened_on: dt.date,
    today: dt.date,
    *,
    new_symptom: bool,
    days_since_last_training: int | None = None,
) -> bool:
    """SAFE-004: annual, after a >90 day training gap, or on a reported symptom.

    The 90-day clause is a **training** gap -- the time since the last session --
    not the age of the screening. A user who took four months off must be
    re-screened before loading resumes even if they were screened last week;
    a user who trains continuously needs nothing new until the annual clause
    fires. Treating them as one clock made the rule fire for everyone who had
    been using the app for a season and never for the person it protects.
    """
    if new_symptom:
        return True
    if days_since_last_training is not None and days_since_last_training > RESCREEN_GAP_DAYS:
        return True
    return add_years(last_screened_on, 1) < today
