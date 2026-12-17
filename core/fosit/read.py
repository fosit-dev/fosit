"""Read module: results per cell, head-to-head, verdicts and honesty checks.

METHODOLOGY.md §6 (business metrics), §7 (head-to-head), §8 (verdicts), §11 (honesty checks),
§13 (national holdout: the one cell is the campaign's markets, the control is the holdout).
Every analysis choice comes from the locked plan's commitment, never from UI settings.
"""

from __future__ import annotations

import io
import math
from itertools import combinations

import numpy as np
import pandas as pd

from . import conformal, evidence
from .did import simple_did
from .estimate import CellEstimate, CellSeries, cell_series, estimate
from .explain import TARGET_KINDS, early_reason
from .holdout import estimate_holdout
from .placebo import calibrate, placebo_errors
from .panel import Panel
from .spend import SpendData, leakage

H2H_GRID = 41       # points in each cell's first grid for the comparison (§7.2 step 5)
H2H_GROW_ROUNDS = 3 # times a grid may grow by H2H_GRID - 1 points on a side when the joint region reaches its edge
LATE_DAYS_OK = 2    # §11.1: a read that misses at most this many days at the end of the window still counts as final
MIN_PRE_DAYS = 56   # §11.1: history may start late if at least 8 weeks remain before the test


def history_start(first: pd.Timestamp, d: dict) -> tuple[pd.Timestamp | None, int]:
    """§11.1: the first history day to use, and how many planned history days the file is missing.

    None when the file has less than MIN_PRE_DAYS of the plan's history. A file that starts a few days late is common
    (an export with a fixed look-back); refusing it would only send people back for data that changes nothing."""
    planned = pd.Timestamp(d["pre_start"])
    start = max(planned, first)
    have = (pd.Timestamp(d["pre_end"]) - start).days + 1
    return (start if have >= MIN_PRE_DAYS else None), max(0, (start - planned).days)


def is_interim(planned_end: pd.Timestamp, data_end: pd.Timestamp, today: str) -> tuple[bool, int]:
    """§11.1: an early read, and how many planned days the read misses. Data that lags by LATE_DAYS_OK days or fewer
    (sales exports often arrive a day or two late) still counts as final: those days sit at the end of the window."""
    seen = min(data_end, pd.Timestamp(today))
    missing = max(0, (planned_end - seen).days)
    return missing > LATE_DAYS_OK, missing


def history_check(d: dict, start: pd.Timestamp, missing: int) -> dict | None:
    if not missing:
        return None
    have = (pd.Timestamp(d["pre_end"]) - start).days + 1
    return {"id": "history", "title": "History", "status": "warn", "blocking": False,
            "detail": (f"The sales file starts on {start:%Y-%m-%d}, {missing} days after the plan's history start "
                       f"({d['pre_start']}). FOSIT used the {have} days that the file has. That is more than the 8 weeks "
                       "that FOSIT needs, so you do not need more data.")}


def timing_check(planned_end: str, data_end: pd.Timestamp, interim: bool, missing: int) -> dict:
    if interim:
        detail = (f"This is an early read. The plan ends on {planned_end} and the data ends on {data_end:%Y-%m-%d}. "
                  f"The numbers can change, so FOSIT gives no verdict yet. Read again after {planned_end}.")
    elif missing:
        detail = (f"The data ends {missing} day{'s' if missing > 1 else ''} before the planned end ({planned_end}). "
                  "Sales data often arrives 1 or 2 days late. These days are at the end of the window, so FOSIT "
                  "uses this result as final.")
    else:
        detail = "The data covers the full plan, to its planned end."
    return {"id": "timing", "title": "Timing", "status": "warn" if interim else "pass", "blocking": interim, "detail": detail}


def early(v: str, why: str, interim: bool, planned_end: str) -> tuple[str, str, dict]:
    """§8: an early read gets no verdict (the Timing check blocks it). The verdict on the days so far is kept as
    `provisional_verdict`, for the record and for validation/early_read_study.py; no screen shows it as a result."""
    if not interim:
        return v, why, {}
    return "inconclusive", early_reason(planned_end), {"provisional_verdict": v, "provisional_reason": why}


def hold_comparison(h: dict) -> dict:
    """§8: an early read names no winner. The call on the days so far is kept as `provisional_distinguishable`."""
    for m in h["metrics"].values():
        m["provisional_distinguishable"], m["distinguishable"] = m["distinguishable"], None
        m["note"] = " ".join(x for x in (m["note"], "Early read: FOSIT compares the cells when the data covers the plan.") if x)
    return h


def thresholds_period(c: dict) -> str:
    """How the plan judges pre-period fit: "day" (default, and every plan before FOSIT 0.2) or "week" (§9.3)."""
    return c.get("thresholds", {}).get("pre_fit_period", "day")


CHANGES = ("launch", "heavy_up", "cut", "pause", "other")
LOWER_SPEND = ("cut", "pause")
NOT_LOCKED_FIRST = "the markets and dates were not locked before the test, so nobody can check that they were chosen first."
PLAN_CHANGED = ("the plan does not match the fingerprint from before the test, so nobody can check that the markets, the dates "
                "and the measure were set first.")


def ceilings(c: dict, plan_ok: bool | None) -> list[str]:
    """§19.1: why a read can be a direction at most. plan_ok: False when the plan file was changed after it was locked, or
    does not match the fingerprint that was sent before the test; None when nobody gave a fingerprint (a warning, no ceiling)."""
    return ([NOT_LOCKED_FIRST] if c.get("lookback") else []) + ([PLAN_CHANGED] if plan_ok is False else [])


