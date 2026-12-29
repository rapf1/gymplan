"""Deterministic daily menu solver (FR-008, FR-209..FR-213).

No linear optimization (per PRD/tasks scope). Filters out unsafe foods first,
generates 3 meals each containing 1 pokok + 1 lauk + 1 sayur (portions in 0.5
steps) plus optional camilan, and selects the feasible menu minimizing
``(total_idr, deterministic_id_tuple)``.
"""

from __future__ import annotations

import datetime as dt
import math
from typing import Any

from app.domain.foods import is_food_safe_for_user, menu_disabled_by_allergy, price_label

PORTION_STEPS = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0)
VEG_PORTION_STEPS = (0.5, 1.0, 1.5, 2.0)
SNACK_PORTION_STEPS = (0.5, 1.0, 1.5, 2.0)
KCAL_BUCKET = 50
PROT_BUCKET = 6


def _pareto_trim(
    options: list[tuple[int, float, float, tuple[str, ...], list[dict[str, Any]]]],
    *,
    max_options: int = 50,
) -> list[tuple[int, float, float, tuple[str, ...], list[dict[str, Any]]]]:
    """Keep cheapest meals plus high-protein/high-energy meals so targets stay feasible."""
    by_cost = sorted(options, key=lambda x: (x[0], x[3]))
    by_prot = sorted(options, key=lambda x: (-x[2], x[0], x[3]))
    by_kcal = sorted(options, key=lambda x: (-x[1], x[0], x[3]))
    seen: dict[
        tuple[str, ...],
        tuple[int, float, float, tuple[str, ...], list[dict[str, Any]]],
    ] = {}
    picks = (
        by_cost[: max_options // 2]
        + by_prot[: max_options // 3]
        + by_kcal[: max_options // 4]
    )
    for opt in picks:
        seen.setdefault(opt[3], opt)
    return sorted(seen.values(), key=lambda x: (x[0], x[3]))[:max_options]


def _food_sort_key(food: dict[str, Any]) -> tuple[int, str]:
    return (int(food["price_idr"]), str(food["id"]))


def _pick_candidates(foods: list[dict[str, Any]], *, max_items: int = 8) -> list[dict[str, Any]]:
    """Keep cheapest items plus highest protein-per-rupiah items for feasibility."""
    by_price = sorted(foods, key=_food_sort_key)
    by_prot_value = sorted(
        foods,
        key=lambda f: (-float(f["protein_g"]) / max(1, int(f["price_idr"])), str(f["id"])),
    )
    chosen: dict[str, dict[str, Any]] = {}
    for f in by_price[: max_items // 2] + by_prot_value[: max_items // 2]:
        chosen.setdefault(str(f["id"]), f)
    return sorted(chosen.values(), key=_food_sort_key)


def _meal_options(
    pokoks: list[dict[str, Any]],
    lauks: list[dict[str, Any]],
    sayurs: list[dict[str, Any]],
    *,
    max_meal_kcal: float,
    prot_cap: float,
) -> list[tuple[int, float, float, tuple[str, ...], list[dict[str, Any]]]]:
    """Build Pareto-trimmed single-meal options (1 pokok + 1 lauk + 1 sayur)."""
    buckets: dict[
        tuple[int, int],
        tuple[int, float, float, tuple[str, ...], list[dict[str, Any]]],
    ] = {}

    for p_food in pokoks:
        p_kcal = float(p_food["kcal"])
        p_prot = float(p_food["protein_g"])
        p_price = int(p_food["price_idr"])
        p_id = str(p_food["id"])
        for p_qty in PORTION_STEPS:
            kcal_p = p_kcal * p_qty
            if kcal_p > max_meal_kcal:
                break
            prot_p = p_prot * p_qty
            cost_p = round(p_price * p_qty)
            for l_food in lauks:
                l_kcal = float(l_food["kcal"])
                l_prot = float(l_food["protein_g"])
                l_price = int(l_food["price_idr"])
                l_id = str(l_food["id"])
                for l_qty in PORTION_STEPS:
                    kcal_pl = kcal_p + l_kcal * l_qty
                    if kcal_pl > max_meal_kcal:
                        break
                    prot_pl = prot_p + l_prot * l_qty
                    cost_pl = cost_p + round(l_price * l_qty)
                    for s_food in sayurs:
                        s_kcal = float(s_food["kcal"])
                        s_prot = float(s_food["protein_g"])
                        s_price = int(s_food["price_idr"])
                        s_id = str(s_food["id"])
                        for s_qty in VEG_PORTION_STEPS:
                            kcal = kcal_pl + s_kcal * s_qty
                            if kcal > max_meal_kcal:
                                break
                            prot = prot_pl + s_prot * s_qty
                            cost = cost_pl + round(s_price * s_qty)
                            key = (p_id, f"{p_qty:.1f}", l_id, f"{l_qty:.1f}", s_id, f"{s_qty:.1f}")
                            prot_bucket = min(
                                int(prot // PROT_BUCKET),
                                int(prot_cap // PROT_BUCKET) + 1,
                            )
                            b = (int(kcal // KCAL_BUCKET), prot_bucket)
                            prev = buckets.get(b)
                            if prev is None or (cost, key) < (prev[0], prev[3]):
                                items = [
                                    {"food": p_food, "portions": p_qty},
                                    {"food": l_food, "portions": l_qty},
                                    {"food": s_food, "portions": s_qty},
                                ]
                                buckets[b] = (cost, kcal, prot, key, items)

    return sorted(buckets.values(), key=lambda x: (x[0], x[3]))


def _snack_options(
    snacks: list[dict[str, Any]],
    *,
    max_kcal: float,
) -> list[tuple[int, float, float, tuple[str, ...], list[dict[str, Any]]]]:
    options: list[tuple[int, float, float, tuple[str, ...], list[dict[str, Any]]]] = [
        (0, 0.0, 0.0, (), [])
    ]
    for s_food in snacks:
        s_kcal = float(s_food["kcal"])
        s_prot = float(s_food["protein_g"])
        s_price = int(s_food["price_idr"])
        s_id = str(s_food["id"])
        for qty in SNACK_PORTION_STEPS:
            kcal = s_kcal * qty
            if kcal > max_kcal:
                break
            options.append((
                round(s_price * qty),
                kcal,
                s_prot * qty,
                (s_id, f"{qty:.1f}"),
                [{"food": s_food, "portions": qty}],
            ))
    return sorted(options, key=lambda x: (x[0], x[3]))


def _format_item(entry: dict[str, Any], today: dt.date) -> dict[str, Any]:
    f = entry["food"]
    qty = float(entry["portions"])
    unit_price = int(f["price_idr"])
    surveyed = f.get("surveyed_on")
    if isinstance(surveyed, str):
        surveyed = dt.date.fromisoformat(surveyed)
    return {
        "food_id": str(f["id"]),
        "name_id": str(f["name_id"]),
        "role": str(f["role"]),
        "portions": qty,
        "portion_label": str(f["portion_label"]),
        "kcal": round(float(f["kcal"]) * qty, 1),
        "protein_g": round(float(f["protein_g"]) * qty, 1),
        "fat_g": round(float(f["fat_g"]) * qty, 1),
        "carb_g": round(float(f["carb_g"]) * qty, 1),
        "price_idr": round(unit_price * qty),
        "price_label": price_label(surveyed, today),
    }


def build_daily_menu(
    catalog: list[dict[str, Any]],
    *,
    target_kcal: float,
    target_protein_g: float,
    budget_idr: int | None,
    user_allergies: list[str] | tuple[str, ...],
    diet_pattern: str,
    today: dt.date,
) -> dict[str, Any] | None:
    """Return cheapest feasible 3-meal daily menu (FR-211..FR-213), or None if impossible."""
    if menu_disabled_by_allergy(user_allergies):
        return None

    safe = [
        f for f in catalog
        if f.get("price_idr") is not None
        and int(f["price_idr"]) > 0
        and is_food_safe_for_user(
            f.get("allergens"),
            list(f.get("diet_tags") or []),
            diet_pattern=diet_pattern,
            user_allergies=user_allergies,
        )
    ]

    by_role: dict[str, list[dict[str, Any]]] = {
        "pokok": [],
        "lauk": [],
        "sayur": [],
        "camilan": [],
    }
    for f in safe:
        role = str(f["role"])
        if role in by_role:
            by_role[role].append(f)

    if not (by_role["pokok"] and by_role["lauk"] and by_role["sayur"]):
        return None

    min_kcal = 0.9 * target_kcal
    max_kcal = 1.1 * target_kcal
    min_prot = 0.9 * target_protein_g
    prot_cap_bucket = int(min_prot // PROT_BUCKET) + 1
    max_kcal_bucket = int(max_kcal // KCAL_BUCKET) + 1

    meals_pool = _pareto_trim(
        _meal_options(
            _pick_candidates(by_role["pokok"], max_items=6),
            _pick_candidates(by_role["lauk"], max_items=6),
            _pick_candidates(by_role["sayur"], max_items=4),
            max_meal_kcal=max_kcal * 0.65,
            prot_cap=min_prot,
        ),
        max_options=45,
    )
    if not meals_pool:
        return None

    # Use a compact DP state: (kcal_bucket, capped_prot_bucket) -> cheapest sequence of meals.
    dp: dict[
        tuple[int, int],
        tuple[int, float, float, tuple[str, ...], list[list[dict[str, Any]]]],
    ] = {}
    for cost, kcal, prot, key, items in meals_pool:
        b = (int(kcal // KCAL_BUCKET), min(int(prot // PROT_BUCKET), prot_cap_bucket))
        prev = dp.get(b)
        if prev is None or (cost, key) < (prev[0], prev[3]):
            dp[b] = (cost, kcal, prot, key, [items])

    for _step in range(2):
        next_dp: dict[
            tuple[int, int],
            tuple[int, float, float, tuple[str, ...], list[list[dict[str, Any]]]],
        ] = {}
        for (_kb, _pb), (c0, k0, p0, key0, seq0) in dp.items():
            for c1, k1, p1, key1, items1 in meals_pool:
                total_k = k0 + k1
                if total_k > max_kcal:
                    continue
                kb = int(total_k // KCAL_BUCKET)
                if kb > max_kcal_bucket:
                    continue
                total_p = p0 + p1
                pb = min(int(total_p // PROT_BUCKET), prot_cap_bucket)
                total_c = c0 + c1
                combined_key = key0 + key1
                prev = next_dp.get((kb, pb))
                if prev is None or (total_c, combined_key) < (prev[0], prev[3]):
                    next_dp[(kb, pb)] = (total_c, total_k, total_p, combined_key, [*seq0, items1])
        dp = next_dp
        if not dp:
            return None

    snacks = _snack_options(
        _pick_candidates(by_role["camilan"], max_items=4),
        max_kcal=max_kcal * 0.4,
    )

    best: (
        tuple[
            int,
            tuple[str, ...],
            float,
            float,
            list[list[dict[str, Any]]],
            list[dict[str, Any]],
        ]
        | None
    ) = None
    for (c0, k0, p0, key0, seq0) in dp.values():
        if k0 > max_kcal:
            continue
        for cs, ks, ps, keys, snack_items in snacks:
            tk = k0 + ks
            tp = p0 + ps
            if tk < min_kcal or tk > max_kcal or tp < min_prot:
                continue
            tc = c0 + cs
            full_key = key0 + keys
            if best is None or (tc, full_key) < (best[0], best[1]):
                best = (tc, full_key, tk, tp, seq0, snack_items)

    if best is None:
        return None

    total_idr, _key, _tk, _tp, meal_seqs, snack_items = best
    meals_out: list[dict[str, Any]] = []
    exact_kcal = 0.0
    exact_prot = 0.0
    exact_fat = 0.0
    exact_carb = 0.0
    exact_price = 0

    for idx, seq in enumerate(meal_seqs, start=1):
        formatted = [_format_item(entry, today) for entry in seq]
        if idx == 3 and snack_items:
            formatted.extend(_format_item(entry, today) for entry in snack_items)
        for it in formatted:
            exact_kcal += float(it["kcal"])
            exact_prot += float(it["protein_g"])
            exact_fat += float(it["fat_g"])
            exact_carb += float(it["carb_g"])
            exact_price += int(it["price_idr"])
        meals_out.append({
            "meal_no": idx,
            "items": formatted,
            "meal_kcal": round(sum(float(i["kcal"]) for i in formatted), 1),
            "meal_idr": sum(int(i["price_idr"]) for i in formatted),
        })

    if budget_idr is None:
        within_budget = True
        shortfall = 0
    else:
        within_budget = exact_price <= budget_idr
        shortfall = max(0, exact_price - budget_idr)

    return {
        "total_kcal": round(exact_kcal, 1),
        "total_protein_g": round(exact_prot, 1),
        "total_fat_g": round(exact_fat, 1),
        "total_carb_g": round(exact_carb, 1),
        "total_idr": exact_price,
        "budget_idr": budget_idr,
        "within_budget": within_budget,
        "shortfall_idr": shortfall,
        "meals": meals_out,
        "target_bounds": {
            "kcal_min": round(min_kcal, 1),
            "kcal_max": round(max_kcal, 1),
            "protein_min_g": round(min_prot, 1),
            "target_kcal": round(math.fsum([target_kcal]), 1),
        },
    }
