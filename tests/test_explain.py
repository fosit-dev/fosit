"""Plain answers, interactive pages, and the realistic data rules (METHODOLOGY.md §11.1, docs/UX_FLOW.md §Writing)."""
import json
import os
import re
import unittest

from tests import _util  # noqa: F401
from fosit import api, explain

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples")


def example(name):
    with open(os.path.join(ROOT, name, "plan.fosit-plan.json")) as f:
        plan = json.load(f)
    with open(os.path.join(ROOT, name, "kpi_history.csv")) as f:
        sales = f.read()
    with open(os.path.join(ROOT, name, "spend_delivery.csv")) as f:
        spend = f.read()
    return plan, sales, spend


def read(plan, sales, spend=None, today="2026-11-09", keep=lambda d: True):
    text = "\n".join(l for l in sales.splitlines() if l.startswith("date") or keep(l[:10]))
    assert api.load_history(text, plan["commitment"]["geo"]["unit"])["ok"]
    if spend:
        assert api.load_spend(spend, plan["commitment"])["ok"]
    else:
        api.clear_spend()
    return api.run_read(plan["commitment"], plan["hash"]["value"], today, plan.get("appendix"))


def sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


class LateData(unittest.TestCase):
    """Don't send people back for data because a day or two hasn't arrived yet."""

    @classmethod
    def setUpClass(cls):
        cls.plan, cls.sales, _ = example("national_holdout")     # cooldown ends 2026-10-11, ads end 2026-10-04

    def test_two_missing_cooldown_days_still_read_as_final(self):
        r = read(self.plan, self.sales, keep=lambda d: d <= "2026-10-09")
        self.assertTrue(r["ok"])
        self.assertFalse(r["interim"])
        timing = next(c for c in r["checks"] if c["id"] == "timing")
        self.assertEqual(timing["status"], "pass")
        self.assertIn("2 days before the planned end", timing["detail"])
        self.assertNotIn("notes", [k for k, v in r["summary"].items() if v])

    def test_three_missing_days_are_an_early_read(self):
        r = read(self.plan, self.sales, keep=lambda d: d <= "2026-10-08")
        self.assertTrue(r["interim"])
        self.assertTrue(r["summary"]["notes"])

    def test_the_grace_never_covers_days_with_ads(self):
        plan = json.loads(json.dumps(self.plan))
        plan["commitment"]["dates"]["cooldown_end"] = plan["commitment"]["dates"]["test_end"]   # no cooldown
        r = read(plan, self.sales, keep=lambda d: d <= "2026-10-03")
        self.assertTrue(r["interim"])

    def test_history_that_starts_late_is_used_when_8_weeks_remain(self):
        r = read(self.plan, self.sales, keep=lambda d: d >= "2026-03-20")
        self.assertTrue(r["ok"])
        self.assertEqual(r["window"]["pre_start"], "2026-03-20")
        hist = next(c for c in r["checks"] if c["id"] == "history")
        self.assertEqual(hist["status"], "warn")
        self.assertIn("you do not need more data", hist["detail"])

    def test_less_than_8_weeks_of_history_says_exactly_what_to_add(self):
        r = read(self.plan, self.sales, keep=lambda d: d >= "2026-07-15")
        self.assertFalse(r["ok"])
        self.assertIn("2026-07-13", r["errors"][0])      # 56 days before the history ends on 2026-09-06


class CrossoverLateData(unittest.TestCase):
    def test_a_last_block_missing_two_days_still_counts(self):
        plan, sales, _ = example("crossover_small")      # the last block ends 2026-10-25
        r = read(plan, sales, keep=lambda d: d <= "2026-10-23")
        self.assertTrue(r["ok"])
        self.assertFalse(r["interim"])
        self.assertEqual(len(r["cells"][0]["kpis"]["orders"]["under_the_hood"]["blocks"]), 8)
        r = read(plan, sales, keep=lambda d: d <= "2026-10-22")
        self.assertTrue(r["interim"])
        self.assertEqual(len(r["cells"][0]["kpis"]["orders"]["under_the_hood"]["blocks"]), 7)