def intervention(c: dict) -> dict:
    """§21: what changes in the test markets. Absent = "launch": the ads run there and nowhere else (every plan
    before this field existed). heavy_up: more spend. cut / pause: less spend, or none. other: a new targeting,
    creative or frequency. In every kind but "launch" the control markets keep their usual ads."""
    x = (c.get("design") or {}).get("intervention") or {}
    return {"type": x.get("type", "launch"), "max_drop": x.get("max_drop"), "usual_spend": x.get("usual_spend") or {}}


def spend_change(spend: SpendData | None, cell_id: str, own_geos: set, change: dict) -> dict | None:
    """§21.2: for a test that changes the spend, the money that counts is the change, not the total.

    own: the cell's spend in its own markets during the test (rows in other markets are the usual ads there, not a
    leak). usual: what those markets would have had with no test, locked in the plan. heavy_up / other: extra = own
    minus usual. cut / pause: saved = usual minus own (a pause with no spend file saved all of it)."""
    kind = change["type"]
    if kind == "launch":
        return None
    usual = change["usual_spend"].get(cell_id)
    own = None
    if spend is not None:
        rows = spend.rows[(spend.rows["cell_id"] == cell_id) & (spend.rows["geo_id"].isin(own_geos | {"*"}))]
        own = float(rows["spend"].sum())
    if kind in LOWER_SPEND:
        if usual is None or (own is None and kind != "pause"):
            return {"own": own, "usual": usual, "delta": None}
        return {"own": own, "usual": float(usual), "delta": float(usual) - (own or 0.0)}
    if own is None:
        return {"own": None, "usual": usual, "delta": None}
    return {"own": own, "usual": float(usual or 0.0), "delta": own - float(usual or 0.0)}


def cut_metrics(est, saved: float | None, levels, kpi: str) -> dict:
    """§21.3: a cut read the other way round. `lost` is the sales that went with the spend (positive when sales
    dropped). saved / lost is what each of those orders had cost: the cost per extra order of the spend that was cut."""
    lost = -est.incremental
    out = {"saved": saved, "lost": lost, "intervals": {}}
    for lv in levels:
        lo, hi = est.incremental_interval(lv)
        row = {"lost": [_num(-hi), _num(-lo)]}
        if saved and saved > 0:
            if kpi == "orders":
                row["saved_per_lost"] = [_num(saved / -lo) if lo < 0 and math.isfinite(lo) else None, _num(saved / -hi) if hi < 0 else None]
            else:
                row["lost_per_saved"] = [_num(-hi / saved), _num(-lo / saved)]
        out["intervals"][str(lv)] = row
    if saved and saved > 0:
        if kpi == "orders":
            out["saved_per_lost"] = saved / lost if lost > 0 else None
        else:
            out["lost_per_saved"] = lost / saved
    return out


def verdict_cut(est, level: float, limit: float | None, fit_ok: bool) -> tuple[str, str]:
    """§21.3: the verdict for a test that lowers the spend. "No drop found" is not "the cut is safe": the test must
    rule out a drop as large as the limit that the plan locked.

    negative: sales dropped. no_detectable_lift: the range includes zero and rules out a drop as large as the limit.
    inconclusive: the range includes zero and a drop larger than the limit. positive: sales rose, which is unusual."""
    lo, hi = est.incremental_interval(level)
    pct = f"{level:.0%}"
    if not fit_ok:
        return "inconclusive", "The twin didn't track these markets closely enough before the test (pre-period fit check failed)."
    if hi < 0:
        size = ""
        if limit is not None:
            size = (f" Even the smallest drop in the range ({-hi:,.0f}) is larger than the limit of {limit:,.0f}." if -hi > limit else
                    f" The whole range is inside the limit of {limit:,.0f}." if -lo <= limit else
                    f" The drop can be smaller or larger than the limit of {limit:,.0f}.")
        return "negative", f"The {pct} range is entirely below zero: sales dropped when the spend went down.{size}"
    if lo > 0:
        return "positive", (f"The {pct} range is entirely above zero: sales rose when the spend went down. "
                            "That is unusual: check the data and what else changed in these markets.")
    if limit is None:
        return "inconclusive", f"The {pct} range includes zero, and the plan has no limit for an acceptable drop."
    if -lo < limit:
        return "no_detectable_lift", (f"The {pct} range includes zero, and even its low end (a drop of {-lo:,.0f}) is smaller than "
                                      f"the limit of {limit:,.0f}, so the test rules out a drop of that size.")
    return "inconclusive", (f"The {pct} range includes zero but also drops up to {-lo:,.0f}, larger than the limit of {limit:,.0f}. "
                            "The test cannot tell if the lower spend is safe.")


def drop_limit(change: dict, planned_mde: float | None, counterfactual: float) -> tuple[float | None, str, str | None]:
    """§21.3: the largest drop in sales that the plan accepts, as a total. Without one, the planned sensitivity."""
    if change.get("max_drop"):
        return float(change["max_drop"]) * counterfactual, f"the largest drop that the plan accepts ({float(change['max_drop']):.1%})", "max_drop"
    if planned_mde:
        return float(planned_mde) * counterfactual, f"the planned minimum detectable change of {float(planned_mde):.1%}", "planned_mde"
    return None, "", None


def _num(x):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else float(x)


def _perms(method: dict) -> conformal.Permutations:
    p = method.get("permutations", {"kind": "moving_block"})
    return conformal.Permutations(p["kind"], n=int(p.get("n", 1000)), seed=int(p.get("seed", method.get("seed", 0))))


def _interval_dict(est: CellEstimate, level: float, scale: float = 1.0) -> list:
    lo, hi = est.intervals[level]
    return [_num(lo * scale), _num(hi * scale)]


