"""Early-read study: what happens when a test is read before its planned end?

A locked plan has one read, at the end of the cooldown. People look earlier. This study plans a test as the app does,
then reads the same panel at several days of the test and at the planned end, with no effect and with a lift equal to
the planned minimum detectable lift in cell 1. It reports how often a look says "positive" when nothing happened (at
each look, and at any look), and how often an early look says "no detectable lift" for a real effect that the final
read finds (METHODOLOGY.md §8, §11.1). It answers issue 6 of the first outside review.

The verdict counted here is the statistical one for the days in the data. A read that FOSIT labels as early keeps it as
`provisional_verdict`; the verdict it shows is "inconclusive".

    python validation/early_read_study.py --seeds 200 --workers 6 --out early_rows.csv
"""
import argparse
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from calibration_study import COOLDOWN, TEST_DAYS, TEST_END, TEST_START, commitment_for, panel_for  # noqa: E402
from stress_study import plan, se  # noqa: E402
from fosit.panel import load_kpi_history  # noqa: E402
from fosit.read import run_read  # noqa: E402

LOOKS = (10, 14, 18, 21, 28, TEST_DAYS + COOLDOWN)      # days of data from the test's start; the last one is the planned read
FINAL = LOOKS[-1]


def one_seed(args) -> list[dict]:
    seed, placebos, donor_scale = args
    t0 = time.time()
    base = panel_for("cbsa", seed)
    planned = plan(base, seed, 40, donor_scale)
    if planned is None or not planned[1]:
        return [{"seed": seed, "lift_name": "no design" if planned is None else "not sized"}]
    d, mde, scale = planned
    c = commitment_for(d, seed, placebos, mde, donor_scale=scale)     # the twin the planner used (§4.6)
    in_test = base.date.between(TEST_START, TEST_END)
    m0 = base.geo_id.isin(d["cells"][0]) & in_test
    rows = []
    for name, lift in (("none", 0.0), ("MDE", mde)):
        full = base.copy()
        full.loc[m0, "orders"] += np.random.default_rng(seed).poisson(lift * full.loc[m0, "orders"].to_numpy())
        for look in LOOKS:
            last = (pd.Timestamp(TEST_START) + pd.Timedelta(days=look - 1)).strftime("%Y-%m-%d")
            panel, _ = load_kpi_history(full[full.date <= last].to_csv(index=False))
            r = run_read(panel, c, None, "2027-01-01")
            for i, cell in enumerate(r["cells"]):
                lo, hi = cell["kpis"]["orders"]["intervals"]["0.9"]["incremental"]
                rows.append({"seed": seed, "lift_name": name, "mde": mde, "look": look, "cell": i, "treated": bool(lift) and i == 0,
                             "early": bool(r["interim"]), "shown": cell["verdict"],
                             "verdict": cell.get("provisional_verdict") or cell["verdict"],
                             "estimate": cell["kpis"]["orders"]["incremental"], "lo": lo, "hi": hi})
    for row in rows:
        row["seconds"] = time.time() - t0
    return rows


def pct(x) -> str:
    return f"{float(x):6.1%}"


def summarise(r: pd.DataFrame) -> None:
    skipped = r[r.lift_name.isin(["no design", "not sized"])]
    r = r[~r.lift_name.isin(["no design", "not sized"])].copy()
    r["unit"] = r.seed.astype(str) + "/" + r.cell.astype(str)
    print(f"  panels planned and sized: {r.seed.nunique()}; not sized or no design: {len(skipped)}; "
          f"median planned MDE {r.groupby('seed').mde.first().median():.1%}")
    early = [k for k in LOOKS if k != FINAL]

    null = r[~r.treated & (r.lift_name == "none")]
    wide = null.pivot(index="unit", columns="look", values="verdict")
    print(f"\n  No effect ({len(wide)} cells, two per panel). Share of cells that a look calls 'positive' (nominal 5%):")
    for k in LOOKS:
        p = (wide[k] == "positive").mean()
        print(f"    day {k:2d}{' (planned read)' if k == FINAL else '':15s} {pct(p)} ± {np.sqrt(p * (1 - p) / len(wide)):.1%}")
    any_early = (wide[early] == "positive").any(axis=1)
    any_look = (wide == "positive").any(axis=1)
    print(f"    at any of the {len(early)} early looks {pct(any_early.mean())};  at any look, the planned read included {pct(any_look.mean())}")
    print(f"    'positive' at an early look, and not 'positive' at the planned read: {pct((any_early & (wide[FINAL] != 'positive')).mean())}")
    weekly = [k for k in early if k % 7 == 0]
    print(f"    at any weekly look (days {', '.join(map(str, weekly))}) or the planned read: "
          f"{pct(((wide[weekly] == 'positive').any(axis=1) | (wide[FINAL] == 'positive')).mean())}")

    hit = r[r.treated]
    wide = hit.pivot(index="unit", columns="look", values="verdict")
    print(f"\n  Cell 1 has a lift equal to its planned minimum detectable lift ({len(wide)} cells; the plan targets 80% 'positive').")
    print("    look              positive   no detectable lift   inconclusive")
    for k in LOOKS:
        v = wide[k]
        print(f"    day {k:2d}{' (planned)' if k == FINAL else '':10s}   {pct((v == 'positive').mean())}        {pct((v == 'no_detectable_lift').mean())}"
              f"            {pct((v == 'inconclusive').mean())}")
    no_early = (wide[early] == "no_detectable_lift").any(axis=1)
    print(f"    'no detectable lift' at an early look: {pct(no_early.mean())} of cells; and then 'positive' at the planned read: "
          f"{pct((no_early & (wide[FINAL] == 'positive')).mean())}")
    shown = r[r.early]
    if len(shown):
        print(f"\n  What FOSIT shows on a read it labels as early ({len(shown)} cell-reads): "
              + ", ".join(f"{k} {pct(v).strip()}" for k, v in shown.shown.value_counts(normalize=True).items()))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--seeds", type=int, default=200)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--placebos", type=int, default=40, help="placebo cells that calibrate each read's ranges, as a locked plan has")
    p.add_argument("--donor-scale", choices=["cell_level", "none"],
                   help="the twin to plan and read with (§4.6). Default: the planner's own, as the app locks it "
                        "(cell_level: each donor at the cell's level). none: raw donors, as FOSIT did before")
    p.add_argument("--out", help="write one row per panel, lift, look and cell to this CSV file")
    a = p.parse_args()
    t0 = time.time()
    with ProcessPoolExecutor(a.workers) as pool:
        rows = [r for rs in pool.map(one_seed, [(s, a.placebos, a.donor_scale) for s in range(a.seeds)]) for r in rs]
    r = pd.DataFrame(rows)
    print(f"early-read study: 250 metro areas, two cells, {a.seeds} panels, a {TEST_DAYS}-day test with a {COOLDOWN}-day cooldown; "
          f"looks at days {', '.join(map(str, LOOKS))}")
    summarise(r)
    print(f"\n  python {sys.version.split()[0]}, numpy {np.__version__}, pandas {pd.__version__}; {time.time() - t0:.0f} s in all")
    if a.out:
        r.to_csv(a.out, index=False, lineterminator="\n")
        print(f"  rows written to {a.out}")


if __name__ == "__main__":
    main()