class Answers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = {}
        for name in ("national_holdout", "crossover_small"):
            plan, sales, spend = example(name)
            cls.out[name] = (plan, read(plan, sales, spend))

    def test_the_answer_comes_first_in_plain_words(self):
        plan, r = self.out["national_holdout"]
        a = r["summary"]["cells"][0]
        self.assertEqual(a["verdict"], "positive")
        self.assertTrue(a["headline"].startswith("CTV campaign caused about"))
        self.assertIn("One extra order cost about", a["detail"])
        self.assertTrue(a["action"])

    def test_sentences_stay_short(self):
        """ASD-STE100: at most 25 words in a descriptive sentence (20 in an instruction)."""
        for plan, r in self.out.values():
            for a in r["summary"]["cells"]:
                for part in (a["headline"], a["detail"], a["action"]):
                    for s in sentences(part):
                        self.assertLessEqual(len(s.split()), 25, s)
            for group in explain.checklist(plan["commitment"]):
                for item in group["items"]:
                    self.assertLessEqual(len(item.split()), 20, item)

    def test_a_target_turns_the_answer_into_a_decision(self):
        plan, r = self.out["national_holdout"]
        c = json.loads(json.dumps(plan["commitment"]))
        c["decision"]["target_icpa"] = 60.0          # the whole cost range ($13-$51) is below it
        self.assertTrue(explain.summary(r, c)["cells"][0]["action"].startswith("Keep CTV campaign."))
        c["decision"]["target_icpa"] = 10.0
        self.assertIn("costs more than your target", explain.summary(r, c)["cells"][0]["action"])


def short(case, *parts):
    for part in parts:
        for s in sentences(part or ""):
            case.assertLessEqual(len(s.split()), 25, s)


def with_target(plan, **decision):
    out = json.loads(json.dumps(plan))
    out["commitment"]["decision"].update(decision)
    return out