def business_metrics(est: CellEstimate, kpi: str, spend: float | None, levels) -> dict:
    """§6: incremental totals, lift, and the spend-based ratios, each with intervals."""
    inc = est.incremental
    out = {
        "kpi": kpi, "att": est.att, "p_value": est.p_value, "pre_fit_nrmse": est.pre_fit_nrmse,
        "observed": est.observed_total, "counterfactual": est.counterfactual_total,
        "incremental": inc, "lift": est.lift,
        "intervals": {}, "spend": spend,
    }
    for lv in levels:
        lo, hi = est.incremental_interval(lv)
        base = est.counterfactual_total
        iv = {"incremental": [_num(lo), _num(hi)], "lift": [_num(lo / base), _num(hi / base)]}
        if spend and spend > 0:
            iv["per_1000"] = [_num(1000 * lo / spend), _num(1000 * hi / spend)]
            if kpi == "orders":
                # S/Delta is decreasing in Delta: low bound from the high incremental bound, and vice versa (§6)
                iv["icpa"] = [_num(spend / hi) if hi > 0 and math.isfinite(hi) else (0.0 if hi == math.inf else None),
                              _num(spend / lo) if lo > 0 else None]
            else:
                iv["iroas"] = [_num(lo / spend), _num(hi / spend)]
        out["intervals"][str(lv)] = iv
    if spend and spend > 0:
        out["per_1000"] = 1000 * inc / spend
        if kpi == "orders":
            out["icpa"] = spend / inc if inc > 0 else None
        else:
            out["iroas"] = inc / spend
    return out


def meaningful_effect(dec: dict, primary: str, spend: float | None, planned_mde: float | None,
                      counterfactual: float) -> tuple[float | None, str, str | None]:
    """§8: the smallest effect worth having, a note in words, and the basis that was used for it.

    A target that the plan locked is never replaced. It needs the cell's spend, and without the spend there is no
    threshold (None): a range that includes zero is then inconclusive, and `basis_check` says why."""
    locked = dec.get("meaningful_effect_basis")
    if locked == "target_icpa":
        if primary == "orders" and dec.get("target_icpa") and spend:
            return spend / float(dec["target_icpa"]), f"orders needed to reach the target iCPA of {dec['target_icpa']}", "target_icpa"
        return None, "", None
    if locked == "breakeven_iroas":
        if primary == "revenue" and dec.get("breakeven_iroas") and spend:
            return (spend * float(dec["breakeven_iroas"]), f"revenue needed to reach the break-even iROAS of {dec['breakeven_iroas']}",
                    "breakeven_iroas")
        return None, "", None
    if planned_mde:
        return float(planned_mde) * counterfactual, f"the planned minimum detectable lift of {float(planned_mde):.1%}", "planned_mde"
    return None, "", None


def target_unused(dec: dict, basis_kind: str | None) -> bool:
    """True when the plan locked a money target and the read could not apply it to this cell (§8)."""
    locked = dec.get("meaningful_effect_basis")
    return locked in TARGET_KINDS and basis_kind != locked


def basis_check(dec: dict, cells_out: list[dict]) -> dict | None:
    """§8, §11: say so when the read could not apply the target that the plan locked."""
    names = [cell["label"] for cell in cells_out if target_unused(dec, cell.get("meaningful_basis_kind"))]
    if not names:
        return None
    what = "target cost per extra order" if dec.get("meaningful_effect_basis") == "target_icpa" else "break-even return"
    return {"id": "basis", "title": "Worthwhile effect", "status": "warn", "blocking": False,
            "detail": (f"The plan locked a {what}. FOSIT needs the spend to apply it, and this read has no spend for "
                       f"{', '.join(names)}. FOSIT does not put another threshold in its place. "
                       "So a result whose range includes zero is inconclusive. Load the spend & delivery file.")}


def verdict(est: CellEstimate, level: float, meaningful: float | None, fit_ok: bool, needs_spend: bool = False) -> tuple[str, str]:
    """§8: positive / negative / no detectable lift / inconclusive, with the reason in plain English.

    `needs_spend`: the plan locked a target that the read could not apply, so there is no threshold (`target_unused`)."""
    lo, hi = est.incremental_interval(level)
    pct = f"{level:.0%}"
    if not fit_ok:
        return "inconclusive", "The twin didn't track these markets closely enough before the test (pre-period fit check failed)."
    if lo > 0:
        return "positive", f"The {pct} range of incremental results is entirely above zero."
    if hi < 0:
        return "negative", f"The {pct} range is entirely below zero. That's unusual for advertising: check the data and the leakage check."
    if meaningful is None and needs_spend:
        return "inconclusive", (f"The {pct} range includes zero. The plan's target needs the spend file, so the test cannot say "
                                "if it rules out a worthwhile effect.")
    if meaningful is None:
        return "inconclusive", f"The {pct} range includes zero, and the plan has no threshold for a worthwhile effect."
    if hi < meaningful:
        return "no_detectable_lift", (f"The {pct} range includes zero, and even its top ({hi:,.0f}) is below the {meaningful:,.0f} "
                                      "set as a worthwhile effect, so the test rules out an effect of that size.")
    return "inconclusive", (f"The {pct} range includes zero but also effects up to {hi:,.0f}, above the {meaningful:,.0f} set as a "
                            "worthwhile effect. The test can't tell either way.")


