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
    """SAFE-007: BMI from the 7-day average under 18,5 stops the deficit.

    Stopping the correction is not enough: the deficit itself must go, so the
    target returns to maintenance energy rather than TDEE minus the fat-loss
    deficit. A user at BMI 18,0 who keeps losing is the harm SAFE-007 exists to
    prevent, and the earlier implementation only zeroed the correction.
    """
    from app.domain.correction import evaluate_correction

    # BMI 18.0: 43.2 kg at 155 cm -> 43.2 / 1.55^2 = 17.98
    result = evaluate_correction(
        goal="turun_lemak",
        week1={"weighins": [43.4, 43.2, 43.2]},
        week2={"weighins": [43.2, 43.1, 43.1]},
        days_followed=14,
        cumulative=0,
        sex="wanita",
        current_kcal=1200,
        height_cm=155,
        tdee_kcal=1700,
    )
    assert result.reason == "safe_007"
    assert result.correction_kcal == 0
    # The deficit is gone: the target is maintenance, not 1700-385=1315.
    assert result.new_kcal == 1700
    assert "18,5" in result.message


def test_safe_007_does_not_apply_to_a_maintenance_goal():
    """SAFE-007 fires for any goal, but only a deficit goal has energy to restore.

    PRD SAFE-007 is unconditional ("IMT di bawah 18,5 -> sistem menghentikan
    defisit"). A bulking user at BMI < 18,5 has no deficit to stop, so the rule
    reports safe_007 and leaves the target alone instead of cutting it.
    """
    from app.domain.correction import evaluate_correction

    result = evaluate_correction(
        goal="naik_otot",
        week1={"weighins": [43.4, 43.2, 43.2]},
        week2={"weighins": [43.3, 43.3, 43.4]},
        days_followed=14,
        cumulative=0,
        sex="wanita",
        current_kcal=1900,
        height_cm=155,
        tdee_kcal=1700,
    )
    assert result.reason == "safe_007"
    assert result.new_kcal == 1900, "target surplus tidak boleh dipotong oleh SAFE-007"


def test_safe_007_boundary_18_5_is_not_below():
    """SAFE-007 says *below* 18,5, so exactly 18,5 keeps its deficit.

    Birth weights are recorded to 1 decimal (PRD B), so an exact 18,5 is only
    reachable at particular heights. 170 cm is one: 18.5 * 1.70^2 = 53.465 kg,
    and body_metrics stores numeric(4,1), so 53.5 kg is 18.51 and 53.4 kg is
    18.48 -- one step either side of the boundary. This pins the strictness of
    the comparison using values the schema can actually hold.
    """
    from app.domain.correction import BMI_FLOOR, bmi_of, evaluate_correction

    height = 170.0
    assert bmi_of(53.5, height) > BMI_FLOOR
    assert bmi_of(53.4, height) < BMI_FLOOR

    common = dict(
        goal="turun_lemak", days_followed=14, cumulative=0, sex="wanita",
        current_kcal=1315, height_cm=height, tdee_kcal=1700,
    )

    above = evaluate_correction(
        week1={"weighins": [53.5] * 3}, week2={"weighins": [53.5] * 3}, **common
    )
    assert above.reason != "safe_007", "IMT 18,51 tidak boleh memicu SAFE-007"

    below = evaluate_correction(
        week1={"weighins": [53.4] * 3}, week2={"weighins": [53.4] * 3}, **common
    )
    assert below.reason == "safe_007", "IMT 18,48 harus menghentikan defisit"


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
