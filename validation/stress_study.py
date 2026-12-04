"""Stress study: does the read stay right when the test period is not like the history?

FOSIT's calibration evidence (METHODOLOGY.md §5.6) comes from its own panel generator, where the future looks like the
past. This study changes the panel in ways the generator never does, then plans and reads as the app does, and reports
how far the estimate moves. It answers an outside review's finding that a holiday surge in the test window made
estimates run high (docs/REVIEW.md).

The design is paired by seed, which is what makes it cheap. A test is planned on the history only. So the base arm and
every arm that changes only the test window share one plan, and the difference between two arms on the same panel has
far less noise than the difference between two sets of panels. One seed takes a few seconds; 200 take a few minutes.

Arms:
  base      the panel as generated
  surge     a rise in every market's sales from day 10 of the test, full after 10 more days, about N(0.4, 0.12) per
            market, absent from the history (a holiday season). Orders stay whole numbers, rounded at random, so a
            market with one order a day gets the same rise on average as a large one
  decline   the mirror image: sales fall by the same factor
  steps     10% of markets get a lasting level step exp(N(0, 0.2)) at a random date; this changes the history, so the
            arm is planned again on its own panel

For each arm the read runs with no effect, with a 10% and a 25% lift in cell 1, and with a lift equal to the planned
minimum detectable lift. Without --coverage the read skips placebo calibration: the point estimate is the same and the
read is three times faster. With --coverage the ranges are calibrated as a locked plan's are, and the summary adds
coverage and verdict rates.

    python validation/stress_study.py --seeds 200 --workers 6
    python validation/stress_study.py --seeds 200 --workers 6 --coverage --out stress_rows.csv
"""
import argparse
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from calibration_study import COOLDOWN, PRE, TEST_DAYS, TEST_END, TEST_START, commitment_for, panel_for  # noqa: E402
from fosit import api  # noqa: E402  (calibration_study put core/ on the path)
from fosit import read as read_module  # noqa: E402
from fosit.estimate import cell_series, estimate  # noqa: E402
from fosit.panel import load_kpi_history  # noqa: E402
from fosit.read import run_read  # noqa: E402

ARMS = ("base", "surge", "decline", "steps")
FIXED_LIFTS = {"none": 0.0, "10%": 0.10, "25%": 0.25}
SURGE_START, SURGE_RAMP, SURGE_MEAN, SURGE_SD = 10, 10, 0.4, 0.12


def surge_factor(df: pd.DataFrame, seed: int) -> np.ndarray:
    """1 + a market's amplitude x a ramp that is 0 before day 10 of the test and 1 from day 20 on."""
    geos = np.sort(df.geo_id.unique())
    amp = dict(zip(geos, np.random.default_rng(7000 + seed).normal(SURGE_MEAN, SURGE_SD, len(geos))))
    k = (pd.to_datetime(df.date) - pd.Timestamp(TEST_START)).dt.days.to_numpy()
    return 1.0 + df.geo_id.map(amp).to_numpy() * np.clip((k - SURGE_START) / SURGE_RAMP, 0.0, 1.0)