def _grid_for(series: CellSeries, est: CellEstimate, perms, fixed_effects: bool) -> tuple[conformal.CellGrid, tuple[bool, bool]]:
    """A cell's first grid for the comparison, and whether its own range is open below or above.

    The grid starts as the cell's widest range plus a quarter of its width on each side. The joint region is wider than
    that at the same level, so `head_to_head` grows the grid when the region reaches an edge. A side where the cell's own
    range has no end can never close: it is not grown, and the comparison at that level is reported as not defined."""
    lo, hi = est.intervals[max(est.intervals)]
    open_ends = (not math.isfinite(lo), not math.isfinite(hi))
    resid_sd = float(np.std((est.observed - est.counterfactual)[: est.n_pre]))
    scale = max(resid_sd / math.sqrt(est.n_post), 1e-9)
    lo = lo if math.isfinite(lo) else est.att - 8 * scale
    hi = hi if math.isfinite(hi) else est.att + 8 * scale
    pad = 0.25 * (hi - lo)
    return conformal.cell_grid(series.y1, series.Y0, series.n_post, est.lam, lo - pad, hi + pad,
                               n=H2H_GRID, fixed_effects=fixed_effects, perms=perms), open_ends


def _grow(w: dict, below: bool, above: bool, perms, fixed_effects: bool) -> bool:
    """Grow one cell's grid on the sides its region reached. False when nothing can grow (the cell's own range is open there)."""
    below, above = below and not w["open_ends"][0], above and not w["open_ends"][1]
    if not (below or above):
        return False
    s, more = w["series"], H2H_GRID - 1
    w["grid"] = conformal.extend_grid(w["grid"], s.y1, s.Y0, s.n_post, w["grid_lam"], more if below else 0, more if above else 0,
                                      fixed_effects=fixed_effects, perms=perms)
    return True


def head_to_head(a: dict, b: dict, kpi: str, levels, decision_level: float, perms=conformal.BLOCK, fixed_effects: bool = True) -> dict:
    """§7.2: joint conformal region for two cells, projected onto each comparison.

    The region must close inside both grids. While it reaches an edge at the widest level, the grid grows on that side
    (same step, old points kept). A level whose region still reaches an edge gets no range: a cut-off range would look
    more certain than the test is."""
    ea, eb = a["est"], b["est"]
    sa, sb = a["spend"], b["spend"]
    widest = round(1 - max(levels), 12)
    for grown in range(H2H_GROW_ROUNDS + 1):
        p = conformal.joint_p_values(a["grid"], b["grid"])
        a_lo, a_hi, b_lo, b_hi = conformal.edges_touched(p > widest)
        if not (a_lo or a_hi or b_lo or b_hi) or grown == H2H_GROW_ROUNDS:
            break
        grew_a = _grow(a, a_lo, a_hi, perms, fixed_effects) if "series" in a else False
        grew_b = _grow(b, b_lo, b_hi, perms, fixed_effects) if "series" in b else False
        if not (grew_a or grew_b):
            break
    ga, gb = a["grid"], b["grid"]
    inc_a, inc_b = ga.taus * ea.scale, gb.taus * eb.scale   # a holdout's scale is negative (§13.4); the grids map the same way
    out = {"a": a["id"], "b": b["id"], "kpi": kpi, "metrics": {}, "grid_points": int(max(len(ga.taus), len(gb.taus))),
           "grid_extended": bool(max(len(ga.taus), len(gb.taus)) > H2H_GRID)}
    have_spend = bool(sa and sb and sa > 0 and sb > 0)

    def positive_only(f):
        """iCPA is only defined where both cells have positive incremental orders (§7.1)."""
        return lambda x, y: np.where((x > 0) & (y > 0), f(np.where(x > 0, x, 1.0), np.where(y > 0, y, 1.0)), np.nan)

    metrics = {}
    if have_spend:
        metrics["delta_incremental_per_1000"] = (lambda x, y: 1000 * (x / sa - y / sb),
                                                 1000 * (ea.incremental / sa - eb.incremental / sb), 0.0)
        if kpi == "orders":
            metrics["delta_icpa"] = (positive_only(lambda x, y: sa / x - sb / y),
                                     (sa / ea.incremental - sb / eb.incremental) if ea.incremental > 0 and eb.incremental > 0 else None, 0.0)
            metrics["ratio_icpa"] = (positive_only(lambda x, y: (sa / x) / (sb / y)),
                                     ((sa / ea.incremental) / (sb / eb.incremental)) if ea.incremental > 0 and eb.incremental > 0 else None, 1.0)
        else:
            metrics["delta_iroas"] = (lambda x, y: x / sa - y / sb, ea.incremental / sa - eb.incremental / sb, 0.0)
    metrics["delta_incremental"] = (lambda x, y: x - y, ea.incremental - eb.incremental, 0.0)

    regions = {lv: p > round(1 - lv, 12) for lv in levels}
    cut_off = {lv: any(conformal.edges_touched(region)) for lv, region in regions.items()}
    out["open_levels"] = [str(lv) for lv in levels if cut_off[lv]]
    for name, (f, point, null) in metrics.items():
        m = {"estimate": _num(point) if point is not None else None, "null": null, "intervals": {}}
        for lv in levels:
            lo, hi = conformal.project(regions[lv], inc_a, inc_b, f)
            defined = math.isfinite(lo) and math.isfinite(hi) and not cut_off[lv]
            m["intervals"][str(lv)] = [_num(lo), _num(hi)] if defined else None
        iv = m["intervals"].get(str(decision_level))
        m["distinguishable"] = None if iv is None else bool(iv[0] > null or iv[1] < null)
        m["note"] = ("" if iv is not None else
                     "Not defined: the range of the difference has no end that the test can find. The test cannot tell the cells apart."
                     if cut_off.get(decision_level) else
                     "Not defined: at least one cell can't be distinguished from zero incremental orders. Compare incremental orders per 1,000 instead.")
        out["metrics"][name] = m
    return out


