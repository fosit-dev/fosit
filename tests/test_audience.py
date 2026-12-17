"""Household tests (METHODOLOGY.md §20): a household holdout and ghost bidding, at three levels of data, with the plain
answer and the checks. The worked numbers are the examples an analyst would check by hand."""
import hashlib
import json
import os
import unittest

import numpy as np
import pandas as pd

from tests import _util  # noqa: F401
from fosit import api, audience, audience_report

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = {"name": "FOSIT", "version": "test", "core_sha256": "0" * 64}
HOLDOUT = "group,households,buyers,revenue\ntest,8000,400,40000\ncontrol,2000,80,8000\n"
GHOST = ("group,segment,households,buyers,reached_households,reached_buyers\n"
         "test,A,10000,500,10000,500\ncontrol,A,10000,480,10000,480\n"
         "test,B,10000,300,10000,300\ncontrol,B,10000,100,10000,100\n")


def plan(design="household_holdout", share=0.2, **over):
    cfg = {"design": design, "test_name": "Test", "test_start": "2027-02-01", "test_end": "2027-02-28", "cooldown_end": "2027-03-07",
           "control_share": share, "households": 10000, "baseline_rate": 0.04, "blocking_confirmed": True, **over}
    return audience.commitment(cfg, TOOL, "2027-01-20T10:00:00Z")


def read(text, commitment=None, **options):
    loaded = api.household_load("summary", {"summary": text})
    assert loaded["ok"], loaded["issues"]
    return api.household_read(commitment, {"today": "2027-03-10", **options})


class Statistics(unittest.TestCase):
    def test_wilson_and_newcombe_match_published_values(self):
        # Newcombe 1998, Statistics in Medicine 17:873-890, Table II, method 10: 56/70 against 48/80
        lo, hi = audience.diff_interval(56, 70, 48, 80, 0.95)
        self.assertAlmostEqual(lo, 0.0524, places=3)
        self.assertAlmostEqual(hi, 0.3339, places=3)
        w = audience.wilson(81, 263, audience.z_for(0.95))          # Wilson 95% for 81/263 (Newcombe 1998, single proportion)
        self.assertAlmostEqual(w[0], 0.2553, places=3)
        self.assertAlmostEqual(w[1], 0.3662, places=3)

    def test_the_range_is_wider_at_a_higher_level_and_contains_the_estimate(self):
        last = None
        for level in (0.80, 0.90, 0.95):
            lo, hi = audience.diff_interval(400, 8000, 80, 2000, level)
            self.assertLess(lo, 0.01)
            self.assertGreater(hi, 0.01)
            if last:
                self.assertLess(lo, last[0])
                self.assertGreater(hi, last[1])
            last = (lo, hi)

    def test_coverage_and_false_leans(self):
        """§19.2, §20.2: the 90% range covers the truth about 90% of the time, and with no effect a test points up about
        1 time in 10. Seeded, so the numbers do not move."""
        rng = np.random.default_rng(3)
        n, nt, nc, rate = 4000, 8000, 2000, 0.04
        cover = up = 0
        for _ in range(n):
            xt, xc = rng.binomial(nt, rate), rng.binomial(nc, rate)
            lo, hi = audience.diff_interval(xt, nt, xc, nc, 0.90)
            cover += lo <= 0 <= hi
            up += audience.diff_interval(xt, nt, xc, nc, 0.80)[0] > 0
        self.assertTrue(0.885 <= cover / n <= 0.925, cover / n)
        self.assertTrue(0.075 <= up / n <= 0.125, up / n)