class AnswersFollowTheBasis(unittest.TestCase):
    """An answer says "pay off" or "stop" only when the plan locked a money target and the read used it (METHODOLOGY §8).

    From the independent review of 2026-12: the planner's default is "I'm not sure yet", and that path used to end in
    "did not pay off: stop it"."""

    @classmethod
    def setUpClass(cls):
        cls.plan, cls.sales, cls.spend = example("null_effect")
        cls.r = read(cls.plan, cls.sales, cls.spend)

    def test_no_target_means_no_stop_advice(self):
        self.assertEqual({cell["meaningful_basis_kind"] for cell in self.r["cells"]}, {"planned_mde"})
        for a in self.r["summary"]["cells"]:
            self.assertEqual(a["verdict"], "no_detectable_lift")
            text = " ".join([a["headline"], a["detail"], a["action"]])
            for phrase in ("pay off", "stop it", "Do not spend more"):
                self.assertNotIn(phrase, text)
            self.assertIn("no effect of the size it was built to see", a["headline"])
            self.assertIn("one extra order cost about", a["action"])       # a floor the reader can compare with their margin

    def test_a_locked_target_keeps_the_firm_answer(self):
        r = read(with_target(self.plan, meaningful_effect_basis="target_icpa", target_icpa=60.0), self.sales, self.spend)
        self.assertEqual(r["cells"][0]["meaningful_basis_kind"], "target_icpa")
        self.assertIn("did not cause enough extra sales to pay off", r["summary"]["cells"][0]["headline"])
        self.assertFalse([ch for ch in r["checks"] if ch["id"] == "basis"])

    def test_a_locked_target_is_never_replaced(self):
        """§8, decided 2026-12-03: without the spend, a locked target gives no threshold. FOSIT does not judge by the planned MDE."""
        r = read(with_target(self.plan, meaningful_effect_basis="target_icpa", target_icpa=60.0), self.sales, None)
        for cell in r["cells"]:
            self.assertIsNone(cell["meaningful_effect"])
            self.assertIsNone(cell["meaningful_basis_kind"])
            self.assertEqual(cell["verdict"], "inconclusive")           # "no detectable lift" with the planned MDE in its place
            self.assertIn("needs the spend file", cell["verdict_reason"])
        rows = [ch for ch in r["checks"] if ch["id"] == "basis"]
        self.assertEqual([ch["status"] for ch in rows], ["warn"])
        self.assertIn("Vendor A, Vendor B", rows[0]["detail"])
        for a in r["summary"]["cells"]:
            self.assertIn("cannot tell without the spend file", a["headline"])
            self.assertNotIn("pay off", a["headline"] + a["detail"])
            self.assertIn("Load the spend file", a["action"])
            short(self, a["headline"], a["detail"], a["action"])
        short(self, rows[0]["detail"], r["cells"][0]["verdict_reason"])
        self.assertIn("needs the spend file", r["summary"]["head_to_head"]["headline"])

    def test_the_spend_file_gives_the_verdict_the_plan_locked(self):
        """The stand-in could give a firmer verdict than the locked rule: Vendor B, target 60, range up to 3,756 orders."""
        plan, sales, spend = example("vendor_split")
        locked = with_target(plan, meaningful_effect_basis="target_icpa", target_icpa=60.0)
        with_spend, without = read(locked, sales, spend), read(locked, sales, None)
        b = with_spend["cells"][1]
        self.assertEqual(round(b["meaningful_effect"]), 3333)           # 200,000 of spend / 60
        self.assertEqual(b["verdict"], "inconclusive")
        self.assertEqual(read(plan, sales, None)["cells"][1]["verdict"], "no_detectable_lift")      # the planned MDE, when it is the locked basis
        self.assertEqual([cell["verdict"] for cell in without["cells"]], ["positive", "inconclusive"])    # a range above zero needs no threshold
        self.assertIn("Load the spend file", without["summary"]["cells"][0]["action"])
        self.assertEqual([cell["verdict"] for cell in with_spend["cells"]], ["positive", "inconclusive"])

    def test_a_cell_with_no_spend_rows_is_named(self):
        """The spend file is there, but one vendor's rows are not: only that cell loses its threshold."""
        only_a = "\n".join(l for l in self.spend.splitlines() if l.startswith("date") or ",Vendor A," in l)
        r = read(with_target(self.plan, meaningful_effect_basis="target_icpa", target_icpa=60.0), self.sales, only_a)
        self.assertEqual([cell["meaningful_basis_kind"] for cell in r["cells"]], ["target_icpa", None])
        rows = [ch for ch in r["checks"] if ch["id"] == "basis"]
        self.assertIn("no spend for Vendor B.", rows[0]["detail"])

    def test_extra_orders_are_not_called_a_win(self):
        plan, sales, spend = example("two_vendor")
        r = read(plan, sales, spend)
        for a in r["summary"]["cells"]:
            self.assertEqual(a["verdict"], "positive")
            self.assertNotIn("works", a["action"])
            self.assertIn("of extra revenue", a["detail"])
        self.assertIn("less than the spend", r["summary"]["cells"][1]["action"])      # Vendor B: about 0.65 back per 1 spent

    def test_older_results_carry_the_basis_in_their_note(self):
        self.assertEqual(explain.basis_kind({"meaningful_basis": "orders needed to reach the target iCPA of 60"}), "target_icpa")
        self.assertEqual(explain.basis_kind({"meaningful_basis": "revenue needed to reach the break-even iROAS of 2"}), "breakeven_iroas")
        self.assertEqual(explain.basis_kind({"meaningful_basis": "the planned minimum detectable lift of 9.4%"}), "planned_mde")
        self.assertIsNone(explain.basis_kind({"meaningful_basis": ""}))

    def test_every_branch_stays_short(self):
        """Each verdict, with and without a target, for orders and for revenue, final and early: at most 25 words a sentence."""
        plan, sales, spend = example("two_vendor")
        base = read(plan, sales, spend)
        seen = set()
        for kpi, key, targets in (("orders", "target_icpa", (None, 30.0, 45.0, 5000.0)), ("revenue", "breakeven_iroas", (None, 0.5, 1.5, 9.0))):
            for target in targets:
                for verdict in ("positive", "negative", "no_detectable_lift", "inconclusive"):
                    for fit_ok in (True, False):
                        for interim in (False, True):
                            r = json.loads(json.dumps(base))
                            r["primary_kpi"], r["interim"] = kpi, interim
                            for cell in r["cells"]:
                                cell["verdict"] = verdict
                                cell["meaningful_basis_kind"] = key if target else "planned_mde"
                                cell["fit_checks"] = [{"kpi": kpi, "ok": fit_ok}]
                            c = with_target(plan, meaningful_effect_basis=key if target else "planned_mde", **{key: target})["commitment"]
                            s = explain.summary(r, c)
                            for a in s["cells"]:
                                short(self, a["headline"], a["detail"], a["action"])
                                seen.add(a["action"])
                            short(self, s["head_to_head"]["headline"], s["head_to_head"]["detail"], s["head_to_head"].get("caveat"), *s["notes"])
        self.assertGreater(len(seen), 12)       # the loop really reached many different answers


