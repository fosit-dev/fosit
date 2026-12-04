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


class OnForNewGeoCellsPlans(unittest.TestCase):
    """§4.6: a new geo-cells plan is searched, sized, locked and read with one twin, and the planner says which."""

    @classmethod
    def setUpClass(cls):
        import os
        import sys
        from fosit import api
        from fosit.panel import load_kpi_history
        cls.root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sys.path.insert(0, os.path.join(cls.root, "validation"))
        import calibration_study as study
        cls.study, cls.api = study, api
        cls.df = study.panel_for("state", 3)
        cls.panel, _ = load_kpi_history(cls.df.to_csv(index=False))
        cls.base = {"design": "geo_cells", "n_cells": 2, "pre_days": study.PRE, "durations": [28], "seed": 3,
                    "budgets": [1e5, 1e5], "power_designs": 1, "placebos": 0, "n_candidates": 300, "fit_period": "day"}

    def text(self, rel: str) -> str:
        import os
        with open(os.path.join(self.root, rel), encoding="utf-8") as f:
            return f.read()

    def find(self, **more):
        self.api.load_history(self.df[self.df.date < self.study.TEST_START].to_csv(index=False), "state")
        return self.api.find_designs({**self.base, **more})

    def test_the_planner_says_which_twin_it_used(self):
        self.assertEqual(self.api.DONOR_SCALE, "cell_level")                 # what a new plan asks for
        on, off = self.find(donor_scale=self.api.DONOR_SCALE), self.find(donor_scale="none")
        self.assertEqual(on["donor_scale"], "cell_level")
        self.assertTrue(on["settings"]["selection"]["scale_donors"] and on["settings"]["power"]["scale_donors"])
        self.assertIsNone(off["donor_scale"])
        self.assertFalse(off["settings"]["selection"]["scale_donors"] or off["settings"]["power"]["scale_donors"])
        # A caller that does not ask is a client from before §4.6: it cannot lock the field, so it gets the old twin.
        plain = self.find()
        self.assertIsNone(plain["donor_scale"])
        self.assertEqual(plain["designs"], off["designs"])
        self.assertNotEqual(plain["designs"], on["designs"])
        # a holdout indexes its series (§13.3), whatever is asked
        holdout = self.find(design="national_holdout", n_cells=1, budgets=[1e5], donor_scale="cell_level")
        self.assertIsNone(holdout["donor_scale"])
        self.assertFalse(holdout["settings"]["selection"]["scale_donors"] or holdout["settings"]["power"]["scale_donors"])
        with self.assertRaises(ValueError):
            self.find(donor_scale="per_capita")

    def test_the_search_scores_the_twin_that_the_read_builds(self):
        """The fit the search gates on, and the plan's fit limit comes from, is the fit of the twin in the read: the
        same number when the plan locks what the planner used, another number when it does not."""
        from fosit.read import run_read
        for asked in ("cell_level", "none"):
            found = self.find(donor_scale=asked)
            d = found["designs"][0]
            read = lambda scale: [c["kpis"]["orders"]["pre_fit_nrmse"] for c in run_read(
                self.panel, self.study.commitment_for(d, 3, 0, None, donor_scale=scale), None, "2027-01-01")["cells"]]
            np.testing.assert_allclose(read(found["donor_scale"]), d["pre_fit"], rtol=1e-9)
            other = "cell_level" if found["donor_scale"] is None else None
            self.assertFalse(np.allclose(read(other), d["pre_fit"], rtol=1e-6))

    def test_the_planner_s_chart_draws_the_twin_that_was_scored(self):
        from fosit.estimate import fit_error
        found = self.find(donor_scale="cell_level")
        d = found["designs"][0]
        def errors(scale):
            chart = self.api.design_chart(d["cells"], d["control"], "orders", self.study.PRE, 28, "geo_cells", scale)
            n = chart["fit_end"]
            return [fit_error((np.array(c["observed"]) - np.array(c["twin"]))[n:], float(np.mean(c["observed"][:n])))
                    for c in chart["cells"]]
        np.testing.assert_allclose(errors(found["donor_scale"]), d["fit"], rtol=1e-3)
        self.assertFalse(np.allclose(errors(None), d["fit"], rtol=1e-3))
        self.assertIn("donor_scale: s.result?.donor_scale ?? null", self.text("web/src/plan/StepFind.tsx"))

    def test_the_app_the_skill_and_the_studies_ask_for_the_twin(self):
        """The caller asks and the planner answers, so a client that cannot lock the field never gets a scaled search."""
        text = self.text
        wizard = text("web/src/plan/PlanWizard.tsx")
        self.assertIn('...(isHoldout(s) ? {} : { donor_scale: "cell_level" })', wizard)
        self.assertIn('if (!isCrossover(s) && !isHoldout(s) && result.donor_scale !== "cell_level")', wizard)    # an older engine
        self.assertIn('if call.get("design") == "geo_cells" and getattr(api, "DONOR_SCALE", None):', text("skill/fosit/scripts/fosit_cli.py"))
        for study in ("calibration_study", "stress_study", "selection_study", "sizing_study"):
            self.assertIn('"donor_scale": donor_scale or api.DONOR_SCALE', text(f"validation/{study}.py"), study)

    def test_a_search_result_is_not_locked_after_the_settings_changed(self):
        lock = self.text("web/src/plan/StepLock.tsx")
        self.assertIn("const stale = !!s.result && s.resultKey !== searchKey(s) && !s.locked;", lock)
        self.assertIn("const d = !stale && s.result && s.chosen != null ? s.result.designs[s.chosen] : null;", lock)

    def test_the_lock_copies_the_planner_s_twin_in_the_app_and_the_skill(self):
        """One rule in three places: the plan gets method.donor_scale from the planner's result, for geo cells only."""
        import json
        text = self.text
        self.assertIn("donorScale: s.result!.donor_scale", text("web/src/plan/StepLock.tsx"))
        self.assertIn('p.donorScale === "cell_level" && (p.designType?.type ?? "geo_cells") === "geo_cells" ? { donor_scale: "cell_level" as const }',
                      text("web/src/lib/plan.ts"))
        self.assertIn('**({"donor_scale": "cell_level"} if work["result"].get("donor_scale") == "cell_level" and not holdout else {})',
                      text("skill/fosit/scripts/fosit_cli.py"))
        schema = json.loads(text("schema/locked_plan.schema.json"))
        method = schema["properties"]["commitment"]["properties"]["method"]
        self.assertEqual(method["properties"]["donor_scale"]["enum"], ["cell_level"])
        self.assertNotIn("donor_scale", method["required"])                        # plans locked before stay valid
        self.assertFalse(method["additionalProperties"])
        design = self.find(donor_scale="cell_level")["designs"][0]
        plan = self.study.commitment_for(design, 3, 40, None, donor_scale="cell_level")
        self.assertEqual(plan["method"]["donor_scale"], "cell_level")
        self.assertNotIn("donor_scale", self.study.commitment_for(design, 3, 40, None, True, "cell_level")["method"])

    def test_the_shipped_examples_stay_as_they_were_locked(self):
        import json
        for name in ("two_vendor", "null_effect"):
            plan = json.loads(self.text(f"examples/{name}/plan.fosit-plan.json"))
            self.assertNotIn("donor_scale", plan["commitment"]["method"], name)
        self.assertIn('"donor_scale": "none"', self.text("examples/generate_examples.py"))


if __name__ == "__main__":
    unittest.main()