class HoldoutExample(unittest.TestCase):
    """8,000 households with ads and 400 buyers; 2,000 without and 80 buyers."""

    @classmethod
    def setUpClass(cls):
        cls.r = read(HOLDOUT, plan(), spend=5000, attributed=200)

    def test_the_numbers(self):
        v = self.r["views"]["all"]
        self.assertAlmostEqual(v["incremental"], 80, places=6)         # 400 - 8,000 x 4%
        self.assertAlmostEqual(v["lift"], 0.25, places=6)
        m = self.r["money"]
        self.assertAlmostEqual(m["icpa"], 62.5, places=6)              # 5,000 / 80
        self.assertAlmostEqual(m["iroas"], 1.6, places=6)              # 80 buyers x 100 a buyer / 5,000
        self.assertAlmostEqual(m["break_even_margin"], 0.625, places=6)
        self.assertAlmostEqual(m["incremental_share"], 0.4, places=6)  # 80 of the 200 that the vendor's report credits

    def test_the_verdict_is_on_the_plans_range(self):
        lo, hi = self.r["views"]["all"]["intervals"]["0.9"]["incremental"]
        self.assertGreater(lo, 0)
        self.assertEqual(self.r["verdict"], "positive")
        self.assertEqual(self.r["evidence"]["grade"], "firm")
        lo95, _ = self.r["views"]["all"]["intervals"]["0.95"]["incremental"]
        self.assertLess(lo95, 0)                                       # the 95% range includes zero: shown, not hidden
        self.assertNotIn("0.8", self.r["views"]["all"]["intervals"])   # the working range lives in `evidence` only

    def test_the_answer_in_plain_words(self):
        a = self.r["summary"]
        self.assertIn("caused about 80 extra buyers", a["headline"])
        self.assertEqual(a["evidence"]["label"], "Firm")
        self.assertIn("40%", " ".join(a["notes"]))
        md = api.household_markdown(self.r, plan())
        self.assertIn("## Checks", md)
        page = api.household_html(self.r, plan())
        self.assertNotIn("<script", page)
        self.assertNotIn("http", page)                                 # nothing loads from, or goes to, another place

    def test_csv_has_every_number(self):
        rows = self.r["csv"].splitlines()
        self.assertGreater(len(rows), 5)
        self.assertIn("extra_buyers", self.r["csv"])
        self.assertIn("evidence: firm", self.r["csv"])


class NoPlan(unittest.TestCase):
    def test_a_read_with_no_plan_is_a_direction_at_most(self):
        r = read(HOLDOUT, None, control_share=0.2)
        self.assertEqual(r["verdict"], "positive")
        self.assertEqual((r["evidence"]["grade"], r["evidence"]["capped"]), ("directional", True))
        self.assertFalse(r["pre_registered"])
        a = r["summary"]
        self.assertEqual(a["pill"], "Direction only")
        self.assertNotIn("caused", a["headline"])
        self.assertIn("not proof", a["detail"])
        self.assertIn("no plan that was locked before the test", a["detail"])

    def test_a_plan_that_does_not_match_its_fingerprint_is_a_direction_at_most(self):
        r = read(HOLDOUT, plan(), plan_ok=False)
        self.assertEqual(r["evidence"]["grade"], "directional")
        self.assertTrue(r["evidence"]["capped"])


class Grades(unittest.TestCase):
    def test_a_weak_result_can_point_without_being_proof(self):
        # 4.75% against 4.0%: the 90% range includes zero, the 80% range does not
        r = read("group,households,buyers\ntest,8000,380\ncontrol,2000,80\n", plan(basis="min_lift", min_lift=0.02))
        lo, hi = r["views"]["all"]["intervals"]["0.9"]["incremental"]
        self.assertLess(lo, 0)
        self.assertGreater(r["lean_interval"][0], 0)
        self.assertEqual(r["verdict"], "inconclusive")
        self.assertEqual((r["evidence"]["grade"], r["evidence"]["lean"]), ("directional", "up"))
        a = r["summary"]
        self.assertIn("not proof", a["headline"])
        self.assertIn("1 time in 10", a["detail"])

    def test_noise_is_called_noise(self):
        r = read("group,households,buyers\ntest,8000,324\ncontrol,2000,80\n", plan(basis="min_lift", min_lift=0.02))
        self.assertEqual(r["verdict"], "inconclusive")
        self.assertEqual(r["evidence"]["grade"], "none")
        self.assertIn("no direction", r["summary"]["detail"])
        self.assertNotIn("points to", r["summary"]["headline"])

    def test_an_effect_of_a_useful_size_can_be_ruled_out(self):
        big = "group,households,buyers\ntest,800000,32100\ncontrol,200000,8000\n"
        r = read(big, plan(basis="min_lift", min_lift=0.05, households=1_000_000))
        self.assertEqual(r["verdict"], "no_detectable_lift")
        self.assertEqual(r["evidence"]["grade"], "firm")

    def test_too_few_buyers_is_never_a_result(self):
        r = read("group,households,buyers\ntest,800,12\ncontrol,200,1\n", plan())
        self.assertEqual(r["verdict"], "inconclusive")
        self.assertEqual(r["evidence"]["grade"], "none")
        self.assertEqual(next(c for c in r["checks"] if c["id"] == "volume")["status"], "warn")

    def test_an_early_read_gives_no_verdict_and_no_direction(self):
        r = read(HOLDOUT, plan(), today="2027-02-20")
        self.assertTrue(r["interim"])
        self.assertEqual(r["verdict"], "inconclusive")
        self.assertEqual(r["provisional_verdict"], "positive")
        self.assertEqual(r["evidence"]["grade"], "none")
        self.assertIn("too early", r["summary"]["headline"])