def run_read(panel: Panel, commitment: dict, spend: SpendData | None, today: str, appendix: dict | None = None,
             plan_hash: str = "", progress=None, plan_ok: bool | None = None) -> dict:
    c = commitment
    if c.get("design", {}).get("type") == "crossover":      # §14: halves take turns; its own exact test
        from .crossover import run_read_crossover
        return run_read_crossover(panel, c, spend, today, plan_hash, plan_ok)
    d = c["dates"]
    method = c["method"]
    alpha = float(method["alpha"])
    levels = tuple(sorted(float(x) for x in method.get("report_levels", [0.9, 0.95])))
    decision_level = round(1 - alpha, 12)
    if decision_level not in levels:
        levels = tuple(sorted(set(levels) | {decision_level}))
    est_levels = tuple(sorted(set(levels) | {evidence.DIRECTIONAL_LEVEL}))    # §19: one more range, for the grade only
    perms = _perms(method)
    fixed_effects = bool(method.get("fixed_effects", True))
    min_nonzero = float(method.get("donor_min_nonzero_share", 0.5))
    scale_donors = method.get("donor_scale") == "cell_level"       # §4.6; plans without the field read as before
    change = intervention(c)                                       # §21; plans without the field are launches

    errors = []
    first, last = panel.dates[0], panel.dates[-1]
    pre_start, pre_missing = history_start(first, d)
    if pre_start is None or pd.Timestamp(d["pre_end"]) > last:
        need = pd.Timestamp(d["pre_end"]) - pd.Timedelta(days=MIN_PRE_DAYS - 1)
        errors.append(f"The sales file runs from {first:%Y-%m-%d} to {last:%Y-%m-%d}. FOSIT needs at least the last 8 weeks "
                      f"of the plan's history, from {need:%Y-%m-%d} to {d['pre_end']}. Add these days to the file.")
    if pd.Timestamp(d["test_start"]) > last:
        errors.append(f"The sales file ends {last:%Y-%m-%d}, before the test started on {d['test_start']}.")
    holdout = c.get("design", {}).get("type") == "national_holdout"
    plan_geos = {cell["id"]: set(cell["geo_ids"]) for cell in c["cells"]}
    present = set(panel.geos)
    missing_cells = sorted(set().union(*plan_geos.values()) - present)
    if holdout:
        # The campaign runs nearly everywhere; a market with no sales rows simply drops out of its total (§13.4)
        plan_geos = {k: g & present for k, g in plan_geos.items()}
    elif missing_cells:
        errors.append(f"{len(missing_cells)} test markets have no sales rows: {', '.join(missing_cells[:8])}.")
    if holdout and not set(c["control"]["geo_ids"]) & present:
        errors.append("A national holdout plan needs holdout markets with sales rows.")
    if errors:
        return {"ok": False, "errors": errors}

    end = min(pd.Timestamp(d["cooldown_end"]), last)
    interim, late_days = is_interim(pd.Timestamp(d["cooldown_end"]), end, today)
    if not interim and end < pd.Timestamp(d["test_end"]):
        interim = True      # the grace covers cooldown days only, never days with ads
    pre_cols = np.arange(panel.day(pre_start), panel.day(d["pre_end"]) + 1)
    post_cols = np.arange(panel.day(d["test_start"]), panel.day(end) + 1)
    test_days = min(len(post_cols), (pd.Timestamp(d["test_end"]) - pd.Timestamp(d["test_start"])).days + 1)
    control = [g for g in c["control"]["geo_ids"] if g in present]
    missing_control = sorted(set(c["control"]["geo_ids"]) - present)
    kpis = [k for k in [c["kpi"]["primary"], *c["kpi"].get("secondary", [])] if k in panel.kpis]
    spend_by = spend.spend_by_cell() if spend else {}
    # The planned MDE is locked in the commitment (plans from FOSIT 0.1.0 have it only in the unhashed appendix)
    by_label = {cell["label"]: cell["id"] for cell in c["cells"]}
    planned_mde = (c["decision"].get("planned_mde_lift") or
                   {by_label[m["label"]]: m["mde"] for m in (appendix or {}).get("mde", []) if m.get("mde") and m.get("label") in by_label})

    # §9.3: plans can lock the pre-period fit check on weekly totals (small advertisers); older plans are day by day
    fit_period = 7 if thresholds_period(c) == "week" else 1
    # §5.6: plans that lock placebo calibration get conformal ranges checked against placebo cells
    n_placebos = int((method.get("placebo_calibration") or {}).get("n", 0))
    cells_out, work = [], {}
    total_steps = len(kpis) * len(c["cells"]) * 2
    step = 0
    for ki, kpi in enumerate(kpis):
        for ci, cell in enumerate(c["cells"]):
            if holdout:
                est = estimate_holdout(panel, kpi, control, sorted(plan_geos[cell["id"]]), pre_cols, post_cols,
                                       method.get("test_statistic", "abs_sum"), est_levels, fixed_effects, perms, min_nonzero)
                series = est.series
            else:
                series = cell_series(panel, kpi, sorted(plan_geos[cell["id"]]), control, pre_cols, post_cols, min_nonzero, scale_donors)
                est = estimate(series, method.get("test_statistic", "abs_sum"), est_levels, fixed_effects, kpi=kpi, perms=perms)
            cal = None
            if n_placebos:
                target = est.index if holdout else est
                z = placebo_errors(panel, kpi, len(control) if holdout else len(plan_geos[cell["id"]]),
                                   sorted(plan_geos[cell["id"]]) if holdout else control, pre_cols, post_cols,
                                   holdout=holdout, n=n_placebos, seed=[int(method.get("seed", 0)), ci, ki],
                                   fixed_effects=fixed_effects, min_nonzero_share=min_nonzero,
                                   scale_donors=scale_donors and not holdout)
                cal = calibrate(target, z, est_levels)
            money = spend_change(spend, cell["id"], plan_geos[cell["id"]], change)
            cell_spend = spend_by.get(cell["id"])
            if money is not None:       # §21.2: the change in spend counts, and a lower spend has no cost per extra order
                cell_spend = money["delta"] if change["type"] not in LOWER_SPEND and (money["delta"] or 0) > 0 else None
            work[(kpi, cell["id"])] = {"id": cell["id"], "series": series, "est": est, "spend": cell_spend, "money": money,
                                       "placebo": cal.to_dict() if cal else ({"n": 0} if n_placebos else None)}
            step += 1
            if progress:
                progress({"stage": "estimate", "done": step, "total": total_steps})

    budgets = {cell["id"]: float(cell["budget"]) for cell in c["cells"]}
    thresholds = c["thresholds"]
    for cell in c["cells"]:
        cid = cell["id"]
        kpi_out = {}
        fit_checks = []
        for kpi in kpis:
            w = work[(kpi, cid)]
            est = w["est"]
            m = business_metrics(est, kpi, w["spend"], levels)
            limit = thresholds["pre_fit_nrmse_max"].get(cid, {}).get(kpi)
            m["pre_fit_nrmse"] = est.pre_fit(fit_period)
            m["pre_fit_period"] = "week" if fit_period == 7 else "day"
            m["pre_fit_limit"] = limit
            m["pre_fit_ok"] = True if limit is None else m["pre_fit_nrmse"] <= limit
            fit_checks.append({"kpi": kpi, "nrmse": m["pre_fit_nrmse"], "limit": limit, "ok": m["pre_fit_ok"],
                               "period": m["pre_fit_period"]})
            m["series"] = {"dates": [x.strftime("%Y-%m-%d") for x in est.dates], **est.chart(),
                           "n_pre": est.n_pre, "test_days": test_days}
            top = sorted(est.weights.items(), key=lambda kv: -abs(kv[1]))[:12]
            m["placebo"] = w["placebo"]
            m["under_the_hood"] = {"lambda": est.lam, "top_weights": [{"geo_id": g, "weight": wt} for g, wt in top],
                                   "negative_weight_sum": float(sum(v for v in est.weights.values() if v < 0)),
                                   "donors": len(est.weights), "dropped_donors": est.dropped_donors,
                                   "tests_evaluated": len(est.evaluated)}
            if not holdout:             # §21.4: the simple check, on the totals of the same markets and days
                cols = np.concatenate([pre_cols, post_cols])
                mat = panel.kpis[kpi]
                did = simple_did(mat[np.ix_(panel.rows(sorted(plan_geos[cid])), cols)].sum(axis=0),
                                 mat[np.ix_(panel.rows(control), cols)].sum(axis=0), len(pre_cols))
                if did:
                    lo, hi = est.incremental_interval(max(levels))
                    did["inside_range"] = bool(lo <= did["incremental"] <= hi)
                m["simple_check"] = did
            if change["type"] in LOWER_SPEND:
                m["cut"] = cut_metrics(est, (w["money"] or {}).get("delta"), levels, kpi)
            kpi_out[kpi] = m
        primary = c["kpi"]["primary"]
        pest = work[(primary, cid)]["est"]
        spend_k = work[(primary, cid)]["spend"]
        dec = c["decision"]
        fit_ok = all(f["ok"] for f in fit_checks if f["kpi"] == primary)
        if change["type"] in LOWER_SPEND:
            meaningful, basis_note, basis_kind = drop_limit(change, planned_mde.get(cid), pest.test_counterfactual(test_days))
            v, why = verdict_cut(pest, decision_level, meaningful, fit_ok)
        else:
            meaningful, basis_note, basis_kind = meaningful_effect(dec, primary, spend_k, planned_mde.get(cid),
                                                                   pest.test_counterfactual(test_days))
            v, why = verdict(pest, decision_level, meaningful, fit_ok, target_unused(dec, basis_kind))
        v, why, provisional = early(v, why, interim, d["cooldown_end"])
        ev = evidence.grade(v, pest.incremental_interval(evidence.DIRECTIONAL_LEVEL), usable=fit_ok, interim=interim,
                            ceiling_reasons=ceilings(c, plan_ok))
        launch = change["type"] == "launch"
        leak = leakage(spend, cid, plan_geos, set(c["control"]["geo_ids"]), set(c["excluded"]["geo_ids"])) if spend and launch else None
        cells_out.append({"id": cid, "label": cell["label"], "budget": budgets[cid], "spend": spend_k, "n_geos": len(plan_geos[cid]),
                          "kpis": kpi_out, "verdict": v, "verdict_reason": why,
                          "meaningful_effect": meaningful, "meaningful_basis": basis_note, "meaningful_basis_kind": basis_kind,
                          "fit_checks": fit_checks, "leakage": leak, "evidence": ev,
                          **({} if launch else {"spend_change": work[(primary, cid)]["money"]}), **provisional})

    h2h = []
    if len(c["cells"]) > 1:
        for kpi in kpis:
            grids = {}
            for cell in c["cells"]:
                w = work[(kpi, cell["id"])]
                grid_est = w["est"].index if holdout else w["est"]
                w["grid"], w["open_ends"] = _grid_for(w["series"], grid_est, perms, fixed_effects)
                w["grid_lam"] = grid_est.lam
                grids[cell["id"]] = w
                step += 1
                if progress:
                    progress({"stage": "head_to_head", "done": step, "total": total_steps})
            for a, b in combinations(c["cells"], 2):
                h = head_to_head(grids[a["id"]], grids[b["id"]], kpi, levels, decision_level, perms, fixed_effects)
                h["a_label"], h["b_label"] = a["label"], b["label"]
                h2h.append(hold_comparison(h) if interim else h)

    checks = _checks(c, cells_out, spend, budgets, interim, end, today, missing_control, holdout,
                     missing_cells if holdout else [], late_days, change["type"])
    hist = history_check(d, pre_start, pre_missing)
    if hist:
        checks.append(hist)
    basis = basis_check(c["decision"], cells_out)
    if basis:
        checks.append(basis)
    result = {
        "ok": True, "interim": interim, "read_on": today, "design": "national_holdout" if holdout else "geo_cells",
        "change": change["type"], "directional_level": evidence.DIRECTIONAL_LEVEL,
        "window": {"pre_start": pre_start.strftime("%Y-%m-%d"), "pre_end": d["pre_end"], "start": d["test_start"],
                   "end": end.strftime("%Y-%m-%d"), "planned_end": d["cooldown_end"], "days": len(post_cols), "test_days": test_days},
        "alpha": alpha, "decision_level": decision_level, "levels": list(levels),
        "permutations": {"kind": perms.kind, "n": perms.n if perms.kind == "iid" else len(pre_cols) + len(post_cols)},
        "primary_kpi": c["kpi"]["primary"], "primary_metric": c["decision"]["primary_metric"],
        "cells": cells_out, "head_to_head": h2h, "checks": checks,
    }
    result["csv"] = results_csv(result, plan_hash)
    return _clean(result)


