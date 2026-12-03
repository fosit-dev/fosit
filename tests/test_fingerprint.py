"""The engine has one fingerprint: the web app and the skill must compute the same value for the same code.

docs/REVIEW.md tells a reviewer to compare the fingerprint in a plan or a report with the one a site publishes in
fosit-core.json. From 2026-11-15 to 2026-12-03 the skill left the report page template out of its recipe, so a plan
locked with the skill carried a different value from the site's for the same engine.
"""
import importlib.util
import os
import tempfile
import unittest

from tests import _util  # noqa: F401

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(name, *path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class OneFingerprint(unittest.TestCase):
    def test_the_skill_and_the_site_agree(self):
        site = load("build_core_bundle", "web", "scripts", "build_core_bundle.py")
        skill = load("fosit_cli", "skill", "fosit", "scripts", "fosit_cli.py")
        with tempfile.TemporaryDirectory() as tmp:
            digest, listed = site.write_bundle(os.path.join(tmp, "fosit-core.zip"))
        self.assertIn("fosit/templates/page.html", listed)       # the report page is part of what the fingerprint covers
        self.assertEqual(skill.core_sha256(), digest)

    def test_every_file_of_the_engine_is_in_the_fingerprint(self):
        """A new kind of file under core/fosit must be added to both recipes, or left out of the engine on purpose."""
        site = load("build_core_bundle", "web", "scripts", "build_core_bundle.py")
        listed = {arc for _, arc in site.files()}
        on_disk = set()
        for root, dirs, names in os.walk(os.path.join(ROOT, "core", "fosit")):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in names:
                on_disk.add(os.path.relpath(os.path.join(root, name), os.path.join(ROOT, "core")).replace(os.sep, "/"))
        self.assertEqual(on_disk - listed, set())


if __name__ == "__main__":
    unittest.main()