class GhostExample(unittest.TestCase):
    """Two audiences with 10,000 households in each group: A buys 5% with ads and 4.8% without; B buys 3% and 1%."""

    @classmethod
    def setUpClass(cls):
        cls.plan = plan("ghost_bidding", 0.5, households=40000, baseline_rate=0.03, reach=1.0, segments=["A", "B"])
        cls.r = read(GHOST, cls.plan)

    def test_it_compares_households_with_an_ad_opportunity(self):
        self.assertEqual(self.r["primary_view"], "reached")
        self.assertAlmostEqual(self.r["views"]["reached"]["incremental"], 220, places=6)

    def test_segments_are_compared_by_extra_buyers_not_by_purchase_rate(self):
        seg = {s["segment"]: s for s in self.r["segments"]}
        self.assertAlmostEqual(seg["A"]["per_10000"], 20, places=6)
        self.assertAlmostEqual(seg["B"]["per_10000"], 200, places=6)
        self.assertAlmostEqual(seg["A"]["lift"], 0.0417, places=3)
        self.assertAlmostEqual(seg["B"]["lift"], 2.0, places=6)
        self.assertEqual(seg["A"]["evidence"]["grade"], "none")        # the audience that buys most needs the ads least
        self.assertEqual(seg["B"]["evidence"]["grade"], "firm")
        self.assertIn("2 segments", self.r["segments_note"])

    def test_a_segment_that_was_not_named_first_is_a_direction_at_most(self):
        r = read(GHOST, plan("ghost_bidding", 0.5, households=40000, baseline_rate=0.03, reach=1.0, segments=["A"]))
        seg = {s["segment"]: s for s in r["segments"]}
        self.assertFalse(seg["B"]["planned"])
        self.assertEqual((seg["B"]["evidence"]["grade"], seg["B"]["evidence"]["capped"]), ("directional", True))

    def test_unequal_ad_opportunities_fall_back_to_the_whole_groups(self):
        """If far more test households 'had an opportunity' than control households, the ghost log misses some, and the
        two sets are not alike. FOSIT then compares the whole groups, which the random split still protects."""
        bad = ("group,households,buyers,reached_households,reached_buyers\n"
               "test,10000,400,6000,300\ncontrol,10000,300,3000,120\n")
        r = read(bad, plan("ghost_bidding", 0.5, households=20000, baseline_rate=0.03, reach=0.5))
        check = next(c for c in r["checks"] if c["id"] == "opportunity_balance")
        self.assertTrue(check["blocking"])
        self.assertEqual(r["primary_view"], "all")