def _change_checks(cells_out, spend, budgets, th, kind: str) -> list[dict]:
    """§21.5: for a test that changes the spend, the two money checks ask if the change happened."""
    lower = kind in LOWER_SPEND
    out = [{"id": "leakage", "title": "Control markets", "status": "pass" if spend is not None else "warn", "blocking": False,
            "detail": ("FOSIT counted only the spend in the test markets. " if spend is not None else "No spend & delivery file loaded. ")
            + "In this test the control markets keep their usual ads, and FOSIT cannot see if those changed. "
              "Ask the vendor to confirm that nothing changed there."}]
    problems, unknown = [], []
    for cell in cells_out:
        money = cell.get("spend_change") or {}
        delta, planned = money.get("delta"), budgets[cell["id"]]
        if delta is None:
            unknown.append(cell["label"])
        elif delta < float(th["min_budget_delivery"]) * planned:
            problems.append(f"{cell['label']}: the spend went {'down' if lower else 'up'} by {max(delta, 0):,.0f}, and the plan says {planned:,.0f}")
    word = "saving" if lower else "extra spend"
    if unknown:
        need = ("the usual spend in the plan" + ("" if kind == "pause" else " and the spend file")) if lower else "the spend file"
        detail = f"FOSIT cannot work out the {word} for {', '.join(unknown)}: it needs {need}."
    elif problems:
        detail = "; ".join(problems) + ". A smaller change in spend gives a smaller effect, so the test is weaker than planned."
    else:
        detail = f"The {word} was as large as the plan says."
    out.append({"id": "spend_balance", "title": "Change in spend", "status": "warn" if unknown or problems else "pass",
                "blocking": False, "detail": detail})
    return out


