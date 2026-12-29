"""Clearance validity and re-screening triggers (SAFE-003, SAFE-004).

Pure date arithmetic, no I/O: the caller passes "today" so the result is
testable and the rule engine stays free of the system clock.
"""

from __future__ import annotations

import datetime as dt

CLEARANCE_MONTHS = 12  # SAFE-003
RESCREEN_GAP_DAYS = 90  # SAFE-004


def today_utc() -> dt.date:
    return dt.date.today()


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
    last_screened_on: dt.date, today: dt.date, *, new_symptom: bool
) -> bool:
    """SAFE-004: annual, after a >90 day gap, or whenever a symptom is reported.

    The annual rule fires once the screening is a full year old *plus a day*,
    i.e. ``last + 1 year < today``; on the exact anniversary the screening is
    still current, which is what the 90-day rule would wrongly override
    otherwise (365 days > 90).
    """
    if new_symptom:
        return True
    if add_years(last_screened_on, 1) < today:
        return True
    return (today - last_screened_on).days > RESCREEN_GAP_DAYS
