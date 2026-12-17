"""Evidence grades (METHODOLOGY.md §19): firm, a direction only, or only noise. The grade never says more than the
range and the plan allow."""
import unittest

from tests import _util  # noqa: F401
from fosit import evidence


class Grade(unittest.TestCase):
    def test_a_firm_verdict_with_a_locked_plan_is_firm(self):
        for verdict, lean in (("positive", "up"), ("negative", "down"), ("no_detectable_lift", None)):
            ev = evidence.grade(verdict, (5, 50) if lean == "up" else (-50, -5) if lean == "down" else (-10, 10))
            self.assertEqual((ev["grade"], ev["lean"], ev["capped"]), ("firm", lean, False), verdict)
            self.assertEqual(evidence.label(ev), "Firm")

    def test_an_inconclusive_result_points_only_if_the_80_percent_range_is_on_one_side(self):
        self.assertEqual(evidence.grade("inconclusive", (1, 90))["grade"], "directional")
        self.assertEqual(evidence.grade("inconclusive", (1, 90))["lean"], "up")
        self.assertEqual(evidence.grade("inconclusive", (-90, -1))["lean"], "down")
        noise = evidence.grade("inconclusive", (-5, 90))
        self.assertEqual((noise["grade"], noise["lean"]), ("none", None))
        self.assertEqual(evidence.label(noise), "Only noise")
        self.assertEqual(evidence.grade("inconclusive", (0, 90))["grade"], "none")        # zero at the edge is not a direction

    def test_an_early_read_or_a_failed_check_gives_no_direction(self):
        """A look before the end finds a lean by chance more often, and a range from a bad twin means nothing."""
        self.assertEqual(evidence.grade("inconclusive", (1, 90), interim=True)["grade"], "none")
        self.assertEqual(evidence.grade("positive", (1, 90), usable=False)["grade"], "none")

    def test_a_ceiling_turns_a_firm_result_into_a_direction_and_keeps_its_side(self):
        ev = evidence.grade("positive", (5, 50), ceiling_reasons=["no plan was locked."])
        self.assertEqual((ev["grade"], ev["lean"], ev["capped"]), ("directional", "up", True))
        self.assertEqual(evidence.label(ev), "Direction only")
        # "an effect of a useful size is ruled out" is a claim only a locked plan can make: with a ceiling it is noise
        self.assertEqual(evidence.grade("no_detectable_lift", (-10, 10), ceiling_reasons=["x"])["grade"], "none")
        capped = evidence.cap(evidence.grade("negative", (-50, -5)), "the plan does not match.")
        self.assertEqual((capped["grade"], capped["capped"], capped["lean"]), ("directional", True, "down"))
        self.assertEqual(evidence.cap(evidence.grade("inconclusive", (-5, 9)), "x")["grade"], "none")

    def test_the_level_is_fixed_and_its_error_rate_is_stated(self):
        self.assertEqual(evidence.DIRECTIONAL_LEVEL, 0.80)
        self.assertEqual(evidence.chance(), "1 time in 10")


class Sentence(unittest.TestCase):
    def test_a_direction_always_says_that_it_is_not_proof(self):
        plain = evidence.sentence(evidence.grade("inconclusive", (1, 90)), "extra sales", "fewer sales")
        capped = evidence.sentence(evidence.grade("positive", (1, 90), ceiling_reasons=["no plan was locked before the test."]),
                                   "extra sales", "fewer sales")
        for s in (plain, capped):
            self.assertIn("not proof", s)
            self.assertIn("extra sales", s)
            self.assertIn("Do not show it as proof", s)
        self.assertIn("1 time in 10", plain)
        self.assertIn("no plan was locked before the test", capped)

    def test_noise_is_never_given_a_direction(self):
        s = evidence.sentence(evidence.grade("inconclusive", (-5, 90)), "extra sales", "fewer sales")
        self.assertIn("no direction", s)
        self.assertNotIn("extra sales", s)


if __name__ == "__main__":
    unittest.main()


class NoGrade(unittest.TestCase):
    def test_an_early_read_says_too_early_and_not_noise(self):
        ev = evidence.grade("inconclusive", (5, 50), interim=True)
        self.assertEqual((ev["grade"], ev["why_none"], evidence.label(ev)), ("none", "early", "Too early to tell"))
        self.assertNotIn("includes zero", evidence.sentence(ev))

    def test_a_failed_check_says_no_result(self):
        ev = evidence.grade("inconclusive", (5, 50), usable=False)
        self.assertEqual((ev["why_none"], evidence.label(ev)), ("unusable", "No result"))
        self.assertNotIn("includes zero", evidence.sentence(ev))

    def test_a_late_ceiling_reads_the_80_percent_range(self):
        firm = evidence.grade("no_detectable_lift", (2, 40))
        self.assertEqual(firm["grade"], "firm")
        capped = evidence.cap(firm, "the plan changed.")
        self.assertEqual((capped["grade"], capped["lean"], evidence.label(capped)), ("directional", "up", "Direction only"))
        noise = evidence.cap(evidence.grade("no_detectable_lift", (-5, 40)), "the plan changed.")
        self.assertEqual((noise["grade"], evidence.label(noise)), ("none", "Only noise"))
