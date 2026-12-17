"""Evidence-grade study: how often does "a direction" mislead, and what does it add? (METHODOLOGY.md §19.2, §20.2)

FOSIT grades a result "firm" on the plan's 90% range and "a direction" when only the 80% range is on one side of zero.
This study counts, on synthetic data with a known truth:

- with no effect: how often a test points up, and how often it points down (the price of the directional grade);
- with a real effect: how often the test is firm, and how often it is firm or a direction (what the grade adds);
- the coverage of the 80% and 90% ranges.

Two estimators: the geo-cells twin (§4, §5; one cell of 10 markets in 100, 4 weeks, as tests/test_recovery.py), and the
two-group comparison of a household test (§20.2; Newcombe's range for a difference of two rates).

    python validation/evidence_study.py --geo 2000 --households 20000
"""
import argparse
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "core"))
sys.path.insert(0, ROOT)

from fosit import audience, conformal, estimate, evidence  # noqa: E402

LEAN = evidence.DIRECTIONAL_LEVEL


def geo(n: int, lift: float = 0.10) -> dict:
    """Half the panels have no effect, half have `lift`. Raw conformal ranges, with no placebo widening (§5.6 only widens)."""
    from tests.test_recovery import one_cell
    c = dict(n=n, cover_lean=0, cover_90=0, nulls=0, up=0, down=0, false_firm=0, lifts=0, firm=0, firm_or_lean=0)
    for k in range(n):
        true_lift = lift if k % 2 else 0.0
        series, truth = one_cell(seed=1000 + k, lift=true_lift)
        est = estimate.estimate(series, kpi="orders", perms=conformal.Permutations("moving_block"), levels=(LEAN, 0.90))
        lo8, hi8 = est.incremental_interval(LEAN)
        lo9, hi9 = est.incremental_interval(0.90)
        c["cover_lean"] += lo8 <= truth <= hi8
        c["cover_90"] += lo9 <= truth <= hi9
        if true_lift == 0:
            c["nulls"] += 1
            c["up"] += lo8 > 0
            c["down"] += hi8 < 0
            c["false_firm"] += lo9 > 0 or hi9 < 0
        else:
            c["lifts"] += 1
            c["firm"] += lo9 > 0
            c["firm_or_lean"] += lo8 > 0
    return c


def households(n: int, n_test: int, n_control: int, rate: float, lift: float, seed: int = 7) -> dict:
    rng = np.random.default_rng(seed)
    c = dict(n=n, cover_lean=0, cover_90=0, nulls=0, up=0, down=0, false_firm=0, lifts=0, firm=0, firm_or_lean=0)
    for k in range(n):
        true_lift = lift if k % 2 else 0.0
        xt = rng.binomial(n_test, rate * (1 + true_lift))
        xc = rng.binomial(n_control, rate)
        truth = rate * true_lift            # the difference of the two rates
        lo8, hi8 = audience.diff_interval(xt, n_test, xc, n_control, LEAN)
        lo9, hi9 = audience.diff_interval(xt, n_test, xc, n_control, 0.90)
        c["cover_lean"] += lo8 <= truth <= hi8
        c["cover_90"] += lo9 <= truth <= hi9
        if true_lift == 0:
            c["nulls"] += 1
            c["up"] += lo8 > 0
            c["down"] += hi8 < 0
            c["false_firm"] += lo9 > 0 or hi9 < 0
        else:
            c["lifts"] += 1
            c["firm"] += lo9 > 0
            c["firm_or_lean"] += lo8 > 0
    return c


def row(name: str, c: dict) -> str:
    f = lambda x, d: f"{x / d:.1%}"
    return (f"| {name} | {c['n']:,} | {f(c['cover_lean'], c['n'])} | {f(c['cover_90'], c['n'])} | {f(c['up'], c['nulls'])} | "
            f"{f(c['down'], c['nulls'])} | {f(c['false_firm'], c['nulls'])} | {f(c['firm'], c['lifts'])} | {f(c['firm_or_lean'], c['lifts'])} |")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--geo", type=int, default=400, help="simulated panels for the geo-cells twin (0 to skip)")
    p.add_argument("--households", type=int, default=20000, help="simulated household tests for each case (0 to skip)")
    a = p.parse_args()
    print(f"| Case | Tests | Coverage of the {LEAN:.0%} range | Coverage of the 90% range | No effect: points up | No effect: points down | "
          "No effect: firm (either side) | Real effect: firm | Real effect: firm or a direction |")
    print("|---|---|---|---|---|---|---|---|---|")
    if a.geo:
        print(row("Geo cells, lift 10%", geo(a.geo)), flush=True)
    if a.households:
        for name, nt, nc, rate, lift in (("Households 80,000 / 20,000, rate 2%, lift 10%", 80_000, 20_000, 0.02, 0.10),
                                         ("Households 8,000 / 2,000, rate 4%, lift 25%", 8_000, 2_000, 0.04, 0.25),
                                         ("Households 4,000 / 1,000, rate 1%, lift 50%", 4_000, 1_000, 0.01, 0.50),
                                         ("Households 2,000 / 2,000, rate 0.5%, lift 100%", 2_000, 2_000, 0.005, 1.0)):
            print(row(name, households(a.households, nt, nc, rate, lift)), flush=True)


if __name__ == "__main__":
    main()