def _checks(c, cells_out, spend, budgets, interim, end, today, missing_control, holdout=False, missing_campaign=(),
            late_days=0, kind: str = "launch") -> list[dict]:
    """§11 data-based checks. Plan match and external shocks are added by the UI (they need the user)."""
    th = c["thresholds"]
    out = []
    fit_bad = [f"{cell['label']} ({f['kpi']}{', on weekly totals' if f.get('period') == 'week' else ''}: {f['nrmse']:.1%} > {f['limit']:.1%})"
               for cell in cells_out for f in cell["fit_checks"] if not f["ok"]]
    ok_text = ("The holdout's twin tracked the holdout markets within the plan's limit before the test." if holdout
               else "Every cell's twin tracked its markets within the plan's limits before the test.")
    out.append({"id": "pre_fit", "title": "Pre-period fit", "status": "warn" if fit_bad else "pass", "blocking": True,
                "detail": ("Twin fit is above the plan's limit for " + "; ".join(fit_bad) + ". Affected cells are reported as inconclusive.")
                if fit_bad else ok_text})
    if kind != "launch":
        out.extend(_change_checks(cells_out, spend, budgets, th, kind))
    elif spend is None:
        out.append({"id": "leakage", "title": "Geo leakage", "status": "warn", "blocking": False,
                    "detail": "No spend & delivery file loaded, so leakage can't be checked."})
        out.append({"id": "spend_balance", "title": "Spend balance", "status": "warn", "blocking": False,
                    "detail": "No spend & delivery file loaded: iCPA and iROAS can't be computed."})
    else:
        warn_share = float(th["leakage_warn_share"])
        lk = []
        for cell in cells_out:
            l = cell["leakage"]
            if l and (l["leak_share"] > warn_share or l["unverifiable_share"] > warn_share):
                lk.append(f"{cell['label']}: {l['leak_share']:.1%} outside its markets, {l['unverifiable_share']:.1%} unverifiable")
        if holdout:
            detail = (("; ".join(lk) + ". Ads in the holdout markets push the measured effect toward zero.") if lk
                      else f"At most {warn_share:.0%} of impressions landed in the holdout markets or couldn't be placed.")
        else:
            detail = (("; ".join(lk) + ". Ads in control markets push lift toward zero; ads in another cell's markets blur the comparison.")
                      if lk else f"Every cell delivered at most {warn_share:.0%} of impressions outside its own markets.")
        out.append({"id": "leakage", "title": "Geo leakage", "status": "warn" if lk else "pass", "blocking": False, "detail": detail})
        total_budget = sum(budgets.values())
        total_spend = sum((cell["spend"] or 0) for cell in cells_out)
        tol = float(th["spend_share_tolerance_pp"]) / 100
        problems = []
        for cell in cells_out:
            s = cell["spend"] or 0
            planned = budgets[cell["id"]] / total_budget if total_budget else 0
            real = s / total_spend if total_spend else 0
            if len(cells_out) > 1 and abs(real - planned) > tol:
                problems.append(f"{cell['label']} got {real:.0%} of spend vs {planned:.0%} planned")
            if s < float(th["min_budget_delivery"]) * budgets[cell["id"]]:
                problems.append(f"{cell['label']} spent {s:,.0f} of its {budgets[cell['id']]:,.0f} budget")
        if total_budget <= 0:           # §22: a look back has no planned budgets to compare with
            out.append({"id": "spend_balance", "title": "Spend", "status": "pass", "blocking": False,
                        "detail": "No budget was planned, so FOSIT uses the spend in the file as it is."})
        else:
            out.append({"id": "spend_balance", "title": "Spend balance", "status": "warn" if problems else "pass", "blocking": False,
                        "detail": ("; ".join(problems) + ". iCPA and iROAS use actual spend, so they stay correct.") if problems
                        else "Spend matched the planned split and budgets."})
    out.append(timing_check(c["dates"]["cooldown_end"], end, interim, late_days))
    if missing_control:
        out.append({"id": "control_coverage", "title": "Holdout markets" if holdout else "Control markets", "status": "warn",
                    "blocking": False,
                    "detail": (f"{len(missing_control)} holdout markets have no sales rows and were left out of the holdout."
                               if holdout else f"{len(missing_control)} control markets have no sales rows and were left out of the twins.")})
    if missing_campaign:
        out.append({"id": "campaign_coverage", "title": "Campaign markets", "status": "warn", "blocking": False,
                    "detail": f"{len(missing_campaign)} campaign markets have no sales rows, so their sales (and any lift there) aren't counted."})
    return out


