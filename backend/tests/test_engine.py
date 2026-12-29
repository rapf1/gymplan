"""UT-01 sampai UT-24 dari PRD F8, plus uji sifat keselamatan."""

import random

import pytest

from app.engine.nutrition import FLOOR_KCAL, correction, target
from app.engine.safety import gate
from app.engine.training import capacity, e1rm, load_after_gap, plan, progress


@pytest.mark.parametrize(
    "args,expected",
    [
        pytest.param(("wanita", 27, 160, 70, "duduk", 4, "turun_lemak"), (1790, 112, 50, 223),
                     id="ut_01"),
        pytest.param(("pria", 20, 170, 60, "duduk", 3, "naik_otot"), (2670, 96, 74, 405),
                     id="ut_02"),
        pytest.param(("pria", 34, 175, 80, "duduk", 4, "kekuatan"), (2680, 128, 74, 376),
                     id="ut_03"),
    ],
)
def test_personas(args, expected):
    r = target(*args)
    assert (r["kcal"], r["protein_g"], r["fat_g"], r["carb_g"]) == expected


@pytest.mark.parametrize(
    "args,kcal",
    [
        pytest.param(("wanita", 55, 150, 42, "duduk", 2, "turun_lemak"), 1200, id="ut_04"),
        pytest.param(("pria", 22, 170, 52, "duduk", 3, "turun_lemak"), 2290, id="ut_05"),
        pytest.param(("pria", 30, 175, 109.9, "duduk", 4, "turun_lemak"), 2680, id="ut_06"),
        pytest.param(("pria", 30, 170, 90, "duduk", 3, "naik_otot"), 2820, id="ut_07"),
    ],
)
def test_energy_edges(args, kcal):
    assert target(*args)["kcal"] == kcal


def test_ut_08_to_12_gate():
    assert gate(18, []) == "ditolak"
    assert gate(19, []) == ("aktif", "target")
    assert gate(60, []) == ("aktif", "target")
    assert gate(61, []) == "ditolak"
    assert gate(30, [4, 7]) == ("ditahan", "tersembunyi")
    assert gate(30, [1], cleared=True) == ("aktif", "tanpa_target")
    assert gate(30, [5], cleared=True) == ("nonaktif", "tersembunyi")


def test_ut_13_to_16_correction():
    assert correction("turun_lemak", -0.1, 0, 3, 3, 12) == (-100, "ok")
    assert correction("turun_lemak", -1.2, -300, 3, 3, 5) == (200, "safe_008")
    assert correction("turun_lemak", -0.1, -300, 3, 3, 14) == (0, "rujuk_ahli_gizi")
    assert correction("naik_otot", 0.05, 0, 2, 3, 14) == (0, "data_kurang")


def test_ut_17_to_19_progression():
    assert progress(20, 2, [12] * 3, [2] * 3, 12, 2, 12) == (22, 12)
    assert progress(10, 2, [12] * 3, [2] * 3, 12, 2, 12) == (10, 17)
    assert progress(10, 2, [17] * 3, [2] * 3, 12, 2, 17) == (12, 12)


def test_ut_20_to_22():
    assert [load_after_gap(40, 2.5, d) for d in (13, 14, 28)] == [40, 35.0, 30.0]
    assert (capacity(30, 90), capacity(60, 90), capacity(60, 180)) == (9, 23, 13)
    # PRD UT-22 verbatim: 10 reps + RIR 1 is NOT computed (FR-111 caps effort
    # at 10). The cap stays at 10 because PRD numbers win over code; the
    # consequence for beginner prescriptions is recorded in progress.txt.
    assert e1rm(60, 10, 1) is None
    assert e1rm(60, 8, 2) is not None


def test_ut_23_beginner_plan():
    p = plan(3, 60, 90, 2, 3, 6)
    assert len(p["sessions"]) == 3
    assert all(sum(s for _, s in ex) <= 23 for _, ex in p["sessions"])
    assert min(p["frequency"].values()) >= 2


def test_ut_24_short_strength_plan_warns():
    p = plan(3, 30, 150, 3, 3, 6)
    assert (p["capacity"], p["min_sets"]) == (6, 1)
    assert sorted(p["warnings"]) == ["bahu", "dada", "hamstring", "punggung"]


def test_safety_properties_random_profiles():
    rng = random.Random(2027)
    for _ in range(10_000):
        sex = rng.choice(["pria", "wanita"])
        args = (sex, rng.randint(19, 60), rng.randint(130, 220),
                round(rng.uniform(35, 250), 1), rng.choice(["duduk", "berdiri", "fisik"]),
                rng.randint(2, 6), rng.choice(["naik_otot", "turun_lemak", "kekuatan"]))
        r = target(*args, correction_kcal=rng.choice([-300, -200, -100, 0, 100, 200]))
        assert r["kcal"] >= FLOOR_KCAL[sex], args
        assert r["carb_g"] >= 0, args
        if args[6] == "turun_lemak":
            assert r["tdee"] - r["kcal"] <= 500, args
            if r["bmi"] < 18.5:
                assert r["deficit"] == 0, args