class ComparisonAnswers(unittest.TestCase):
    """METHODOLOGY §7.3: every report that compares cells says that they ran in different markets."""

    def test_every_comparison_carries_the_markets_sentence(self):
        for name, compares in (("vendor_split", True), ("null_effect", True), ("national_holdout", False)):
            plan, sales, spend = example(name)
            r = read(plan, sales, spend)
            said = json.dumps(r["summary"])
            self.assertEqual("ran in different markets" in said, compares, name)
            self.assertEqual("ran in different markets" in api.results_html(plan, r), compares, name)
        r["head_to_head"] = [{"kpi": "orders"}, {"kpi": "orders"}]      # three or more cells: no single answer, so a note carries it
        self.assertIn("ran in different markets", " ".join(explain.summary(r, plan["commitment"])["notes"]))

    def test_three_or_more_vendors_get_the_luck_note(self):
        """METHODOLOGY §8: FOSIT does not adjust for the number of cells, so it says what that means."""
        plan, sales, spend = example("vendor_split")
        r = read(plan, sales, spend)
        self.assertNotIn("By luck alone", json.dumps(r["summary"]))           # two vendors: no note
        r["cells"] = r["cells"] + [dict(r["cells"][0], id="cell_3", label="Vendor C")]
        r["head_to_head"] = [{"kpi": "orders"}] * 3
        notes = explain.summary(r, plan["commitment"])["notes"]
        note = next(n for n in notes if "By luck alone" in n)
        self.assertIn("3 vendors", note)
        self.assertIn("up to 15%", note)
        self.assertIn("Each of the 3 comparisons", note)
        short(self, *notes)
        r["interim"] = True                                                    # an early read has no verdicts to warn about
        self.assertNotIn("By luck alone", json.dumps(explain.summary(r, plan["commitment"])["notes"]))

    def test_an_early_read_decides_nothing(self):
        plan, sales, spend = example("vendor_split")
        r = read(plan, sales, spend)
        self.assertEqual(r["summary"]["head_to_head"]["winner"], "Vendor A")
        r["interim"] = True
        s = explain.summary(r, plan["commitment"])
        for a in s["cells"]:
            self.assertTrue(a["action"].startswith("Do not decide yet."), a["action"])
        self.assertIsNone(s["head_to_head"]["winner"])
        self.assertIn("too early to compare", s["head_to_head"]["headline"])

    def test_an_early_read_has_no_verdict(self):
        """METHODOLOGY §8: before the plan's end every cell is inconclusive and no comparison is called; the verdict on the
        days so far stays in the result as `provisional_verdict`, and no screen shows it."""
        plan, sales, spend = example("vendor_split")                    # the cooldown ends 2026-10-11
        final = read(plan, sales, spend)
        self.assertEqual([c["verdict"] for c in final["cells"]], ["positive", "no_detectable_lift"])
        self.assertNotIn("provisional_verdict", final["cells"][0])
        r = read(plan, sales, spend, today="2026-10-01", keep=lambda d: d <= "2026-09-30")
        self.assertTrue(r["interim"])
        self.assertEqual(r["read_on"], "2026-10-01")
        timing = next(c for c in r["checks"] if c["id"] == "timing")
        self.assertEqual((timing["status"], timing["blocking"]), ("warn", True))
        for cell in r["cells"]:
            self.assertEqual(cell["verdict"], "inconclusive")
            self.assertIn("early read", cell["verdict_reason"])
            self.assertIn(cell["provisional_verdict"], ("positive", "negative", "no_detectable_lift", "inconclusive"))
            self.assertTrue(cell["provisional_reason"])
        self.assertEqual(r["cells"][0]["provisional_verdict"], "positive")       # the days so far already show Vendor A's lift
        for h in r["head_to_head"]:
            for m in h["metrics"].values():
                self.assertIsNone(m["distinguishable"])
                self.assertIn("provisional_distinguishable", m)
                self.assertIn("Early read", m["note"])
        for a in r["summary"]["cells"]:
            self.assertEqual(a["verdict"], "inconclusive")
            self.assertIn("too early to tell", a["headline"])
            self.assertTrue(a["action"].startswith("Do not decide yet."), a["action"])
        page = api.results_html(plan, r)
        self.assertNotIn("provisional_verdict", page)
        self.assertIn("too early", page)
        self.assertIn('if (D.interim) return card("Is it worth the money?"', page)      # no "pays off" pill on an early read
        csv = r["csv"]
        self.assertIn("early read: no verdict", csv)
        self.assertNotIn(",positive,", csv)
        self.assertNotIn(",distinguishable,", csv)

    def test_an_early_read_from_an_older_build_shows_no_verdict(self):
        plan, sales, spend = example("vendor_split")
        r = read(plan, sales, spend)
        r["interim"] = True                                             # as an older build wrote it: the full verdict on an early read
        self.assertEqual(r["cells"][0]["verdict"], "positive")
        page = api.results_html(plan, r)
        self.assertIn("This is an early read", page)
        self.assertNotIn(r["cells"][0]["verdict_reason"], page)
        self.assertTrue(any(m["distinguishable"] for h in r["head_to_head"] for m in h["metrics"].values()))    # the old file called it
        payload = explain.results_payload(plan, r)
        for h in payload["head_to_head"]:                               # the page gets no call, and the file is left as it was
            for m in h["metrics"].values():
                self.assertIsNone(m["distinguishable"])
        self.assertTrue(any(m["distinguishable"] for h in r["head_to_head"] for m in h["metrics"].values()))

    def test_an_old_results_file_gets_todays_wording(self):
        plan, sales, spend = example("null_effect")
        r = read(plan, sales, spend)
        r["summary"]["cells"][0]["headline"] = "Vendor A did not cause enough extra sales to pay off."      # as an older build wrote it
        self.assertNotIn("did not cause enough extra sales to pay off", api.results_html(plan, r))