class Checks(unittest.TestCase):
    def test_a_split_that_is_not_the_planned_one_caps_the_result(self):
        r = read("group,households,buyers\ntest,8000,400\ncontrol,1500,60\n", plan())          # planned 20%, got 15.8%
        split = next(c for c in r["checks"] if c["id"] == "split")
        self.assertEqual(split["status"], "warn")
        self.assertTrue(r["evidence"]["capped"])
        self.assertEqual(r["evidence"]["grade"], "directional")

    def test_bad_files_get_a_plain_error(self):
        for text, code in (("group,households\ntest,10\n", "audience_missing_columns"),
                           ("group,households,buyers\ntest,100,5\n", "audience_one_group"),
                           ("group,households,buyers\ntest,100,500\ncontrol,100,5\n", "audience_more_buyers"),
                           ("group,households,buyers\nred,100,5\ncontrol,100,5\n", "audience_unknown_group")):
            out = api.household_load("summary", {"summary": text})
            self.assertFalse(out["ok"], text)
            self.assertIn(code, [i["code"] for i in out["issues"]], text)


    def test_reached_buyers_are_a_part_of_the_groups_buyers(self):
        bad = ("group,households,buyers,reached_households,reached_buyers\n"
               "test,8000,400,4000,450\ncontrol,2000,80,1000,40\n")
        counts, issues = audience.load_summary(bad)
        self.assertIsNone(counts)
        self.assertTrue(any("reached_buyers is larger than buyers" in i.message for i in issues))


class DataLevels(unittest.TestCase):
    """The same test given as counts, as one row for each household, and as logs must give the same numbers."""

    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(11)
        n = 30000
        group = np.where(rng.random(n) < 0.3, "control", "test")
        reached = rng.random(n) < 0.5
        buy = rng.random(n) < 0.03 * (1 + 0.6 * (reached & (group == "test")))
        revenue = np.where(buy, 50.0, 0.0)
        cls.hh = pd.DataFrame({"household_id": [f"h{i}" for i in range(n)], "group": group, "reached": reached.astype(int),
                               "orders": buy.astype(int), "revenue": revenue})
        cls.exposures = pd.DataFrame({"household_id": cls.hh.household_id[reached], "date": "2027-02-01",
                                      "type": np.where(group[reached] == "test", "ad", "ghost")})
        cls.purchases = pd.DataFrame({"household_id": cls.hh.household_id[buy], "date": "2027-02-10", "revenue": 50.0})

    def numbers(self, level, files, window=None):
        out = api.household_load(level, files, window)
        self.assertTrue(out["ok"], out["issues"])
        r = api.household_read(None, {"design": "ghost_bidding", "control_share": 0.3})
        return {v: (r["views"][v]["test"]["households"], r["views"][v]["test"]["buyers"], r["views"][v]["control"]["households"],
                    r["views"][v]["control"]["buyers"], round(r["views"][v]["incremental"], 6)) for v in r["views"]}

    def test_three_levels_one_answer(self):
        hh = self.hh
        rows = []
        for g in ("test", "control"):
            x = hh[hh.group == g]
            rows.append(f"{g},{len(x)},{int(x.orders.sum())},{int(x.reached.sum())},{int(x.orders[x.reached == 1].sum())}")
        summary = "group,households,buyers,reached_households,reached_buyers\n" + "\n".join(rows) + "\n"
        a = self.numbers("summary", {"summary": summary})
        b = self.numbers("households", {"households": hh.to_csv(index=False)})
        c = self.numbers("logs", {"exposures": self.exposures.to_csv(index=False), "purchases": self.purchases.to_csv(index=False),
                                  "assignment": hh[["household_id", "group"]].to_csv(index=False)},
                         {"start": "2027-02-01", "end": "2027-03-07", "ads_end": "2027-02-28"})
        self.assertEqual(a, b)
        self.assertEqual(a, c)
        self.assertEqual(set(a), {"all", "reached"})

    def test_logs_without_an_assignment_file_compare_the_reached_households_only(self):
        out = self.numbers("logs", {"exposures": self.exposures.to_csv(index=False), "purchases": self.purchases.to_csv(index=False)})
        self.assertEqual(set(out), {"reached"})

    def test_a_purchase_before_the_first_ad_opportunity_does_not_count(self):
        ex = "household_id,date,type\na,2027-02-10,ad\nb,2027-02-10,ghost\nc,2027-02-01,ad\nd,2027-02-01,ghost\n"
        pu = "household_id,date\na,2027-02-05\nb,2027-02-12\nc,2027-02-05\n"
        data, issues = audience.load_logs(ex, pu)
        self.assertIsNotNone(data, issues)
        arms = data.arms[("reached", audience.EVERYONE)]
        self.assertEqual(arms["test"].buyers, 1)            # c only: a bought before its first ad
        self.assertEqual(arms["control"].buyers, 1)


