"""Calibration study (METHODOLOGY.md §5.6, §13.6): do FOSIT's ranges hold the truth as often as they claim?

    python validation/calibration_study.py --design cells|holdout|split --unit state|cbsa [--seeds 200]
                                           [--placebos 40] [--workers 4]

For each seed: synthetic daily orders (50 states + DC, or the 250 largest metro areas), plan
exactly as the app does (api.find_designs: market search, then power), then read the plan twice:
once with no effect, once with extra orders equal to the planned minimum detectable lift added to
the first cell's markets on ads-on days ("holdout": one campaign everywhere except a holdout;
"split": two vendors share every market that isn't held out, METHODOLOGY.md §13.7). `--placebos 0` reads
without placebo calibration, for comparison. Reports how often the 90% range covers the truth,
false positives, detections, bias, and (two cells) how often the head-to-head range covers the
true difference. A plan the planner cannot size (no tested lift reaches the power target) is read
with no effect only and counted: it has no planned MDE, so it is not in the "lift = MDE" rows.
Everything is seeded; the same command gives the same table. `--out` saves one row per read.
"""

import argparse
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "core"))
from fosit import api, synthetic  # noqa: E402
from fosit.panel import load_kpi_history  # noqa: E402
from fosit.read import run_read  # noqa: E402

TEST_START, PRE, TEST_DAYS, COOLDOWN = "2026-09-07", 126, 28, 7


def panel_for(unit: str, seed: int, orders_per_day: float | None = None) -> pd.DataFrame:
    attrs = api.geo_attributes(unit)
    start = (pd.Timestamp(TEST_START) - pd.Timedelta(days=PRE)).strftime("%Y-%m-%d")
    n_days = PRE + TEST_DAYS + COOLDOWN
    if unit == "cbsa":
        end = (pd.Timestamp(start) + pd.Timedelta(days=n_days - 1)).strftime("%Y-%m-%d")
        return synthetic.sample_cbsa_history(attrs, end, n_days=n_days, seed=200 + seed)
    ids = [a["geo_id"] for a in attrs]
    pop = np.array([a["population"] for a in attrs], float)
    per_100k = orders_per_day / (pop.sum() / 1e5) if orders_per_day else 2.0      # default: about 6,500 orders a day
    sizes = pop / 1e5 * per_100k * np.exp(np.random.default_rng(100 + seed).normal(0, 0.25, len(ids)))
    return synthetic.make_panel(n_days=n_days, start=start, seed=200 + seed, geo_ids=ids, sizes=sizes)[0]


TEST_END = (pd.Timestamp(TEST_START) + pd.Timedelta(days=TEST_DAYS - 1)).strftime("%Y-%m-%d")


