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