def results_csv(result: dict, plan_hash: str) -> str:
    """Long-format results file (schema/results.table.json)."""
    rows = []
    lv90, lv95 = "0.9", "0.95"

    def add(scope, cid, label, kpi, metric, est, ivs=None, primary=False, verdict="", note="", ref=""):
        i90 = (ivs or {}).get(lv90) or [None, None]
        i95 = (ivs or {}).get(lv95) or [None, None]
        rows.append({"plan_hash": plan_hash, "scope": scope, "cell_id": cid, "cell_label": label, "kpi": kpi, "metric": metric,
                     "estimate": est, "ci90_low": i90[0], "ci90_high": i90[1], "ci95_low": i95[0], "ci95_high": i95[1],
                     "primary": primary, "verdict": verdict, "note": note, "method_ref": ref})

    for cell in result["cells"]:
        for kpi, m in cell["kpis"].items():
            iv = {lv: x for lv, x in m["intervals"].items()}
            pick = lambda key: {lv: v.get(key) for lv, v in iv.items()}
            is_primary = kpi == result["primary_kpi"]
            add("cell", cell["id"], cell["label"], kpi, "observed", m["observed"], ref="#6-business-metrics")
            add("cell", cell["id"], cell["label"], kpi, "counterfactual", m["counterfactual"], ref="#6-business-metrics")
            add("cell", cell["id"], cell["label"], kpi, "incremental", m["incremental"], pick("incremental"),
                verdict=cell["verdict"] if is_primary else "", primary=is_primary and result["primary_metric"] == "cell_lift",
                note="early read: no verdict before the plan's end" if is_primary and result.get("interim") else "",
                ref="#6-business-metrics")
            add("cell", cell["id"], cell["label"], kpi, "lift_pct", m["lift"], pick("lift"), ref="#6-business-metrics")
            add("cell", cell["id"], cell["label"], kpi, "p_value", m["p_value"], ref="#51-testing-a-hypothesized-effect")
            add("cell", cell["id"], cell["label"], kpi, "pre_fit_nrmse", m["pre_fit_nrmse"], ref="#45-pre-period-fit")
            if m.get("spend"):
                add("cell", cell["id"], cell["label"], kpi, "spend", m["spend"], ref="#6-business-metrics")
                add("cell", cell["id"], cell["label"], kpi, "incremental_per_1000", m.get("per_1000"), pick("per_1000"), ref="#6-business-metrics")
                if kpi == "orders":
                    add("cell", cell["id"], cell["label"], kpi, "icpa", m.get("icpa"), pick("icpa"),
                        note="" if (iv.get(lv90) or {}).get("icpa", [None, None])[1] is not None else "upper bound unbounded",
                        ref="#6-business-metrics")
                else:
                    add("cell", cell["id"], cell["label"], kpi, "iroas", m.get("iroas"), pick("iroas"), ref="#6-business-metrics")
    for h in result["head_to_head"]:
        for name, m in h["metrics"].items():
            add("head_to_head", f"{h['a']}|{h['b']}", f"{h['a_label']} vs {h['b_label']}", h["kpi"], name, m["estimate"],
                m["intervals"], primary=name == result["primary_metric"],
                verdict="" if m["distinguishable"] is None else ("distinguishable" if m["distinguishable"] else "not_distinguishable"),
                note=m["note"], ref="#7-head-to-head")
    buf = io.StringIO()
    pd.DataFrame(rows).to_csv(buf, index=False)
    return buf.getvalue()


def _clean(obj):
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return f if math.isfinite(f) else None
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    return obj