def commitment_for(d: dict, seed: int, placebos: int, mde: float | None, holdout: bool = False,
                   donor_scale: str | None = None) -> dict:
    """The part of a locked plan that the read needs, for one planned design (also used by the other studies).

    donor_scale: the planner's answer (find_designs()["donor_scale"]). Like the app's lock step, the plan gets the twin
    that the search scored and the simulation sized (§4.6); None leaves the field out."""
    start = (pd.Timestamp(TEST_START) - pd.Timedelta(days=PRE)).strftime("%Y-%m-%d")
    test_end = TEST_END
    commitment = {
        "dates": {"pre_start": start, "pre_end": (pd.Timestamp(TEST_START) - pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
                  "test_start": TEST_START, "test_end": test_end,
                  "cooldown_end": (pd.Timestamp(test_end) + pd.Timedelta(days=COOLDOWN)).strftime("%Y-%m-%d")},
        "method": {"alpha": 0.1, "report_levels": [0.9], "permutations": {"kind": "moving_block"}, "test_statistic": "abs_sum",
                   "fixed_effects": True, "donor_min_nonzero_share": 0.5, "seed": seed,
                   **({"placebo_calibration": {"n": placebos}} if placebos else {}),
                   **({"donor_scale": donor_scale} if donor_scale and not holdout else {})},
        "cells": [{"id": f"cell_{i + 1}", "label": f"Cell {i + 1}", "geo_ids": g, "budget": 100000} for i, g in enumerate(d["cells"])],
        "control": {"geo_ids": d["control"]}, "excluded": {"geo_ids": []}, "kpi": {"primary": "orders", "secondary": []},
        "thresholds": {"pre_fit_nrmse_max": {}, "leakage_warn_share": 0.05, "spend_share_tolerance_pp": 5,
                       "min_budget_delivery": 0.9, "power_target": 0.8},
        "decision": {"primary_metric": "cell_lift", "meaningful_effect_basis": "planned_mde", "planned_mde_lift": {"cell_1": mde}},
    }
    if holdout:
        commitment["design"] = {"type": "national_holdout", "ads_before_test": "off"}
    return commitment


def one_seed(args) -> list[dict]:
    seed, design, unit, placebos, orders_per_day, fit_period, donor_scale = args
    holdout = design in ("holdout", "split")
    df = panel_for(unit, seed, orders_per_day)
    api.load_history(df[df.date < TEST_START].to_csv(index=False), unit)
    n_cells = 1 if design == "holdout" else 2
    found = api.find_designs({"design": "national_holdout" if holdout else "geo_cells", "n_cells": n_cells,
                              "pre_days": PRE, "durations": [TEST_DAYS], "seed": seed, "budgets": [100000] * n_cells,
                              "power_designs": 3, "placebos": placebos, "fit_period": fit_period,
                              "donor_scale": donor_scale or api.DONOR_SCALE})
    if not found["designs"]:
        return [{"cell": "none", "fit_period": found["fit_period"], "donor_scale": found["donor_scale"]}]
    d = found["designs"][0]
    mde = d["power"]["cells"][0]["curves"][0]["mde"]        # None: no tested lift reaches the power target
    commitment = commitment_for(d, seed, placebos, mde, holdout, found["donor_scale"])
    test_end = TEST_END
    out = []
    for multiple in (0.0, 1.0) if mde else (0.0,):          # no planned MDE, no "lift = MDE" read
        full = df.copy()
        mask = full.geo_id.isin(d["cells"][0]) & full.date.between(TEST_START, test_end)
        extra = np.random.default_rng(seed).poisson(multiple * (mde or 0.0) * full.loc[mask, "orders"].to_numpy())
        full.loc[mask, "orders"] += extra
        panel, _ = load_kpi_history(full.to_csv(index=False))
        r = run_read(panel, commitment, None, "2027-01-01")
        for i, cell in enumerate(r["cells"]):
            m = cell["kpis"]["orders"]
            lo, hi = m["intervals"]["0.9"]["incremental"]
            truth = int(extra.sum()) if i == 0 else 0
            out.append({"seed": seed, "multiple": multiple, "cell": i, "mde": mde, "truth": truth, "estimate": m["incremental"],
                        "covered": lo <= truth <= hi, "verdict": cell["verdict"], "donor_scale": found["donor_scale"]})
        for h in r["head_to_head"]:
            iv = h["metrics"]["delta_incremental"]["intervals"]["0.9"]
            out.append({"seed": seed, "multiple": multiple, "cell": "h2h", "mde": mde,
                        "defined": iv is not None, "covered": iv is not None and iv[0] <= int(extra.sum()) <= iv[1],
                        "distinguishable": bool(h["metrics"]["delta_incremental"]["distinguishable"])})
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--design", choices=["cells", "holdout", "split"], default="holdout")
    p.add_argument("--unit", choices=["state", "cbsa"], default="state")
    p.add_argument("--seeds", type=int, default=200)
    p.add_argument("--donor-scale", choices=["cell_level", "none"],
                   help="geo cells: the twin to plan and read with (§4.6). Default: the planner's own, as the app locks it "
                   "(cell_level: each donor at the cell's level). none: raw donors, as FOSIT did before")
    p.add_argument("--placebos", type=int, default=40)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--orders-per-day", type=float, help="national orders a day for state panels (default about 6,500)")
    p.add_argument("--fit-period", choices=["auto", "day", "week"], default="auto", help="how the planner judges twin fit (§9.3)")
    p.add_argument("--out", help="save one row per read to this CSV file")
    a = p.parse_args()
    if a.design == "cells":
        print("Geo cells searched, sized and read with " + ("raw donors (donor_scale = none, the twin before METHODOLOGY §4.6):"
              if a.donor_scale == "none" else "each donor at the cell's level (donor_scale = cell_level, METHODOLOGY §4.6):"))
    with ProcessPoolExecutor(a.workers) as pool:
        rows = [r for rs in pool.map(one_seed, [(s, a.design, a.unit, a.placebos, a.orders_per_day, a.fit_period, a.donor_scale)
                                               for s in range(a.seeds)]) for r in rs]
    r = pd.DataFrame(rows)
    if a.out:
        r.to_csv(a.out, index=False)
    none = int((r.cell == "none").sum())
    r = r[r.cell != "none"]
    if r.empty:
        print(f"{a.design} on {a.unit}: no design passed the fit gate for any of the {a.seeds} seeds (fit judged: {a.fit_period})")
        return
    cells = r[r.cell != "h2h"]
    null, lift = cells[cells.multiple == 0], cells[(cells.multiple > 0) & (cells.cell == 0)]
    planned = null[null.cell == 0]
    print(f"{a.design} on {a.unit}, {a.seeds} seeds, placebos={a.placebos}, orders/day={a.orders_per_day or 'default'}, "
          f"fit judged: {a.fit_period}; no design passed for {none} seeds")
    print(f"  the planner could not size the first design in {int(planned.mde.isna().sum())} of {len(planned)} panels "
          f"(read with no effect only)")
    print(f"  90% range covers zero (no effect):   {null.covered.mean():.1%}  ({len(null)} cells)")
    print(f"  'positive' with no effect:           {(null.verdict == 'positive').mean():.1%}")
    print(f"  90% range covers truth (lift = MDE): {lift.covered.mean():.1%}  ({len(lift)} cells)")
    print(f"  'positive' with lift = MDE:          {(lift.verdict == 'positive').mean():.1%}  (plan targets 80%)")
    print(f"  mean bias, incremental orders:       {((lift.estimate - lift.truth) / lift.truth).mean():+.1%}")
    print(f"  median planned MDE (sized plans):    {lift.mde.median():.1%}")
    h = r[r.cell == "h2h"]
    if len(h):
        print(f"  head-to-head range covers the true difference: {h[h.multiple == 0].covered.mean():.1%} (no effect), "
              f"{h[h.multiple > 0].covered.mean():.1%} (lift in cell 1)")
        print(f"  head-to-head calls a difference: {h[h.multiple == 0].distinguishable.mean():.1%} (no effect), "
              f"{h[h.multiple > 0].distinguishable.mean():.1%} (cell 1 at its MDE, cell 2 none)")
        print(f"  head-to-head range not defined (counted as not covering): {(~h.defined.astype(bool)).mean():.1%}")


if __name__ == "__main__":
    main()
