"""Sizing study: when the planner cannot size a design, is the test weak, or is the sales file too short?

The planner replays the test on past windows and reports the smallest lift that 80% of them detect (METHODOLOGY.md
§10.1). When no tested lift gets there, the design has no MDE. This study measures two things on synthetic data:

1. How often the first design has no MDE, by length of sales history (the default):

    python validation/sizing_study.py --seeds 100

2. What a real read does with the plans that have no MDE on 18 weeks of history, when cell 1 has a fixed lift:

    python validation/sizing_study.py --read --design cells --seeds 200       # and --design holdout

Plans are made exactly as the app makes them (api.find_designs, 40 placebo cells). Everything is seeded.
"""
import argparse
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from calibration_study import PRE, TEST_DAYS, TEST_END, TEST_START, commitment_for, panel_for  # noqa: E402
from fosit import api, synthetic  # noqa: E402  (calibration_study put core/ on the path)
from fosit.panel import load_kpi_history  # noqa: E402
from fosit.read import run_read  # noqa: E402

HISTORIES = (126, 154, 182, 224, 364)       # days of sales history before the test
LIFTS = (0.2, 0.3)


def history_for(unit: str, seed: int, days: int) -> pd.DataFrame:
    """A sales history of `days` days that ends the day before the test (the calibration study's panels, any length)."""
    attrs = api.geo_attributes(unit)
    if unit == "cbsa":
        end = (pd.Timestamp(TEST_START) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        return synthetic.sample_cbsa_history(attrs, end, n_days=days, seed=200 + seed)
    ids = [a["geo_id"] for a in attrs]
    pop = np.array([a["population"] for a in attrs], float)
    sizes = pop / 1e5 * 2.0 * np.exp(np.random.default_rng(100 + seed).normal(0, 0.25, len(ids)))
    start = (pd.Timestamp(TEST_START) - pd.Timedelta(days=days)).strftime("%Y-%m-%d")
    return synthetic.make_panel(n_days=days, start=start, seed=200 + seed, geo_ids=ids, sizes=sizes)[0]


def config(design: str, seed: int, pre_days: int, donor_scale: str | None = None) -> dict:
    holdout = design == "holdout"
    n_cells = 1 if holdout else 2
    return {"design": "national_holdout" if holdout else "geo_cells", "n_cells": n_cells, "pre_days": pre_days,
            "durations": [TEST_DAYS], "seed": seed, "budgets": [100000] * n_cells, "power_designs": 3, "placebos": 40,
            "fit_period": "auto", "donor_scale": donor_scale or api.DONOR_SCALE}


def by_history(args) -> dict:
    seed, days, unit, design, donor_scale = args
    api.load_history(history_for(unit, seed, days).to_csv(index=False), unit)
    found = api.find_designs(config(design, seed, min(PRE, days), donor_scale))
    if not found["designs"]:
        return {"history": days, "design": False}
    c = found["designs"][0]["power"]["cells"][0]["curves"][0]
    return {"history": days, "design": True, "mde": c["mde"], "pre": c["pre_days"], "windows": c["windows"],
            "flagged": bool(c.get("history_short"))}


def read_unsized(args) -> list[dict]:
    seed, unit, design, donor_scale = args
    df = panel_for(unit, seed)
    api.load_history(df[df.date < TEST_START].to_csv(index=False), unit)
    found = api.find_designs(config(design, seed, PRE, donor_scale))
    if not found["designs"]:
        return [{"seed": seed, "status": "no design"}]
    d = found["designs"][0]
    if d["power"]["cells"][0]["curves"][0]["mde"] is not None:
        return [{"seed": seed, "status": "sized"}]
    c = commitment_for(d, seed, 40, None, design == "holdout", found["donor_scale"])
    out = []
    mask = df.geo_id.isin(d["cells"][0]) & df.date.between(TEST_START, TEST_END)
    for lift in LIFTS:
        full = df.copy()
        full.loc[mask, "orders"] += np.random.default_rng(seed).poisson(lift * full.loc[mask, "orders"].to_numpy())
        panel, _ = load_kpi_history(full.to_csv(index=False))
        out.append({"seed": seed, "status": "no MDE", "lift": lift,
                    "verdict": run_read(panel, c, None, "2027-01-01")["cells"][0]["verdict"]})
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--read", action="store_true", help="read the plans that have no MDE with a fixed lift (18 weeks of history)")
    p.add_argument("--design", choices=["cells", "holdout"], default="cells")
    p.add_argument("--unit", choices=["state", "cbsa"], default="state")
    p.add_argument("--seeds", type=int, default=100)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--donor-scale", choices=["cell_level", "none"],
                   help="geo cells: the twin to plan and read with (§4.6). Default: the planner's own, as the app locks it "
                   "(cell_level: each donor at the cell's level). none: raw donors, as FOSIT did before")
    a = p.parse_args()
    t0 = time.time()
    with ProcessPoolExecutor(a.workers) as pool:
        if a.read:
            r = pd.DataFrame([x for xs in pool.map(read_unsized, [(s, a.unit, a.design, a.donor_scale) for s in range(a.seeds)]) for x in xs])
            plans = r.drop_duplicates("seed")
            print(f"sizing study, reads: {a.design} on {a.unit}, {a.seeds} panels, {PRE // 7} weeks of history; "
                  f"the first design has no MDE in {int((plans.status == 'no MDE').sum())} of {int((plans.status != 'no design').sum())} plans")
            for lift, g in (r[r.status == "no MDE"].groupby("lift") if "lift" in r else ()):     # no column when every plan is sized
                print(f"  those plans, read with a true {lift:.0%} lift in cell 1: 'positive' in {int((g.verdict == 'positive').sum())} of {len(g)}")
        else:
            r = pd.DataFrame(list(pool.map(by_history, [(s, h, a.unit, a.design, a.donor_scale) for h in HISTORIES for s in range(a.seeds)])))
            print(f"sizing study: {a.design} on {a.unit}, {a.seeds} panels per length of history, a {TEST_DAYS // 7}-week test")
            for days, g in r.groupby("history"):
                g = g[g.design]
                print(f"  {days // 7:2d} weeks of history: {int(g.pre.median()) // 7:2d} weeks before each of {int(g.windows.median())} past windows; "
                      f"no MDE in {int(g.mde.isna().sum())} of {len(g)} plans ({int(g.flagged.sum())} marked 'history too short'); "
                      f"median planned MDE of the others {g.mde.median():.1%}")
    print(f"  python {sys.version.split()[0]}, numpy {np.__version__}, pandas {pd.__version__}; {time.time() - t0:.0f} s in all")


if __name__ == "__main__":
    main()
