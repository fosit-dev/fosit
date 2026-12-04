"""Donors at the cell's level (METHODOLOGY.md §4.6): an option for geo cells, off unless the plan locks it."""
import unittest

import numpy as np
import pandas as pd

from tests import _util  # noqa: F401
from fosit import synthetic
from fosit.estimate import cell_series, estimate
from fosit.panel import Panel, load_kpi_history
from fosit.placebo import placebo_errors

N_PRE, N_POST = 84, 28


def seasonal_panel(rise: float) -> tuple[Panel, list[str], list[str]]:
    """Three large markets (the cell) and twenty small ones, each steady around its own level with 5% noise a day. In
    the last 28 days every market's sales are `rise` higher, and no market gets ads."""
    rng = np.random.default_rng(5)
    n = N_PRE + N_POST
    level = np.r_[np.full(3, 400.0), rng.uniform(20, 60, 20)]
    sales = level[:, None] * (1 + rng.normal(0, 0.05, (23, n)))
    sales[:, N_PRE:] *= 1 + rise
    geos = [f"G{i:02d}" for i in range(23)]
    return Panel(pd.date_range("2026-01-05", periods=n), geos, {"orders": sales}), geos[:3], geos[3:]


class DonorScale(unittest.TestCase):
    pre, post = np.arange(N_PRE), np.arange(N_PRE, N_PRE + N_POST)

    def test_each_donor_sits_at_the_cells_level_before_the_test(self):
        panel, cell, donors = seasonal_panel(0.0)
        plain = cell_series(panel, "orders", cell, donors, self.pre, self.post)
        scaled = cell_series(panel, "orders", cell, donors, self.pre, self.post, scale_donors=True)
        np.testing.assert_array_equal(plain.y1, scaled.y1)                          # the cell itself is not touched
        self.assertEqual(plain.donors, scaled.donors)
        np.testing.assert_allclose(scaled.Y0[:, :N_PRE].mean(axis=1), plain.y1[:N_PRE].mean())
        ratio = scaled.Y0 / plain.Y0                                                # one constant per donor, every day
        np.testing.assert_allclose(ratio, ratio[:, :1] * np.ones_like(ratio))
        self.assertGreater(ratio.min(), 5)                                          # the donors here are far smaller

    def test_a_rise_in_every_market_is_not_read_as_an_effect(self):
        """§5.7: with the level gap taken out as a constant, the twin misses the rise on that gap. Here the donors sell
        about a tenth of the cell's sales and the history has no shared movement to show it, so the plain read takes most
        of a 30% rise for an effect of ads that never ran."""
        panel, cell, donors = seasonal_panel(0.30)
        daily = panel.kpis["orders"][:3, :N_PRE].mean()                             # the average cell market, before
        plain = estimate(cell_series(panel, "orders", cell, donors, self.pre, self.post), kpi="orders")
        scaled = estimate(cell_series(panel, "orders", cell, donors, self.pre, self.post, scale_donors=True), kpi="orders")
        self.assertGreater(plain.att / daily, 0.20)
        self.assertLess(abs(scaled.att) / daily, 0.02)

    def test_off_by_default_and_the_placebo_cells_follow_the_plan(self):
        df, _ = synthetic.make_panel(n_geos=60, n_days=140, seed=8)
        panel, _ = load_kpi_history(df.to_csv(index=False))
        geos = sorted(panel.geos)
        pre, post = np.arange(112), np.arange(112, 140)
        default = placebo_errors(panel, "orders", 8, geos[8:], pre, post, n=12, seed=[3, 0, 0])
        off = placebo_errors(panel, "orders", 8, geos[8:], pre, post, n=12, seed=[3, 0, 0], scale_donors=False)
        on = placebo_errors(panel, "orders", 8, geos[8:], pre, post, n=12, seed=[3, 0, 0], scale_donors=True)
        np.testing.assert_array_equal(default, off)
        self.assertEqual(len(on), len(off))
        self.assertFalse(np.allclose(on, off))                                      # the same cells, another twin

    def test_a_read_uses_it_only_when_the_plan_locks_it(self):
        """A plan without method.donor_scale reads as before; with "cell_level" the read still works and moves a little."""
        import copy
        import json
        import os
        from fosit import api
        folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples", "two_vendor")
        plan = json.load(open(os.path.join(folder, "plan.fosit-plan.json")))
        self.assertNotIn("donor_scale", plan["commitment"]["method"])
        self.assertTrue(api.load_history(open(os.path.join(folder, "kpi_history.csv")).read(), "cbsa")["ok"])
        api.load_spend(open(os.path.join(folder, "spend_delivery.csv")).read(), plan["commitment"])
        locked = api.run_read(plan["commitment"], plan["hash"]["value"], "2026-11-02")
        scaled_plan = copy.deepcopy(plan["commitment"])
        scaled_plan["method"]["donor_scale"] = "cell_level"
        scaled = api.run_read(scaled_plan, plan["hash"]["value"], "2026-11-02")
        self.assertTrue(locked["ok"] and scaled["ok"])
        truth = json.load(open(os.path.join(folder, "truth.json")))["cells"]
        for a, b in zip(locked["cells"], scaled["cells"]):
            x, y = a["kpis"]["orders"], b["kpis"]["orders"]
            self.assertNotEqual(x["incremental"], y["incremental"])
            self.assertEqual(a["verdict"], b["verdict"])
            lo, hi = y["intervals"]["0.9"]["incremental"]
            self.assertTrue(lo <= truth[a["id"]]["true_incremental_orders"] <= hi)


if __name__ == "__main__":
    unittest.main()
