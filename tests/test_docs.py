"""The status every reader sees is the same everywhere, and the crossover's planning half-life is one rule in the app, the
skill's CLI and the validation study (docs/REVIEW.md; METHODOLOGY.md §14.4)."""
import os
import re
import sys
import unittest

from tests import _util  # noqa: F401

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def text(rel: str) -> str:
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class Status(unittest.TestCase):
    def test_every_entry_point_says_pre_release_and_one_review(self):
        """One review (December 2026, docs/REVIEW.md). Every entry point says the same, and none says more than that."""
        entry_points = ("README.md", "docs/METHODOLOGY.md", "docs/SCHEMA.md", "docs/PREREGISTRATION.md")
        for rel in entry_points:
            head = text(rel)[:4000]
            self.assertIn("pre-release", head, rel)
            self.assertIn("one independent review so far", head.lower(), rel)
            self.assertNotIn("not yet implemented", text(rel), rel)
        review = text("docs/REVIEW.md")
        self.assertIn("one independent review has been completed", review.lower())
        self.assertEqual(len(re.findall(r"(?m)^### \d+\. ", review)), 1)          # the reviews the page lists
        self.assertIn("one independent review so far", text("web/src/components/VersionNote.tsx"))
        self.assertIn('"Review status (1 independent review)"', text("web/src/config.ts"))
        for rel in entry_points + ("docs/REVIEW.md", "docs/UX_FLOW.md", "web/src/components/VersionNote.tsx", "web/src/config.ts"):
            self.assertNotIn("not yet independently reviewed", text(rel), rel)
            self.assertNotIn("none yet", text(rel), rel)

    def test_the_status_does_not_claim_more_than_the_review_covered(self):
        """The review used synthetic data, and nobody outside has read the changes made after it."""
        review = text("docs/REVIEW.md")
        self.assertIn("not a validation on real campaign data", review)
        self.assertIn("have not been reviewed again", review)
        for rel in ("README.md", "docs/METHODOLOGY.md"):
            self.assertIn("have not been reviewed again", text(rel)[:4000], rel)
        for rel in ("README.md", "docs/METHODOLOGY.md", "docs/REVIEW.md", "docs/SCHEMA.md", "docs/PREREGISTRATION.md",
                    "web/src/components/VersionNote.tsx", "web/src/config.ts"):
            self.assertNotIn("independently validated", text(rel).lower(), rel)

    def test_geolift_is_called_a_cross_check_of_geo_cells_only(self):
        self.assertNotIn("Validated against Meta's GeoLift", text("README.md"))
        self.assertIn("geo-cells estimator", text("README.md"))


class PlanningHalfLife(unittest.TestCase):
    def test_one_rule_in_the_app_the_cli_and_the_study(self):
        sys.path.insert(0, os.path.join(ROOT, "validation"))
        import crossover_study
        web = {(int(b), float(h)) for b, h in re.findall(r"blockDays: (\d+), washoutDays: \d+, halfLife: (\d+)", text("web/src/plan/state.ts"))}
        self.assertEqual(web, set(crossover_study.APP_PLANNING_HALF_LIFE.items()))
        cli = text("skill/fosit/scripts/fosit_cli.py")
        self.assertIn('block = 28 if a.lingering == "long" else 14', cli)
        self.assertIn('"half_life": 7 if a.lingering == "long" else 3', cli)


if __name__ == "__main__":
    unittest.main()