def perturb(df: pd.DataFrame, arm: str, seed: int) -> pd.DataFrame:
    if arm == "base":
        return df
    out = df.copy()
    if arm in ("surge", "decline"):
        f = surge_factor(df, seed)
        f = f if arm == "surge" else 1.0 / f
    else:       # steps
        rng = np.random.default_rng(9000 + seed)
        geos = np.sort(df.geo_id.unique())
        hit = rng.choice(geos, size=max(1, len(geos) // 10), replace=False)
        size = dict(zip(hit, np.exp(rng.normal(0.0, 0.2, len(hit)))))
        when = dict(zip(hit, rng.integers(0, PRE + TEST_DAYS + COOLDOWN, len(hit))))
        day = (pd.to_datetime(df.date) - pd.to_datetime(df.date).min()).dt.days.to_numpy()
        f = np.where(df.geo_id.isin(hit).to_numpy() & (day >= df.geo_id.map(when).fillna(10 ** 6).to_numpy()),
                     df.geo_id.map(size).fillna(1.0).to_numpy(), 1.0)
    # Whole orders, rounded at random so that every market keeps the full change on average. Rounding to the nearest whole
    # number took most of a 40% rise away from a market with one order a day (1.4 rounds to 1), and about a third of the
    # metro areas here sell under 3 a day: the change was then smaller in small markets than in large ones.
    x = out["orders"].to_numpy() * f
    whole = np.floor(x)
    out["orders"] = (whole + (np.random.default_rng(8000 + seed).random(len(x)) < x - whole)).astype(int)
    if "revenue" in out.columns:
        out["revenue"] = out["revenue"].to_numpy() * f
    return out


def plan(df: pd.DataFrame, seed: int, placebos: int, donor_scale: str | None = None) -> tuple[dict, float | None, str | None] | None:
    """Plan on the history only, as the app does. Returns the top design, its planned minimum detectable lift, and the
    twin the planner used (§4.6), which the plan locks."""
    api.load_history(df[df.date < TEST_START].to_csv(index=False), "cbsa")
    found = api.find_designs({"design": "geo_cells", "n_cells": 2, "pre_days": PRE, "durations": [TEST_DAYS], "seed": seed,
                              "budgets": [100000] * 2, "power_designs": 3, "placebos": placebos, "fit_period": "auto",
                              "donor_scale": donor_scale or api.DONOR_SCALE})
    if not found["designs"]:
        return None
    d = found["designs"][0]
    return d, d["power"]["cells"][0]["curves"][0]["mde"], found["donor_scale"]


def level_gap(panel, c: dict) -> float:
    """How far the twin's own level sits below the cell's, as a share of the cell's level, before the test.

    The estimator takes that gap out with a fixed effect (ascm._demean). A rise in every market's sales during the test
    scales the cell's sales but only the twin's weighted donors, so the gap is the part of the rise the twin misses."""
    d = c["dates"]
    pre = np.arange(panel.day(d["pre_start"]), panel.day(d["pre_end"]) + 1)
    post = np.arange(panel.day(d["test_start"]), panel.day(d["cooldown_end"]) + 1)
    s = cell_series(panel, "orders", sorted(c["cells"][0]["geo_ids"]), c["control"]["geo_ids"], pre, post, 0.5,
                    c["method"].get("donor_scale") == "cell_level")     # the series the read uses
    est = estimate(s, "abs_sum", (0.9,), True, kpi="orders")
    w = np.array([est.weights.get(g, 0.0) for g in s.donors])
    m1, m0 = float(s.y1[: s.n_pre].mean()), s.Y0[:, : s.n_pre].mean(axis=1)
    return float((m1 - w @ m0) / m1)


def grid_scan_row(panel, c: dict) -> dict:
    """§7.2 step 5: what the comparison said before its grid could grow, and what it says now, on a plan as the app locks
    one (90% decides and 95% is reported too, so the first grid spans the cell's 95% range plus a quarter)."""
    app = {**c, "method": {**c["method"], "report_levels": [0.9, 0.95]}}
    now = run_read(panel, app, None, "2027-01-01")["head_to_head"][0]
    rounds, touched = read_module.H2H_GROW_ROUNDS, read_module.conformal.edges_touched
    try:
        read_module.H2H_GROW_ROUNDS = 0                                     # the first grid only
        first = run_read(panel, app, None, "2027-01-01")["head_to_head"][0]
        read_module.conformal.edges_touched = lambda region: (False,) * 4   # and, as before the fix, read a cut-off region as closed
        before = run_read(panel, app, None, "2027-01-01")["head_to_head"][0]
    finally:
        read_module.H2H_GROW_ROUNDS, read_module.conformal.edges_touched = rounds, touched
    return {"edge_at_90": "0.9" in first["open_levels"], "edge_at_95": "0.95" in first["open_levels"],
            "apart_before": bool(before["metrics"]["delta_incremental"]["distinguishable"]),
            "apart_now": bool(now["metrics"]["delta_incremental"]["distinguishable"]), "grid_points": now["grid_points"]}


def one_seed(args) -> list[dict]:
    seed, arms, coverage, grid_scan, donor_scale = args
    t0 = time.time()
    placebos = 40 if coverage else 0
    base = panel_for("cbsa", seed)
    plans = {}
    shared = plan(base, seed, 40, donor_scale)   # the plan itself is always made as the app makes it, placebo cells included
    rows = []
    for arm in arms:
        data = perturb(base, arm, seed)
        if arm == "steps":                  # the history changed, so this arm gets its own plan
            plans[arm] = plan(data, seed, 40, donor_scale)
        else:
            plans[arm] = shared
        if plans[arm] is None:
            rows.append({"seed": seed, "arm": arm, "lift_name": "no design"})
            continue
        d, mde, scale = plans[arm]
        c = commitment_for(d, seed, placebos, mde, donor_scale=scale)      # mde is None for a plan that cannot be sized
        in_test = data.date.between(TEST_START, TEST_END)
        m0, m1 = data.geo_id.isin(d["cells"][0]) & in_test, data.geo_id.isin(d["cells"][1]) & in_test
        gap = None
        for name, lift in {**FIXED_LIFTS, **({"MDE": mde} if mde else {})}.items():
            full = data.copy()
            extra = np.random.default_rng(seed).poisson(lift * full.loc[m0, "orders"].to_numpy())
            full.loc[m0, "orders"] += extra
            panel, _ = load_kpi_history(full.to_csv(index=False))
            r = run_read(panel, c, None, "2027-01-01")
            cells = [cell["kpis"]["orders"] for cell in r["cells"]]
            lo, hi = cells[0]["intervals"]["0.9"]["incremental"]
            row = {"seed": seed, "arm": arm, "lift_name": name, "lift": lift, "mde": mde, "truth": int(extra.sum()),
                   "estimate": cells[0]["incremental"], "estimate_other": cells[1]["incremental"],
                   "sales": int(data.loc[m0, "orders"].sum()), "sales_other": int(data.loc[m1, "orders"].sum()),
                   "covered": bool(lo <= extra.sum() <= hi), "verdict": r["cells"][0]["verdict"],
                   "verdict_other": r["cells"][1]["verdict"]}
            if name == "none":
                gap = level_gap(panel, c) if gap is None else gap
                row["level_gap"] = gap
                row["surge_mean"] = float((surge_factor(base, seed)[m0.to_numpy()] - 1).mean())
            if grid_scan and name in ("none", "25%"):
                row.update(grid_scan_row(panel, c))
            rows.append(row)
    for row in rows:
        row["seconds"] = time.time() - t0
    return rows


def se(x: pd.Series) -> float:
    return float(x.std(ddof=1) / np.sqrt(len(x))) if len(x) > 1 else float("nan")


def summarise(r: pd.DataFrame, arms, coverage: bool) -> None:
    none = r[r.lift_name == "no design"]
    r = r[r.lift_name != "no design"].copy()
    null = r[r.lift_name == "none"]
    sized = null[null.arm == "base"].mde
    # A panel whose top design cannot see a lift under 50% has no planned MDE. It is counted, never replaced by a guess.
    print(f"  no design passed: {len(none)} arm-panels; the planner could not size the top design in {int(sized.isna().sum())} of "
          f"{len(sized)} panels; median planned MDE of the others {sized.median():.1%}")
    # with no effect, both cells are untreated: two observations of the error per panel
    err = pd.concat([null.assign(x=null.estimate / null.sales, unit=null.seed.astype(str) + "a"),
                     null.assign(x=null.estimate_other / null.sales_other, unit=null.seed.astype(str) + "b")])
    wide = err.pivot(index="unit", columns="arm", values="x")
    print("\n  No effect: the estimate as a share of the cell's sales in the test (mean ± SE)")
    for arm in arms:
        x = wide[arm].dropna()
        line = f"    {arm:8s} {x.mean():+.2%} ± {se(x):.2%}"
        if arm != "base":
            dlt = (wide[arm] - wide["base"]).dropna()
            line += f"    against base, same panel: {dlt.mean():+.2%} ± {se(dlt):.2%}"
        print(line)
    for name in [n for n in ("10%", "25%", "MDE") if n in set(r.lift_name)]:
        s = r[r.lift_name == name].assign(x=lambda q: (q.estimate - q.truth) / q.truth)
        wide = s.pivot(index="seed", columns="arm", values="x")
        print(f"\n  Lift {name}: relative error of the estimate, (estimate - truth) / truth (mean ± SE)")
        for arm in arms:
            x = wide[arm].dropna()
            line = f"    {arm:8s} {x.mean():+.1%} ± {se(x):.1%}"
            if arm != "base":
                dlt = (wide[arm] - wide["base"]).dropna()
                line += f"    against base, same panel: {dlt.mean():+.1%} ± {se(dlt):.1%}"
            if coverage:
                a = s[s.arm == arm]
                line += f"    range covers truth {a.covered.mean():.1%}, 'positive' {(a.verdict == 'positive').mean():.1%}"
            print(line)
    if coverage:
        print("\n  No effect, calibrated ranges: 'positive' (nominal 5%) and 'negative'")
        for arm in arms:
            a = null[null.arm == arm]
            v = pd.concat([a.verdict, a.verdict_other])
            print(f"    {arm:8s} positive {(v == 'positive').mean():.1%}, negative {(v == 'negative').mean():.1%}  ({len(v)} cells)")
    if "surge" in arms and "level_gap" in null:
        b, s = null[null.arm == "base"].set_index("seed"), null[null.arm == "surge"].set_index("seed")
        both = b.merge(s[["estimate", "sales"]], left_index=True, right_index=True, suffixes=("", "_surge")).dropna(subset=["level_gap"])
        moved = both.estimate_surge / both.sales_surge - both.estimate / both.sales
        missed = both.level_gap * both.surge_mean
        if len(both) > 2 and both.level_gap.abs().max() < 1e-9:
            print("\n  Why: with donors at the cell's level the twin's level equals the cell's, so no share of a rise is missed.")
        elif len(both) > 2:
            print(f"\n  Why: the twin's level sits {both.level_gap.mean():+.1%} from the cell's on average (the fixed effect's share).")
            print(f"    correlation of (gap x surge) with the surge's error, across panels: {np.corrcoef(missed, moved)[0, 1]:+.2f}")
    if "edge_at_90" in r:
        print("\n  Comparison of the two cells (§7.2 step 5), plans as the app locks them, base arm:")
        for name, what in (("none", "no effect in either cell"), ("25%", "a 25% lift in cell 1 only")):
            e = r[(r.arm == "base") & (r.lift_name == name)].dropna(subset=["edge_at_90"])
            if len(e):
                print(f"    {what}: the region reached the first grid's edge at 90% in {int(e.edge_at_90.sum())} of {len(e)} panels "
                      f"(at 95% in {int(e.edge_at_95.sum())}); 'can tell them apart' before the fix {e.apart_before.mean():.1%}, "
                      f"now {e.apart_now.mean():.1%}; the call changed in {int((e.apart_before != e.apart_now).sum())} panels")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--scenario", choices=["all", *ARMS[1:]], default="all", help="which arm to compare with base")
    p.add_argument("--seeds", type=int, default=200)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--coverage", action="store_true", help="calibrate the ranges with 40 placebo cells; adds coverage and verdict rates")
    p.add_argument("--grid-scan", action="store_true", help="also count comparisons whose 90%% region reached the first grid's edge")
    p.add_argument("--out", help="write one row per panel, arm and lift to this CSV file")
    p.add_argument("--donor-scale", choices=["cell_level", "none"],
                   help="geo cells: the twin to plan and read with (§4.6). Default: the planner's own, as the app locks it "
                   "(cell_level: each donor at the cell's level). none: raw donors, as FOSIT did before")
    a = p.parse_args()
    arms = ARMS if a.scenario == "all" else ("base", a.scenario)
    t0 = time.time()
    with ProcessPoolExecutor(a.workers) as pool:
        rows = [r for rs in pool.map(one_seed, [(s, arms, a.coverage, a.grid_scan, a.donor_scale) for s in range(a.seeds)]) for r in rs]
    r = pd.DataFrame(rows)
    print(f"stress study: 250 metro areas, two cells, {a.seeds} panels, arms {', '.join(arms)}; "
          f"{'calibrated ranges (40 placebo cells)' if a.coverage else 'point estimates (no placebo cells at the read)'}"
          f"{'; raw donors (the twin before §4.6)' if a.donor_scale == 'none' else '; donors at the cell level (§4.6)'}")
    summarise(r, arms, a.coverage)
    print(f"\n  python {sys.version.split()[0]}, numpy {np.__version__}, pandas {pd.__version__}; "
          f"{time.time() - t0:.0f} s in all, {r.groupby('seed').seconds.max().median():.1f} s per panel")
    if a.out:
        r.to_csv(a.out, index=False, lineterminator="\n")
        print(f"  rows written to {a.out}")


if __name__ == "__main__":
    main()
