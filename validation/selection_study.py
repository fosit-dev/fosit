"""Selection study: is the planned sensitivity too good, because the design is picked and sized on the same weeks?

The planner searches the market splits on the history, sizes the five best with a power simulation on the same history,
and puts the design with the smallest minimum detectable lift (MDE) first (METHODOLOGY.md §9-§10). The smallest of five
noisy numbers runs low. This study measures what that costs: it plans as the app does, then reads fresh data in which
cell 1 has a lift equal to the planned MDE of the design in use. It does this twice per panel: with the design the
planner ranks first, and with one of the other four that got a power simulation, drawn at random. Each design is judged
at its own planned MDE, where the plan promises 80% "positive". It answers issue 4 of the first outside review.

The history here is long enough for the power simulation to use the same pre-period length as the read (the calibration
study's history is shorter: its simulation uses 8 weeks and its read 18, which makes its plans look careful).

    python validation/selection_study.py --seeds 200 --workers 6 --out selection_rows.csv
    python validation/selection_study.py --seeds 200 --power-target 0.9       # what a planning margin would buy
    python validation/selection_study.py --seeds 200 --unit state             # 51 states in place of 250 metro areas

`--power-target` sizes every design for a higher share of detecting windows than the 80% the plan promises, as the
crossover planner already does (METHODOLOGY.md §14.4). The study then reports how often a real test detects that MDE.
"""
import argparse
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from calibration_study import COOLDOWN, PRE, TEST_DAYS, TEST_END, TEST_START, commitment_for  # noqa: E402
from stress_study import se  # noqa: E402
from fosit import api, synthetic  # noqa: E402
from fosit.panel import load_kpi_history  # noqa: E402
from fosit.power import SPARE_DAYS  # noqa: E402
from fosit.read import run_read  # noqa: E402

WINDOWS = 10                                                            # the planner's placebo windows (power.PowerConfig.n_windows)
HISTORY = PRE + TEST_DAYS + COOLDOWN + 7 * (WINDOWS - 1)                # every window gets the read's full pre-period
assert HISTORY - (TEST_DAYS + COOLDOWN) - SPARE_DAYS >= PRE
POWER_DESIGNS = 5                                                       # the app's default


def panel_for(seed: int, unit: str = "cbsa") -> pd.DataFrame:
    """The calibration study's panels, with a longer history."""
    n_days = HISTORY + TEST_DAYS + COOLDOWN
    attrs = api.geo_attributes(unit)
    if unit == "cbsa":
        end = (pd.Timestamp(TEST_START) + pd.Timedelta(days=TEST_DAYS + COOLDOWN - 1)).strftime("%Y-%m-%d")
        return synthetic.sample_cbsa_history(attrs, end, n_days=n_days, seed=200 + seed)
    ids = [a["geo_id"] for a in attrs]
    pop = np.array([a["population"] for a in attrs], float)
    sizes = pop / 1e5 * 2.0 * np.exp(np.random.default_rng(100 + seed).normal(0, 0.25, len(ids)))      # about 6,500 orders a day
    start = (pd.Timestamp(TEST_START) - pd.Timedelta(days=HISTORY)).strftime("%Y-%m-%d")
    return synthetic.make_panel(n_days=n_days, start=start, seed=200 + seed, geo_ids=ids, sizes=sizes)[0]


def mde_of(d: dict) -> float | None:
    return d["power"]["cells"][0]["curves"][0]["mde"] if d.get("power") else None


def one_seed(args) -> list[dict]:
    seed, placebos, power_target, unit, donor_scale = args
    t0 = time.time()
    df = panel_for(seed, unit)
    api.load_history(df[df.date < TEST_START].to_csv(index=False), unit)
    found = api.find_designs({"design": "geo_cells", "n_cells": 2, "pre_days": PRE, "durations": [TEST_DAYS], "seed": seed,
                              "budgets": [100000] * 2, "power_designs": POWER_DESIGNS, "placebos": placebos, "fit_period": "auto",
                              "power_target": power_target, "donor_scale": donor_scale or api.DONOR_SCALE})
    sized = [(rank, d) for rank, d in enumerate(found["designs"]) if d.get("power")]
    if len(sized) < 2 or mde_of(sized[0][1]) is None:
        return [{"seed": seed, "role": "not usable", "sized": len(sized)}]
    others = [(rank, d) for rank, d in sized[1:] if mde_of(d) is not None]
    picks = [("first", *sized[0])]
    if others:
        picks.append(("other", *others[int(np.random.default_rng(5000 + seed).integers(len(others)))]))
    in_test = df.date.between(TEST_START, TEST_END)
    rows = []
    for role, rank, d in picks:
        mde = mde_of(d)
        c = commitment_for(d, seed, placebos, mde, donor_scale=found["donor_scale"])
        c["dates"]["pre_start"] = (pd.Timestamp(TEST_START) - pd.Timedelta(days=PRE)).strftime("%Y-%m-%d")
        m0 = df.geo_id.isin(d["cells"][0]) & in_test
        for name, lift in (("none", 0.0), ("MDE", mde)):
            full = df.copy()
            extra = np.random.default_rng(seed).poisson(lift * full.loc[m0, "orders"].to_numpy())
            full.loc[m0, "orders"] += extra
            panel, _ = load_kpi_history(full.to_csv(index=False))
            r = run_read(panel, c, None, "2027-01-01")
            cell = r["cells"][0]
            lo, hi = cell["kpis"]["orders"]["intervals"]["0.9"]["incremental"]
            rows.append({"seed": seed, "role": role, "rank": rank, "lift_name": name, "mde": mde,
                         "mde_other_cell": d["power"]["cells"][1]["curves"][0]["mde"], "fit": max(d["fit"]),
                         "sim_pre_days": d["power"]["cells"][0]["curves"][0]["pre_days"], "windows": d["power"]["cells"][0]["curves"][0]["windows"],
                         "truth": int(extra.sum()), "estimate": cell["kpis"]["orders"]["incremental"],
                         "covered": bool(lo <= extra.sum() <= hi), "verdict": cell["verdict"],
                         "verdict_other": r["cells"][1]["verdict"], "n_sized": len(sized)})
    for row in rows:
        row["seconds"] = time.time() - t0
    return rows