class Planning(unittest.TestCase):
    def test_sizing_matches_the_two_proportion_formula(self):
        s = audience.size(100_000, 0.2, 0.02)
        z = audience.z_for(0.90) + audience._N.inv_cdf(0.80)
        expect = z * (0.02 * 0.98 * (1 / 80_000 + 1 / 20_000)) ** 0.5 / 0.02
        self.assertAlmostEqual(s["all"]["mde"], expect, places=9)
        self.assertLess(s["all"]["mde_directional"], s["all"]["mde"])

    def test_ghost_bidding_is_sharper_when_reach_is_low(self):
        """A holdout dilutes the effect with households that never see an ad. Ghost bidding does not."""
        s = audience.size(1_000_000, 0.2, 0.02, reach=0.15)
        self.assertLess(s["reached"]["mde"], s["all"]["holdout_needs_on_reached"])
        full = audience.size(1_000_000, 0.2, 0.02, reach=1.0)
        self.assertAlmostEqual(full["reached"]["mde"], full["all"]["mde"], places=9)

    def test_power_of_the_sizing_holds_in_simulation(self):
        s = audience.size(100_000, 0.2, 0.02)
        rng = np.random.default_rng(5)
        hits = sum(audience.diff_interval(rng.binomial(80_000, 0.02 * (1 + s["all"]["mde"])), 80_000,
                                          rng.binomial(20_000, 0.02), 20_000, 0.90)[0] > 0 for _ in range(2000))
        self.assertTrue(0.76 <= hits / 2000 <= 0.84, hits / 2000)

    def test_the_plan_needs_the_vendors_confirmation_and_a_size_or_a_target(self):
        with self.assertRaises(ValueError):
            plan(blocking_confirmed=False)
        with self.assertRaises(ValueError):
            plan(households=None, baseline_rate=None)
        self.assertEqual(plan(households=None, baseline_rate=None, basis="min_lift", min_lift=0.1)["decision"]["min_lift"], 0.1)

    def test_the_plan_hashes_the_same_in_python_and_javascript(self):
        """docs/PREREGISTRATION.md: every number in a plan is an integer, or a decimal from 0.0001 that both write alike."""
        c = plan("ghost_bidding", 0.25, households=400000.0, baseline_rate=0.019840638721, reach=0.3, segments=["b", "a"])
        text = json.dumps(c, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        self.assertNotIn("e-", text)
        self.assertNotIn(".0,", text)
        self.assertNotIn(".0}", text)
        self.assertEqual(c["sizing"]["households"], 400000)
        self.assertEqual(c["segments"], ["a", "b"])
        self.assertEqual(len(hashlib.sha256(text.encode()).hexdigest()), 64)

    def test_the_plan_matches_its_schema_fields(self):
        with open(os.path.join(ROOT, "schema", "household_plan.schema.json"), encoding="utf-8") as f:
            schema = json.load(f)
        props = schema["properties"]["commitment"]
        c = plan("ghost_bidding", 0.5, reach=0.4, segments=["A"], advertiser_label="Shop")
        self.assertTrue(set(props["required"]) <= set(c))
        self.assertTrue(set(c) <= set(props["properties"]))
        for key in ("design", "dates", "method", "decision", "sizing", "kpi"):
            self.assertTrue(set(c[key]) <= set(props["properties"][key]["properties"]), key)
            self.assertTrue(set(props["properties"][key]["required"]) <= set(c[key]), key)

    def test_the_plan_page_says_what_each_side_does(self):
        c = plan("ghost_bidding", 0.5, reach=0.4)
        md = audience_report.plan_markdown(c, "ab" * 32)
        for words in ("at random", "ghost ad", "before the first ad", "2027-03-07", "ABABABAB"):
            self.assertIn(words, md)
        self.assertNotIn("<script", audience_report.plan_html(c, "ab" * 32))


if __name__ == "__main__":
    unittest.main()
