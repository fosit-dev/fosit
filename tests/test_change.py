"""Tests that change the spend in some markets (METHODOLOGY.md §21), the simple check (§21.4), the look back (§22), and
the grade of a test with markets (§19). They run on the shipped examples, with the plan's `design.intervention` set."""
import copy
import io
import json
import os
import unittest

import pandas as pd

from tests import _util  # noqa: F401
from fosit import api, evidence, explain, lookback
from fosit import read as read_mod

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES = os.path.join(ROOT, "examples")
TODAY = "2026-11-02"


def text(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def example(name):
    plan = json.loads(text("examples", name, "plan.fosit-plan.json"))
    return plan, text("examples", name, "kpi_history.csv"), text("examples", name, "spend_delivery.csv")


def run(plan, sales, spend, intervention=None, plan_ok=None):
    c = copy.deepcopy(plan["commitment"])
    if intervention:
        c.setdefault("design", {"type": "geo_cells"})["intervention"] = intervention
    assert api.load_history(sales, c["geo"]["unit"])["ok"]
    if spend:
        assert api.load_spend(spend, c)["ok"]
    else:
        api.clear_spend()
    r = api.run_read(c, "x", TODAY, plan.get("appendix"), plan_ok=plan_ok)
    assert r["ok"], r
    return c, r


def with_drop(plan, sales, cell_index, share):
    """The example's sales with `share` of the cell's sales taken away on the test days."""
    c = plan["commitment"]
    df = pd.read_csv(io.StringIO(sales), dtype={"geo_id": str})
    rows = df.geo_id.isin(c["cells"][cell_index]["geo_ids"]) & (df.date >= c["dates"]["test_start"]) & (df.date <= c["dates"]["test_end"])
    df.loc[rows, "orders"] = (df.loc[rows, "orders"] * (1 - share)).round()
    df.loc[rows, "revenue"] = df.loc[rows, "revenue"] * (1 - share)
    return df.to_csv(index=False)


class Launch(unittest.TestCase):
    """A plan with no `intervention` reads as before: the new parts add to the result and change nothing in it."""

    @classmethod
    def setUpClass(cls):
        cls.plan, sales, spend = example("two_vendor")
        cls.c, cls.r = run(cls.plan, sales, spend)

    def test_the_result_says_launch_and_keeps_its_report_levels(self):
        self.assertEqual(self.r["change"], "launch")
        self.assertEqual(self.r["directional_level"], evidence.DIRECTIONAL_LEVEL)
        self.assertEqual(self.r["levels"], [0.9, 0.95])
        for cell in self.r["cells"]:
            self.assertIsNone(cell.get("spend_change"))
            for m in cell["kpis"].values():
                self.assertEqual(sorted(m["intervals"]), ["0.9", "0.95"])     # the 80% range is in `evidence` only
                self.assertIsNone(m.get("cut"))

    def test_every_cell_has_a_grade_that_follows_its_verdict(self):
        for cell in self.r["cells"]:
            ev = cell["evidence"]
            self.assertEqual(ev["grade"], "firm" if cell["verdict"] in evidence.FIRM_VERDICTS else ev["grade"])
            self.assertFalse(ev["capped"])
            lo, hi = cell["kpis"]["orders"]["intervals"]["0.9"]["incremental"]
            self.assertGreaterEqual(ev["interval"][0], lo - 1e-6)             # 80% is inside 90%
            self.assertLessEqual(ev["interval"][1], hi + 1e-6)

    def test_the_simple_check_agrees_with_the_twin(self):
        """§21.4: before-and-after against the control markets. It has no range of its own; it must land in the twin's."""
        for cell in self.r["cells"]:
            sd = cell["kpis"]["orders"]["simple_check"]
            self.assertTrue(sd["inside_range"], cell["label"])
            self.assertAlmostEqual(sd["incremental"], sd["observed"] - sd["expected"], places=6)
            self.assertEqual(sd["history_days"] % 7, 0)

    def test_the_answer_carries_the_grade(self):
        for ans in self.r["summary"]["cells"]:
            self.assertEqual(ans["evidence"]["label"], "Firm")
            self.assertIn("caused about", ans["headline"])


class Wording(unittest.TestCase):
    """§19: a result that only points must say so, in the headline and in the detail."""

    @classmethod
    def setUpClass(cls):
        cls.plan, sales, spend = example("null_effect")
        cls.c, cls.r = run(cls.plan, sales, spend)

    def answer(self, verdict, lean, **kw):
        r = copy.deepcopy(self.r)
        cell = r["cells"][0]
        cell["verdict"] = verdict
        cell["evidence"] = evidence.grade(verdict, lean, **kw)
        return explain.summary(r, self.c)["cells"][0]

    def test_a_direction_is_not_called_proof(self):
        up = self.answer("inconclusive", (5, 400))
        self.assertIn("points to extra sales, but it is not proof", up["headline"])
        self.assertEqual(up["pill"]["label"], "Points up, not proof")
        self.assertIn("1 time in 10", up["detail"])
        self.assertIn("do not scale", up["action"])
        down = self.answer("inconclusive", (-400, -5))
        self.assertIn("points to fewer sales", down["headline"])

    def test_noise_gets_no_direction(self):
        ans = self.answer("inconclusive", (-200, 400))
        self.assertEqual(ans["evidence"]["label"], "Only noise")
        self.assertNotIn("points to", ans["headline"])
        self.assertIsNone(ans.get("pill"))

    def test_an_early_read_gets_no_direction(self):
        plan, sales, spend = example("two_vendor")
        end = plan["commitment"]["dates"]["test_end"]
        early = "\n".join(l for l in sales.splitlines() if l.startswith("date") or l[:10] <= "2026-09-20")
        _, r = run(plan, early, None)
        self.assertTrue(r["interim"], end)
        for cell in r["cells"]:
            self.assertEqual(cell["evidence"]["grade"], "none")


class HeavyUp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan, sales, spend = example("two_vendor")
        _, cls.base = run(cls.plan, sales, spend)
        cls.c, cls.r = run(cls.plan, sales, spend, {"type": "heavy_up", "usual_spend": {"cell_1": 20000, "cell_2": 20000}})

    def test_the_sales_numbers_do_not_change(self):
        for a, b in zip(self.base["cells"], self.r["cells"]):
            self.assertEqual(a["kpis"]["orders"]["incremental"], b["kpis"]["orders"]["incremental"])
            self.assertEqual(a["kpis"]["orders"]["intervals"]["0.9"]["incremental"], b["kpis"]["orders"]["intervals"]["0.9"]["incremental"])
            self.assertEqual(a["verdict"], b["verdict"])

    def test_the_money_is_the_extra_spend_only(self):
        """§21.2: the cost per extra order of a heavy-up divides the extra spend, not all the spend, by the extra orders.
        Spend that the cell's file shows in other markets is the usual ads there, and does not count."""
        for cell in self.r["cells"]:
            sc = cell["spend_change"]
            self.assertAlmostEqual(sc["delta"], sc["own"] - 20000, places=6)
            self.assertAlmostEqual(cell["spend"], sc["delta"], places=6)
            m = cell["kpis"]["orders"]
            self.assertAlmostEqual(m["icpa"], sc["delta"] / m["incremental"], places=6)
        self.assertLess(self.r["cells"][0]["kpis"]["orders"]["icpa"], self.base["cells"][0]["kpis"]["orders"]["icpa"])

    def test_the_answer_is_about_the_extra_spend(self):
        ans = self.r["summary"]["cells"][0]
        self.assertTrue(ans["headline"].startswith("The extra spend on Vendor A caused"))
        self.assertIn("does not show what the usual spend brings", ans["note"])
        self.assertIn("in extra spend", ans["detail"])

    def test_the_checks_are_those_of_a_spend_change(self):
        by = {ch["id"]: ch for ch in self.r["checks"]}
        self.assertEqual(by["leakage"]["title"], "Control markets")           # no leak check: control markets keep their ads
        self.assertEqual(by["spend_balance"]["title"], "Change in spend")
        self.assertEqual(by["spend_balance"]["status"], "warn")               # 30,000 extra against 50,000 planned
        self.assertEqual(self.r["change"], "heavy_up")


class Cut(unittest.TestCase):
    """§21.3: a test that lowers the spend. "No drop found" is not "the cut is safe"."""

    @classmethod
    def setUpClass(cls):
        cls.plan, cls.sales, cls.spend = example("null_effect")
        dropped = with_drop(cls.plan, cls.sales, 0, 0.10)
        usual = {"cell_1": 110000, "cell_2": 110000}
        cls.c, cls.r = run(cls.plan, dropped, cls.spend, {"type": "cut", "max_drop": 0.08, "usual_spend": usual})
        _, cls.tight = run(cls.plan, cls.sales, cls.spend, {"type": "cut", "max_drop": 0.01, "usual_spend": usual})
        _, cls.pause = run(cls.plan, cls.sales, None, {"type": "pause"})

    def test_a_real_drop_is_found_and_read_as_a_drop(self):
        cell = self.r["cells"][0]
        m = cell["kpis"]["orders"]
        self.assertEqual(cell["verdict"], "negative")
        self.assertGreater(m["cut"]["lost"], 0)
        self.assertAlmostEqual(m["cut"]["lost"], -m["incremental"], places=6)
        lo, hi = m["cut"]["intervals"]["0.9"]["lost"]
        self.assertGreater(lo, 0)
        self.assertGreater(hi, lo)
        self.assertIsNone(cell["spend"])                                      # a cut has no cost per extra order
        saved = cell["spend_change"]["delta"]
        self.assertAlmostEqual(saved, 110000 - cell["spend_change"]["own"], places=6)
        self.assertAlmostEqual(m["cut"]["saved_per_lost"], saved / m["cut"]["lost"], places=6)
        ans = self.r["summary"]["cells"][0]
        self.assertEqual(ans["pill"]["label"], "Sales dropped")
        self.assertIn("sales dropped by about", ans["headline"])
        self.assertIn("Each lost order had cost about", ans["detail"])

    def test_no_drop_inside_the_limit_is_safe_at_that_limit_only(self):
        cell = self.r["cells"][1]                                             # this cell's sales were not touched
        self.assertEqual(cell["verdict"], "no_detectable_lift")
        self.assertEqual(cell["meaningful_basis_kind"], "max_drop")
        self.assertEqual(cell["evidence"]["grade"], "firm")
        ans = self.r["summary"]["cells"][1]
        self.assertIn("no drop of the size that you set as the limit", ans["headline"])
        self.assertIn("A smaller drop is possible", ans["detail"])

    def test_a_limit_the_test_cannot_rule_out_gives_no_all_clear(self):
        for cell, ans in zip(self.tight["cells"], self.tight["summary"]["cells"]):
            self.assertEqual(cell["verdict"], "inconclusive", cell["label"])
            if cell["evidence"]["grade"] == "none":
                self.assertIn("cannot tell if the lower spend is safe", ans["headline"])
                self.assertIn("not proof that the lower spend is safe", ans["action"])

    def test_a_pause_with_no_limit_never_says_safe(self):
        for cell, ans in zip(self.pause["cells"], self.pause["summary"]["cells"]):
            self.assertNotEqual(cell["meaningful_basis_kind"], "max_drop")
            self.assertNotIn("looks safe", ans["action"])
            self.assertNotIn("you set as the limit", ans["headline"])
        self.assertIsNone(self.pause["summary"]["head_to_head"])              # no "which vendor is better" for a cut
        self.assertIsNone(self.r["summary"]["head_to_head"])

    def test_the_verdict_rule(self):
        class Est:
            def __init__(self, lo, hi):
                self.lo, self.hi = lo, hi

            def incremental_interval(self, level):
                return self.lo, self.hi
        v = lambda lo, hi, limit, fit=True: read_mod.verdict_cut(Est(lo, hi), 0.9, limit, fit)[0]
        self.assertEqual(v(-900, -100, 300), "negative")
        self.assertEqual(v(-200, 150, 300), "no_detectable_lift")
        self.assertEqual(v(-400, 150, 300), "inconclusive")
        self.assertEqual(v(-200, 150, None), "inconclusive")                  # no limit, so no all-clear
        self.assertEqual(v(50, 400, 300), "positive")
        self.assertEqual(v(-900, -100, 300, False), "inconclusive")           # a twin that did not fit decides nothing


class LookBack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan, cls.sales, _ = example("two_vendor")
        c = cls.plan["commitment"]
        assert api.load_history(cls.sales, "cbsa")["ok"]
        api.clear_spend()
        cls.cfg = {"test_geos": c["cells"][0]["geo_ids"], "label": "North", "control": c["control"]["geo_ids"],
                   "test_start": c["dates"]["test_start"], "test_end": c["dates"]["test_end"], "unit": "cbsa"}
        cls.r = api.lookback_read(cls.cfg, TODAY)

    def test_it_reads_with_the_planned_tests_estimator(self):
        self.assertTrue(self.r["ok"], self.r)
        c = self.r["commitment"]
        self.assertTrue(c["lookback"])
        self.assertEqual(c["method"]["estimator"], "ridge_ascm")
        self.assertEqual(c["method"]["report_levels"], [0.9, 0.95])
        lo, hi = self.r["cells"][0]["kpis"]["orders"]["intervals"]["0.9"]["incremental"]
        true_orders = json.loads(text("examples", "two_vendor", "truth.json"))["cells"]["cell_1"]["true_incremental_orders"]
        self.assertTrue(lo <= true_orders <= hi, (lo, true_orders, hi))

    def test_every_result_is_a_direction_at_most(self):
        cell = self.r["cells"][0]
        self.assertEqual(cell["verdict"], "positive")
        self.assertEqual((cell["evidence"]["grade"], cell["evidence"]["capped"]), ("directional", True))
        ans = self.r["summary"]["cells"][0]
        self.assertEqual(ans["pill"]["label"], "Direction only")
        self.assertNotIn("caused", ans["headline"])
        self.assertIn("the numbers point to about", ans["headline"])
        self.assertIn("not locked before", ans["detail"])
        self.assertEqual(self.r["summary"]["notes"][0], lookback.NOTE)

    def test_it_refuses_what_it_cannot_read(self):
        with self.assertRaises(ValueError):
            api.lookback_plan({**self.cfg, "test_geos": ["nowhere"]})
        with self.assertRaises(ValueError):
            api.lookback_plan({**self.cfg, "control": self.cfg["control"][:2]})
        with self.assertRaises(ValueError):
            api.lookback_plan({**self.cfg, "test_start": "2026-03-20"})       # under 8 weeks of history before it


class PlanDoesNotMatch(unittest.TestCase):
    """§19.1: a plan that was changed, or that is not the plan from the email, gives a direction at most."""

    @classmethod
    def setUpClass(cls):
        cls.plan, sales, spend = example("two_vendor")
        cls.c, cls.good = run(cls.plan, sales, spend)
        _, cls.bad = run(cls.plan, sales, spend, plan_ok=False)

    def test_the_numbers_and_the_verdict_stay(self):
        for a, b in zip(self.good["cells"], self.bad["cells"]):
            self.assertEqual(a["verdict"], b["verdict"])
            self.assertEqual(a["kpis"]["orders"]["incremental"], b["kpis"]["orders"]["incremental"])

    def test_no_result_is_firm(self):
        self.assertIn("firm", [cl["evidence"]["grade"] for cl in self.good["cells"]])
        for cl in self.bad["cells"]:
            self.assertNotEqual(cl["evidence"]["grade"], "firm")
            self.assertIn("does not match the fingerprint", " ".join(cl["evidence"]["reasons"]))

    def test_the_answer_points_and_does_not_tell_to_scale_or_keep(self):
        for ans in self.bad["summary"]["cells"]:
            self.assertNotIn(" caused ", ans["headline"])
            self.assertIn(ans["pill"]["label"], ("Direction only", "Only noise"))
            self.assertEqual(ans["action"], explain.CAPPED_ACTION)
        positive = [a for a, cl in zip(self.bad["summary"]["cells"], self.bad["cells"]) if cl["verdict"] == "positive"]
        self.assertTrue(positive)
        self.assertIn("the numbers point to", positive[0]["headline"])
        self.assertEqual(positive[0]["pill"]["label"], "Direction only")

    def test_no_fingerprint_is_a_warning_and_not_a_ceiling(self):
        self.assertEqual([cl["evidence"]["grade"] for cl in self.good["cells"]],
                         [cl["evidence"]["grade"] for cl in run(self.plan, *example("two_vendor")[1:], plan_ok=None)[1]["cells"]])

    def test_a_crossover_is_capped_too(self):
        plan, sales, spend = example("crossover_small")
        _, r = run(plan, sales, spend, plan_ok=False)
        self.assertNotEqual(r["cells"][0]["evidence"]["grade"], "firm")


class OneRuleEverywhere(unittest.TestCase):
    """The kinds of change, and the fields that carry them, are the same in the engine, the schema and the skill's CLI."""

    def test_the_schema_knows_every_kind_of_change(self):
        schema = json.loads(text("schema", "locked_plan.schema.json"))
        iv = schema["properties"]["commitment"]["properties"]["design"]["properties"]["intervention"]
        self.assertEqual(set(iv["properties"]["type"]["enum"]), set(read_mod.CHANGES) - {"launch"})
        self.assertFalse(iv["additionalProperties"])
        self.assertEqual(set(iv["properties"]), {"type", "usual_spend", "max_drop"})
        self.assertNotIn("intervention", schema["properties"]["commitment"]["properties"]["design"]["required"])   # old plans stay valid

    def test_the_cli_writes_the_same_fields(self):
        cli = text("skill", "fosit", "scripts", "fosit_cli.py")
        self.assertIn('choices=["launch", "heavy_up", "cut", "pause", "other"]', cli)
        self.assertIn('c["design"]["intervention"] = iv', cli)
        self.assertIn('iv["usual_spend"]', cli)
        self.assertIn('iv["max_drop"]', cli)
        for cmd in ('"explore"', '"household-size"', '"household-plan"', '"household-read"', '"lookback"'):
            self.assertIn(cmd, cli)

    def test_a_plan_with_no_intervention_is_a_launch(self):
        self.assertEqual(read_mod.intervention({})["type"], "launch")
        self.assertEqual(read_mod.intervention({"design": {"type": "geo_cells"}})["type"], "launch")
        self.assertEqual(explain.change_kind({"design": {"intervention": {"type": "cut"}}}), "cut")


if __name__ == "__main__":
    unittest.main()
