"""T-024: two-weekly correction (FR-011, FR-207, SAFE-007, SAFE-008), TC-011."""

from __future__ import annotations

# ------------------------------------------------------------------ UT-13..UT-16


def test_ut_13_slow_loss_gives_minus_100():
    """UT-13: fat loss, -0.1%/week, complete data -> -100 kcal."""
    from app.engine.nutrition import correction

    delta, reason = correction("turun_lemak", -0.1, 0, 3, 3, 14)
    assert (delta, reason) == (-100, "ok")


def test_ut_14_fast_loss_overrides_compliance_and_cap():
    """UT-14: -1.2%/week, compliance only 5 days, cumulative -300 -> +200 (SAFE-008)."""
    from app.engine.nutrition import correction

    delta, reason = correction("turun_lemak", -1.2, -300, 3, 3, 5)
    assert (delta, reason) == (200, "safe_008"), "SAFE-008 mengalahkan kepatuhan dan batas"


def test_ut_15_cumulative_cap_routes_to_dietitian():
    """UT-15: cumulative -300 and -0.1%/week -> 0 with a dietitian referral."""
    from app.engine.nutrition import correction

    delta, reason = correction("turun_lemak", -0.1, -300, 3, 3, 14)
    assert (delta, reason) == (0, "rujuk_ahli_gizi")


def test_ut_16_too_few_weighins_gives_no_correction():
    """UT-16: only 2 weigh-ins in the first week -> 0."""
    from app.engine.nutrition import correction

    assert correction("turun_lemak", -0.1, 0, 2, 3, 14) == (0, "data_kurang")


# ------------------------------------------------------------------ TC-011


def test_tc_011_rate_0_1_percent_yields_minus_100_via_api(fresh_db):
    """TC-011: through the API, a 0.1%/week loss produces a -100 kcal correction."""
    from app.domain.correction import evaluate_correction

    result = evaluate_correction(
        goal="turun_lemak",
        week1={"weighins": [70.0, 70.1, 70.0]},
        week2={"weighins": [69.9, 69.9, 69.8]},
        days_followed=14,
        cumulative=0,
        sex="wanita",
        current_kcal=1790,
    )
    assert result.correction_kcal == -100
    assert result.reason == "ok"
    assert result.new_kcal == 1690


# ------------------------------------------------------- SAFE-007 / SAFE-008


def test_safe_007_bmi_under_18_5_stops_the_deficit():
    """SAFE-007: BMI from the 7-day average under 18,5 stops the deficit."""
    from app.domain.correction import evaluate_correction

    result = evaluate_correction(
        goal="turun_lemak",
        week1={"weighins": [44.0, 44.0, 44.1]},
        week2={"weighins": [43.9, 43.8, 43.8]},
        days_followed=14,
        cumulative=0,
        sex="wanita",
        current_kcal=1200,
        height_cm=155,
    )
    assert result.correction_kcal == 0
    assert result.reason == "safe_007"
    assert "18,5" in result.message


def test_safe_008_adds_200_even_when_cumulative_would_exceed_300():
    """SAFE-008: >1%/week loss raises 200 kcal regardless of the cumulative cap."""
    from app.domain.correction import evaluate_correction

    result = evaluate_correction(
        goal="turun_lemak",
        week1={"weighins": [70.0, 70.0, 70.0]},
        week2={"weighins": [69.0, 69.0, 68.9]},
        days_followed=3,
        cumulative=-300,
        sex="wanita",
        current_kcal=1600,
    )
    assert result.correction_kcal == 200
    assert result.reason == "safe_008"


def test_correction_never_pushes_energy_below_the_safe_floor():
    """SAFE-005 outranks a downward correction."""
    from app.domain.correction import evaluate_correction

    result = evaluate_correction(
        goal="turun_lemak",
        week1={"weighins": [70.0, 70.0, 70.0]},
        week2={"weighins": [69.9, 69.9, 69.9]},
        days_followed=14,
        cumulative=0,
        sex="wanita",
        current_kcal=1210,  # a -100 correction would fall under 1200
    )
    assert result.new_kcal >= 1200
