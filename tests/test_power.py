"""Power simulation (METHODOLOGY.md §10)."""
import unittest

from tests import _util  # noqa: F401
from fosit import power as W
from fosit import synthetic
from fosit.panel import load_kpi_history


class Power(unittest.TestCase):
    def test_placebo_starts(self):
        self.assertEqual(W.placebo_starts(200, 84, 35, 10, 7), [165, 158, 151, 144, 137, 130, 123, 116, 109, 102])
        self.assertEqual(W.placebo_starts(120, 84, 35, 10, 7), [85])
        self.assertEqual(W.placebo_starts(100, 84, 35, 10, 7), [])

    def test_curve_shape_and_money(self):
        df, _ = synthetic.make_panel(n_geos=80, n_days=168, seed=9)
        panel, _ = load_kpi_history(df.to_csv(index=False))
        cell = [f"G{i:04d}" for i in range(0, 40, 4)]
        control = [g for g in panel.geos if g not in cell]
        sim = W.PowerSimulator(panel, [cell], control, W.PowerConfig(durations=(28,), n_windows=6))
        curve = sim.run()[0]["curves"][0]
        self.assertEqual(curve["windows"], 6)
        pts = {p["effect"]: p["power"] for p in curve["points"]}
        self.assertLessEqual(pts[0.0], 0.5)
        if curve["mde"] is not None:
            self.assertGreaterEqual(pts[curve["mde"]], 0.8)
            m = W.money(curve, 10000.0)
            self.assertAlmostEqual(m["detectable_icpa"], 10000.0 / (curve["mde"] * curve["baseline_test_total"]))
            self.assertGreaterEqual(W.power_at_budget(curve, 10000.0, m["detectable_icpa"] / 2), 0.8 - 1e-9)

            lo, hi = curve["mde_range"]                 # §10.1 step 6: the range holds the MDE
            self.assertLessEqual(lo, curve["mde"])
            self.assertTrue(hi is None or hi >= curve["mde"])

    def test_money_without_mde(self):
        self.assertIsNone(W.money({"mde": None}, 1000)["detectable_icpa"])

    def test_a_file_too_short_for_a_test_length_does_not_stop_the_search(self):
        """A 14-week file has no past window for an 8-week test. That curve must carry every field a sized curve has:
        the planner's ranking read `calibration_flag` and stopped with an error for every file under 17 weeks."""
        from fosit import api
        df, _ = synthetic.make_panel(n_geos=60, n_days=98, seed=4)
        self.assertTrue(api.load_history(df.to_csv(index=False))["ok"])
        out = api.find_designs({"durations": [21, 28, 42, 56], "n_candidates": 200, "power_designs": 1, "placebos": 0,
                                "budgets": [25000, 25000], "seed": 3, "population": synthetic.population_for(df)})
        self.assertTrue(out["designs"])
        curves = {c["test_days"]: c for c in out["designs"][0]["power"]["cells"][0]["curves"]}
        self.assertEqual(curves[56]["windows"], 0)
        self.assertIsNone(curves[56]["mde"])
        self.assertTrue(curves[56]["history_short"])
        self.assertFalse(curves[56]["calibration_flag"])
        self.assertEqual(set(curves[21]) - {"money", "baseline_daily", "baseline_test_total"}, set(curves[56]) - {"money"})

    def test_a_season_index_needs_sales_in_both_stretches(self):
        """§10.2: with no sales in last year's test weeks the index would be 0, and the note divided by it."""
        from fosit import explain
        self.assertIsNone(explain.season_note({"index": 0.0, "notable": True, "holiday": False}, "orders"))
        self.assertIn("year-end holidays", explain.season_note({"index": 0.0, "notable": True, "holiday": True}, "orders"))

    def test_an_unsized_design_on_a_short_file_says_so(self):
        """§10.1: with less history before each past window than the plan uses, "no tested lift reaches the target" is
        often a limit of the simulation, not of the test. The curve and its note must say which case it is."""
        self.assertIn("Not sized", W.unsized_note(56, 126))
        self.assertIn("8 weeks", W.unsized_note(56, 126))
        self.assertIn("18", W.unsized_note(56, 126))
        self.assertTrue(W.unsized_note(126, 126).startswith("Above 50%"))
        df, _ = synthetic.make_panel(n_geos=40, n_days=126, seed=3)
        panel, _ = load_kpi_history(df.to_csv(index=False))
        cell = [f"G{i:04d}" for i in range(0, 20, 4)]
        control = [g for g in panel.geos if g not in cell]
        cfg = W.PowerConfig(pre_days=126, durations=(28,), adaptive_pre=True)
        curve = W.PowerSimulator(panel, [cell], control, cfg).run()[0]["curves"][0]
        self.assertEqual(curve["pre_days"], 56)                                 # the file leaves 8 weeks before each window
        self.assertEqual(curve["history_short"], curve["mde"] is None)          # short here, so every unsized curve is flagged
        self.assertEqual(curve["note"] == "", curve["mde"] is not None)
        if curve["mde"] is None:
            self.assertIn("Not sized", curve["note"])

    def test_season_of_the_test_weeks(self):
        """§10.2: the money figures use the last 28 days. With a year of history FOSIT measures the season; without it, it
        can only say that the test is in the year-end holidays."""
        import numpy as np
        import pandas as pd
        from fosit import explain
        from fosit.panel import Panel
        dates = pd.date_range("2025-09-01", periods=430)                    # ends 2026-11-04
        peak = np.array([(11, 20) <= (d.month, d.day) <= (12, 31) for d in dates])
        orders = np.where(peak, 130.0, 100.0) * np.ones((5, 1))
        panel = Panel(dates, [f"G{i}" for i in range(5)], {"orders": orders})
        s = W.season(panel, "orders", "2026-11-23", 28)                     # a year earlier: 2025-11-24 to 2025-12-21, all peak
        self.assertAlmostEqual(s["index"], 1.3)
        self.assertEqual(s["last_year"], ["2025-11-24", "2025-12-21"])
        self.assertTrue(s["notable"] and s["holiday"])
        calm = W.season(panel, "orders", "2027-02-01", 28)
        self.assertAlmostEqual(calm["index"], 1.0)
        self.assertFalse(calm["notable"] or calm["holiday"])
        self.assertIsNone(explain.season_note(calm))
        short_file = Panel(dates[-200:], panel.geos, {"orders": orders[:, -200:]})
        blind = W.season(short_file, "orders", "2026-11-23", 28)
        self.assertIsNone(blind["index"])
        self.assertTrue(blind["holiday"])
        self.assertIn("year-end holidays", explain.season_note(blind))
        self.assertIsNone(explain.season_note(W.season(short_file, "orders", "2027-03-01", 28)))
        note = explain.season_note(s, "orders", "geo_cells")
        self.assertIn("30% higher", note)
        self.assertIn("about 23% lower than shown", note)                   # 1 - 1/1.3: the cost per extra order the test can see
        self.assertIn("can also move the result up", note)
        scaled = explain.season_note(s, "orders", "geo_cells", "cell_level")      # §4.6: the scaled twin follows the season
        self.assertNotIn("move the result", scaled)
        self.assertEqual(scaled, explain.season_note(s, "orders", "national_holdout"))
        self.assertNotIn("move the result", explain.season_note(blind, "orders", "geo_cells", "cell_level"))
        self.assertNotIn("move the result", explain.season_note(s, "orders", "national_holdout"))
        self.assertIn("lowest return that the test can see is about 30% higher", explain.season_note(s, "revenue"))
        for text in (note, explain.season_note(blind), explain.season_note({"index": 0.8, "notable": True}, "revenue")):
            for sentence in text.split(". "):
                self.assertLessEqual(len(sentence.split()), 25, sentence)

    def test_mde_range(self):
        """§10.1 step 6: where the share of windows that detect crosses the target minus and plus one standard error."""
        pts = {0.0: 0.1, 0.05: 0.5, 0.075: 0.7, 0.0875: 0.8, 0.10: 0.9}
        asked = []
        full = lambda e: asked.append(e) or 1.0
        # 10 windows: se = 0.1265, so the levels are 0.6735 and 0.9265. The low end is between 5% and 7.5%; the high end
        # needs a lift that every window detects, which the curve does not have: one more coarse lift is tested.
        lo, hi = W.mde_range(full, pts, 0.0875, 10, 0.8)
        self.assertAlmostEqual(lo, 0.05 + (0.6735 - 0.5) / 0.2 * 0.025, places=3)
        self.assertAlmostEqual(hi, 0.10 + (0.9265 - 0.9) / 0.1 * 0.05, places=3)
        self.assertEqual(asked, [0.15])
        self.assertEqual(pts, {0.0: 0.1, 0.05: 0.5, 0.075: 0.7, 0.0875: 0.8, 0.10: 0.9})       # the stored curve is not touched
        self.assertEqual(W.mde_range(lambda e: 0.9, pts, 0.0875, 10, 0.8)[1], None)           # never reached: no upper end
        self.assertIsNone(W.mde_range(full, pts, None, 10, 0.8))
        steep = {0.0: 0.0, 0.0125: 0.4, 0.025: 1.0}                                             # the range never leaves the MDE out
        self.assertEqual(W.mde_range(full, steep, 0.025, 7, 0.8)[1], 0.025)


if __name__ == "__main__":
    unittest.main()


class Calibration(unittest.TestCase):
    def test_flag_needs_surprising_count(self):
        # 1 of 5 windows at alpha=0.10 is normal; 3 of 7 is not.
        self.assertFalse(W.calibration_flag(1, 5, 0.10))
        self.assertFalse(W.calibration_flag(2, 7, 0.10))
        self.assertTrue(W.calibration_flag(3, 7, 0.10))
        self.assertFalse(W.calibration_flag(0, 0, 0.10))
