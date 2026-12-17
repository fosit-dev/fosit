"""The interview (METHODOLOGY.md §18): fixed questions, fixed rules, and an honest answer when no test fits."""
import itertools
import unittest

from tests import _util  # noqa: F401
from fosit import api, explore

BASE = {"decision": "prove", "size": "l", "footprint": "national", "ads_now": "off"}


def best(**answers):
    r = explore.recommend({**BASE, **answers})
    return r["recommended"]["design"] if r["recommended"] else None


class Questions(unittest.TestCase):
    def test_the_interview_is_short_and_every_question_has_fixed_answers(self):
        qs = api.explore_questions()
        self.assertLessEqual(len(qs), 12)
        self.assertEqual(tuple(q["id"] for q in qs[:4]), explore.FIRST_ROUND)
        for q in qs:
            self.assertTrue(2 <= len(q["options"]) <= 7, q["id"])
            self.assertTrue(q["ask"].endswith("?") or q["multi"], q["ask"])
        ids = {q["id"] for q in qs}
        # the three things the interview must learn besides the facts: the size, what leadership thinks, what the person thinks
        self.assertTrue({"size", "leadership", "own_view"} <= ids)

    def test_every_design_in_the_catalog_names_how_to_start_it(self):
        for key, d in explore.DESIGNS.items():
            self.assertTrue(d["name"] and d["how"] and d["run"], key)
            self.assertIn(key, explore.ANSWERS)

    def test_an_unknown_answer_is_an_error_not_a_guess(self):
        with self.assertRaises(ValueError):
            explore.recommend({"decision": "win"})
        self.assertEqual(explore.recommend({"decision": "prove", "colour": "blue"})["unknown_answers"], ["colour"])


class Rules(unittest.TestCase):
    def test_the_first_round_is_enough_for_a_recommendation(self):
        r = explore.recommend(BASE)
        self.assertTrue(r["ready"])
        self.assertEqual(r["recommended"]["design"], "geo_cells")
        self.assertEqual(r["recommended"]["expect"], "firm")
        self.assertFalse(explore.recommend({"decision": "prove"})["ready"])

    def test_each_decision_gets_a_test_that_answers_it(self):
        self.assertEqual(best(decision="compare", ads_now="on_everywhere"), "vendor_split")
        self.assertEqual(best(decision="scale", ads_now="on_everywhere", risk="none_off"), "geo_heavy_up")
        self.assertIn(best(decision="cut", ads_now="on_everywhere"), ("national_holdout", "geo_cut"))
        self.assertEqual(best(decision="change", ads_now="on_everywhere"), "geo_change")
        self.assertEqual(best(decision="audience", ads_now="on_everywhere", vendor_can=["households", "ghost"]), "ghost_bidding")
        self.assertEqual(best(decision="past", ads_now="on_some"), "retro")
        for decision in ("prove", "compare", "scale", "cut", "change", "audience"):
            r = explore.recommend({**BASE, "decision": decision, "ads_now": "on_everywhere"})
            if r["recommended"]:
                self.assertTrue(r["recommended"]["answers_decision"], decision)

    def test_a_small_business_gets_the_test_built_for_it(self):
        self.assertEqual(best(size="s"), "crossover")
        self.assertEqual(best(size="s", footprint="local", vendor_can=["households"]), "household_holdout")

    def test_one_market_cannot_use_a_test_with_markets(self):
        r = explore.recommend({**BASE, "footprint": "local"})
        self.assertEqual(r["recommended"]["family"], "household")
        geo = [x for x in r["ruled_out"] if x["family"] == "geo"]
        self.assertTrue(geo)
        self.assertTrue(all(x["blocked"] for x in r["ruled_out"]))

    def test_a_look_back_is_a_direction_at_most_and_is_never_first_when_proof_is_needed(self):
        r = explore.recommend({**BASE, "decision": "past", "ads_now": "on_some", "proof": "audit"})
        self.assertEqual(r["recommended"]["design"], "retro")
        self.assertEqual(r["recommended"]["expect"], "directional")
        self.assertEqual(r["brief"]["need"], "firm")
        self.assertIn("direction", r["gap"])

    def test_a_campaign_that_ran_everywhere_cannot_be_measured_and_fosit_says_so(self):
        r = explore.recommend({**BASE, "decision": "past", "ads_now": "on_everywhere"})
        self.assertIsNone(r["recommended"])
        self.assertIn("cannot measure a campaign that ran in every market", r["nothing_fits"])
        # a campaign that stopped may have run in some markets only: the look back is offered with its condition first
        ended = explore.recommend({**BASE, "decision": "past", "ads_now": "ended"})["recommended"]
        self.assertEqual(ended["design"], "retro")
        self.assertTrue(any("some markets and not in others" in x for x in ended["first"]))

    def test_nothing_is_recommended_that_is_blocked(self):
        """Every combination of the first-round answers: the recommendation is never a blocked test, and when there is
        none the person gets a reason."""
        ids = {q["id"]: [o["id"] for o in q["options"]] for q in explore.QUESTIONS}
        for combo in itertools.product(*(ids[q] for q in explore.FIRST_ROUND)):
            r = explore.recommend(dict(zip(explore.FIRST_ROUND, combo)))
            if r["recommended"]:
                self.assertFalse(r["recommended"]["blocked"], combo)
                self.assertGreater(r["recommended"]["score"], 0, combo)
            else:
                self.assertTrue(r["nothing_fits"], combo)
            for alt in r["alternatives"]:
                self.assertFalse(alt["blocked"], combo)

    def test_the_people_shape_the_advice_not_the_statistics(self):
        doubt = explore.recommend({**BASE, "leadership": "doubts", "proof": "audit"})
        self.assertEqual(doubt["brief"]["need"], "firm")
        self.assertTrue(any("target" in x for x in doubt["brief"]["advice"]))
        easy = explore.recommend({**BASE, "leadership": "believes", "proof": "direction"})
        self.assertEqual(easy["brief"]["need"], "direction")
        believer = explore.recommend({**BASE, "own_view": "works"})
        self.assertTrue(believer["brief"]["advice"])        # a person who is sure is told what would change their mind


if __name__ == "__main__":
    unittest.main()
