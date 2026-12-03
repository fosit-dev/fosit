"""The vendor comparison's ranges come from a joint region that closes inside its grid (METHODOLOGY.md §7.2 step 5).

From the independent review of 2026-12: the grid was each cell's 95% range plus a quarter, the joint region is wider
than that, and a region cut off at the grid's edge printed as a range. On `examples/vendor_split` the 95% range of the
difference in orders per 1,000 spent read 3.6 to 110.1 when it is -10.0 to 110.1.
"""
import copy
import json
import os
import unittest

from tests import _util  # noqa: F401
from fosit import api, conformal, read

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples")


def run(name, **method):
    folder = os.path.join(ROOT, name)
    with open(os.path.join(folder, "plan.fosit-plan.json"), encoding="utf-8") as f:
        plan = json.load(f)
    c = copy.deepcopy(plan["commitment"])
    c["method"].update(method)
    with open(os.path.join(folder, "kpi_history.csv"), encoding="utf-8") as f:
        assert api.load_history(f.read(), c["geo"]["unit"])["ok"]
    with open(os.path.join(folder, "spend_delivery.csv"), encoding="utf-8") as f:
        assert api.load_spend(f.read(), c)["ok"]
    return api.run_read(c, plan["hash"]["value"], "2027-01-01", plan.get("appendix"))


def orders(r, metric="delta_incremental_per_1000"):
    return next(h for h in r["head_to_head"] if h["kpi"] == "orders")["metrics"][metric]


class ComparisonRanges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.split = run("vendor_split")

    def test_the_range_does_not_stop_at_the_grid_edge(self):
        m = orders(self.split)
        lo, hi = m["intervals"]["0.95"]
        self.assertAlmostEqual(lo, -10.01, delta=0.05)       # was 3.62: the edge of the old grid
        self.assertAlmostEqual(hi, 110.09, delta=0.05)
        self.assertEqual(next(h for h in self.split["head_to_head"] if h["kpi"] == "orders")["open_levels"], [])

    def test_the_default_decision_did_not_change(self):
        m = orders(self.split)
        self.assertAlmostEqual(m["intervals"]["0.9"][0], 26.83, delta=0.05)
        self.assertTrue(m["distinguishable"])
        self.assertEqual(self.split["summary"]["head_to_head"]["winner"], "Vendor A")

    def test_a_stricter_plan_does_not_name_a_false_winner(self):
        """At a 5% level the decision reads the widest region. Cut off, it said that Vendor A did better."""
        r = run("vendor_split", alpha=0.05)
        self.assertEqual(r["decision_level"], 0.95)
        self.assertFalse(orders(r)["distinguishable"])
        self.assertIsNone(r["summary"]["head_to_head"]["winner"])

    def test_the_same_ranges_on_a_grid_that_starts_wide(self):
        """The answer does not depend on how the grid got there: grown when needed, or wide from the start."""
        first = read._grid_for

        def wide(series, est, perms, fixed_effects):
            grid, open_ends = first(series, est, perms, fixed_effects)
            more = 3 * (read.H2H_GRID - 1)
            return conformal.extend_grid(grid, series.y1, series.Y0, series.n_post, est.lam, more, more,
                                         fixed_effects=fixed_effects, perms=perms), open_ends

        read._grid_for = wide
        try:
            oracle = run("vendor_split")
        finally:
            read._grid_for = first
        for h, g in zip(self.split["head_to_head"], oracle["head_to_head"]):
            for name, m in h["metrics"].items():
                for level, iv in m["intervals"].items():
                    other = g["metrics"][name]["intervals"][level]
                    self.assertEqual(iv is None, other is None, (name, level))
                    if iv:
                        for x, y in zip(iv, other):
                            self.assertAlmostEqual(x, y, delta=1e-6 * max(1.0, abs(y)), msg=(name, level))
                self.assertEqual(m["distinguishable"], g["metrics"][name]["distinguishable"], name)

    def test_a_region_that_never_closes_gets_no_number(self):
        rounds = read.H2H_GROW_ROUNDS
        read.H2H_GROW_ROUNDS = 0          # as if the region still reached the edge after the last round
        try:
            r = run("vendor_split", alpha=0.05)
        finally:
            read.H2H_GROW_ROUNDS = rounds
        h = next(h for h in r["head_to_head"] if h["kpi"] == "orders")
        self.assertIn("0.95", h["open_levels"])
        m = h["metrics"]["delta_incremental_per_1000"]
        self.assertIsNone(m["intervals"]["0.95"])
        self.assertIsNotNone(m["intervals"]["0.9"])           # the narrower region closed inside the first grid
        self.assertIsNone(m["distinguishable"])
        self.assertIn("no end", m["note"])
        self.assertIsNone(r["summary"]["head_to_head"]["winner"])
        self.assertIn("cannot tell", r["summary"]["head_to_head"]["headline"])


if __name__ == "__main__":
    unittest.main()
