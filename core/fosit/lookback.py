"""Look back: read markets that already differed, with no locked plan (METHODOLOGY.md §22).

Sometimes the test already happened by accident: the ads ran in some markets and not in others, or the spend went up
in a few states. Nothing was locked first, and nobody chose the markets for balance. FOSIT can still build a twin of
those markets and read the gap, with the same estimator and the same ranges as a planned test (§4, §5).

What it cannot give is proof. The markets and the dates were picked by someone who may already know the result, so
every result of a look back is **a direction at most** (§19), whatever its range says. It is the honest way to use
data that exists, and the first step toward a planned test.
"""

from __future__ import annotations

from datetime import date, timedelta

from . import __version__
from .panel import Panel

PRE_WEEKS = 26
MIN_PRE_DAYS = 56
FIT_LIMIT = 0.15            # the loosest limit a planned test can lock (§16)
SMALL_GROUP_ORDERS = 400    # §9.3: below this, fit is judged on weekly totals


def commitment(panel: Panel, cfg: dict) -> dict:
    """The settings of a look back, in the shape of a plan's commitment, so the Read module runs it unchanged.

    cfg: cells ([{label, geo_ids, budget?}]) or test_geos (one group); test_start, test_end; optional control (market
    ids; default: every other market), excluded, cooldown_days (default 7), kpi, currency, unit, name, change
    ("launch" | "heavy_up" | "cut" | "pause" | "other"), usual_spend ({label: amount}), max_drop, seed.
    Method settings are the defaults of a planned geo-cells test (§16). `lookback: True` gives every result its
    ceiling (§19)."""
    cells_in = cfg.get("cells") or [{"label": cfg.get("label", "Test markets"), "geo_ids": cfg["test_geos"]}]
    present = set(panel.geos)
    cells, used = [], set()
    for k, cell in enumerate(cells_in):
        geos = sorted(set(cell["geo_ids"]))
        missing = [g for g in geos if g not in present]
        if missing:
            raise ValueError(f"{len(missing)} test markets are not in the sales file: {', '.join(missing[:8])}.")
        if used & set(geos):
            raise ValueError("A market can be in one test group only.")
        used |= set(geos)
        cells.append({"id": f"cell_{k + 1}", "label": cell["label"], "geo_ids": geos, "budget": float(cell.get("budget") or 0)})
    excluded = sorted(set(cfg.get("excluded") or []) - used)
    control = sorted((set(cfg["control"]) if cfg.get("control") else present) - used - set(excluded))
    control = [g for g in control if g in present]
    if len(control) < 3:
        raise ValueError("A look back needs at least 3 control markets that did not get the change.")
    test_start, test_end = date.fromisoformat(cfg["test_start"]), date.fromisoformat(cfg["test_end"])
    first, last = panel.dates[0].date(), panel.dates[-1].date()
    pre_end = test_start - timedelta(days=1)
    pre_start = max(first, pre_end - timedelta(days=PRE_WEEKS * 7 - 1))
    if (pre_end - pre_start).days + 1 < MIN_PRE_DAYS:
        raise ValueError(f"The sales file needs at least 8 weeks before {cfg['test_start']}. It starts on {first.isoformat()}.")
    if test_end < test_start or test_start > last:
        raise ValueError("The test dates must be inside the sales file, with the start before the end.")
    cooldown_end = min(last, test_end + timedelta(days=int(cfg.get("cooldown_days", 7))))
    kpis = [k for k in ("orders", "revenue") if k in panel.kpis]
    primary = cfg.get("kpi") if cfg.get("kpi") in kpis else kpis[0]
    weekly = False
    if "orders" in panel.kpis:
        per_day = float(panel.kpis["orders"][:, panel.day(pre_start.isoformat()):panel.day(pre_end.isoformat()) + 1].sum(axis=0).mean())
        smallest = min(float(panel.kpis["orders"][panel.rows(c["geo_ids"])].sum()) for c in cells) / float(panel.kpis["orders"].sum() or 1)
        weekly = smallest * per_day < SMALL_GROUP_ORDERS
    change = cfg.get("change", "launch")
    design = {"type": "geo_cells"}
    if change != "launch":
        usual = cfg.get("usual_spend") or {}
        design["intervention"] = {"type": change,
                                  **({"max_drop": float(cfg["max_drop"])} if cfg.get("max_drop") else {}),
                                  **({"usual_spend": {c["id"]: float(usual[c["label"]]) for c in cells if c["label"] in usual}}
                                     if usual else {})}
    return {
        "lookback": True,
        "tool": {"name": "FOSIT", "version": __version__, "core_sha256": cfg.get("core_sha256", "")},
        "created_at": cfg.get("created_at", ""), "test_name": cfg.get("name") or "Look back", "currency": cfg.get("currency", "USD"),
        "geo": {"unit": cfg.get("unit", "custom"), "mapping_name": "Markets as named by the user", "mapping_sha256": ""},
        "kpi": {"primary": primary, "secondary": [k for k in kpis if k != primary], "aggregation": "daily"},
        "dates": {"pre_start": pre_start.isoformat(), "pre_end": pre_end.isoformat(), "test_start": test_start.isoformat(),
                  "test_end": min(test_end, last).isoformat(), "cooldown_end": cooldown_end.isoformat()},
        "design": design, "cells": cells, "control": {"geo_ids": control}, "excluded": {"geo_ids": excluded},
        "method": {"estimator": "ridge_ascm", "fixed_effects": True, "lambda_selection": "cv_1se", "inference": "conformal",
                   "permutations": {"kind": "moving_block"}, "placebo_calibration": {"n": 40}, "test_statistic": "abs_sum",
                   "alpha": 0.1, "report_levels": [0.9, 0.95], "head_to_head": "joint_conformal_projection",
                   "donor_min_nonzero_share": 0.5, "donor_scale": "cell_level", "seed": int(cfg.get("seed", 0))},
        "thresholds": {"pre_fit_nrmse_max": {c["id"]: {k: FIT_LIMIT for k in kpis} for c in cells}, "leakage_warn_share": 0.05,
                       "spend_share_tolerance_pp": 5, "min_budget_delivery": 0.9, "power_target": 0.8,
                       **({"pre_fit_period": "week"} if weekly else {})},
        "decision": {"primary_metric": "cell_lift" if len(cells) == 1 else ("delta_icpa" if primary == "orders" else "delta_iroas"),
                     "meaningful_effect_basis": "planned_mde"},
        "assignment": {"method": "chosen_by_user_after_the_fact"},
        "vendor_targeting_confirmed": [],
    }


NOTE = ("This is a look back. The markets and the dates were not locked before the campaign, and FOSIT did not choose "
        "them for balance. So every result here is a direction at most. To get proof, plan a test and lock it first.")