class FadeAssumption(unittest.TestCase):
    """Every crossover result says what it assumes about how fast the ads' effect fades (METHODOLOGY §14.3, §14.5)."""

    @classmethod
    def setUpClass(cls):
        cls.plan, sales, spend = example("crossover_small")
        cls.r = read(cls.plan, sales, spend)

    def test_results_state_the_assumption_in_short_sentences(self):
        notes = " ".join(self.r["summary"]["notes"])
        self.assertIn("fades by half within about 3 days", notes)
        self.assertIn("about 20% too low", notes)
        for s in sentences(notes):
            self.assertLessEqual(len(s.split()), 25, s)

    def test_pages_and_plans_carry_it(self):
        self.assertIn('"fade_half_life":3.0', api.results_html(self.plan, self.r))
        page = api.plan_html(self.plan)
        self.assertIn("fades by half within about 3 days", page)
        self.assertIn("Fade assumption", page)

    def test_a_rule_out_asks_how_long_the_effect_lasts(self):
        r = json.loads(json.dumps(self.r))
        r["cells"][0]["verdict"] = "no_detectable_lift"
        action = explain.summary(r, self.plan["commitment"])["cells"][0]["action"]
        self.assertIn("find out how long its effect lasts", action)

    def test_older_plans_and_other_designs(self):
        self.assertEqual(explain.fade_days({"design": {"type": "crossover", "block_days": 28}}), 7.0)
        self.assertIsNone(explain.fade_days({"design": {"type": "national_holdout"}}))
        self.assertIsNone(explain.fade_note({}))


class Pages(unittest.TestCase):
    def test_every_example_makes_a_plan_page(self):
        for name in ("two_vendor", "national_holdout", "vendor_split", "crossover_small"):
            plan, _, _ = example(name)
            page = api.plan_html(plan, None, "https://example.com/#read", "brief")
            self.assertIn('"kind":"plan"', page)
            self.assertIn(plan["hash"]["value"], page)
            self.assertIn('"level":"brief"', page)
            self.assertNotRegex(page, r"<script[^>]+src=|<link[^>]+href=[\"']?http")   # self-contained, offline

    def test_labels_cannot_break_out_of_the_page(self):
        plan, _, _ = example("crossover_small")
        plan = json.loads(json.dumps(plan))
        plan["commitment"]["test_name"] = "</script><script>alert(1)</script>"
        page = api.plan_html(plan)
        self.assertEqual(page.count("</script>"), 1)
        self.assertIn("&lt;/script&gt;", page.split("</title>")[0])

    def test_results_page_carries_the_answer_and_every_check(self):
        plan, sales, spend = example("crossover_small")
        r = read(plan, sales, spend)
        checks = [{"status": "pass", "title": "Plan match", "detail": "Exactly the plan."}] + r["checks"]
        page = api.results_html(plan, r, None, checks, "full", True)
        self.assertIn('"kind":"results"', page)
        self.assertIn("CTV campaign caused about", page)
        self.assertIn('"title":"Plan match"', page)


if __name__ == "__main__":
    unittest.main()