def rate(x: pd.Series) -> str:
    p = float(x.mean())
    return f"{p:5.1%} ± {np.sqrt(p * (1 - p) / len(x)):.1%}"


def summarise(r: pd.DataFrame) -> None:
    bad = r[r.role == "not usable"]
    r = r[r.role != "not usable"].copy()
    first = r[r.role == "first"]
    print(f"  panels with a sized first design: {first.seed.nunique()}; not usable: {len(bad)}; "
          f"the power simulation used {int(first.sim_pre_days.median())} pre-period days and {int(first.windows.median())} windows")
    for role, what in (("first", "the design the planner ranks first"), ("other", "another sized design, drawn at random")):
        a = r[r.role == role]
        if a.empty:
            continue
        hit, null = a[a.lift_name == "MDE"], a[a.lift_name == "none"]
        print(f"\n  {what} ({hit.seed.nunique()} panels; median planned MDE {hit.mde.median():.1%}, median fit {hit.fit.median():.1%}):")
        print(f"    'positive' with a lift equal to its planned MDE (promise: 80%): {rate(hit.verdict == 'positive')}")
        print(f"    90% range covers the truth:                                  {rate(hit.covered)}")
        print(f"    'positive' with no effect, both cells (nominal 5%):          {rate(pd.concat([null.verdict, null.verdict_other]) == 'positive')}")
        err = (hit.estimate - hit.truth) / hit.truth
        print(f"    relative error of the estimate:                              {err.mean():+.1%} ± {se(err):.1%}")
    hit = r[r.lift_name == "MDE"]
    wide = hit.assign(x=(hit.verdict == "positive").astype(float)).pivot(index="seed", columns="role", values="x").dropna()
    if len(wide) > 2:
        d = wide["first"] - wide["other"]
        m = hit.pivot(index="seed", columns="role", values="mde").dropna()
        print(f"\n  Same panel, first minus other ({len(wide)} panels): 'positive' at its own planned MDE {d.mean():+.1%} ± {se(d):.1%}; "
              f"planned MDE {(m['first'] - m['other']).mean():+.1%} ± {se(m['first'] - m['other']):.1%} (points of lift)")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--seeds", type=int, default=200)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--placebos", type=int, default=40)
    p.add_argument("--unit", choices=["cbsa", "state"], default="cbsa", help="250 metro areas (default) or 51 states")
    p.add_argument("--power-target", type=float, default=0.8,
                   help="share of placebo windows that must detect the planned MDE (the app: 0.8)")
    p.add_argument("--donor-scale", choices=["cell_level", "none"],
                   help="geo cells: the twin to plan and read with (§4.6). Default: the planner's own, as the app locks it "
                   "(cell_level: each donor at the cell's level). none: raw donors, as FOSIT did before")
    p.add_argument("--out", help="write one row per panel, design and lift to this CSV file")
    a = p.parse_args()
    t0 = time.time()
    with ProcessPoolExecutor(a.workers) as pool:
        rows = [r for rs in pool.map(one_seed, [(s, a.placebos, a.power_target, a.unit, a.donor_scale) for s in range(a.seeds)]) for r in rs]
    r = pd.DataFrame(rows)
    print(f"selection study: {'250 metro areas' if a.unit == 'cbsa' else '51 states'}, two cells, {a.seeds} panels, {HISTORY} days of history, the {POWER_DESIGNS} best designs sized "
          f"for {a.power_target:.0%} of placebo windows")
    summarise(r)
    print(f"\n  python {sys.version.split()[0]}, numpy {np.__version__}, pandas {pd.__version__}; {time.time() - t0:.0f} s in all")
    if a.out:
        r.to_csv(a.out, index=False, lineterminator="\n")
        print(f"  rows written to {a.out}")


if __name__ == "__main__":
    main()
