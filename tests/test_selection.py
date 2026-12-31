"""Offline scope checks. No project imports or service startup."""

import re
import runpy
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills/star-automation-testing"
select_args = runpy.run_path(str(SKILL / "scripts/star.py"))["select_args"]


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.profiles = {m: ["-m", m] for m in ("api", "ui", "e2e", "smoke")}

    def test_narrow(self):
        for group, layer, expected in (
            ("smoke", "api", "smoke and api and not ui"),
            ("smoke", "ui", "smoke and ui"),
            ("smoke", "e2e", "smoke and e2e"),
            ("e2e", "api", "e2e and api and not ui"),
            ("e2e", "ui", "e2e and ui"),
        ):
            with self.subTest(group=group, layer=layer):
                self.assertEqual(select_args(self.profiles, group, layer), ["-m", expected])
                self.assertEqual(self.profiles[group], ["-m", group])

    def test_custom_profile_preserved_without_layer(self):
        args = ["-q", "-m", "smoke and fast"]
        self.assertEqual(select_args({"smoke": args}, "smoke", None), args)

    def test_reject_ambiguous_filters(self):
        for key in ("smoke", "api"):
            for args in ([], ["-m", "api or ui"], ["-m", key, "-m", "slow"]):
                with self.assertRaises(ValueError):
                    select_args({**self.profiles, key: args}, "smoke", "api")
            with self.assertRaises(ValueError):
                select_args({key: self.profiles[key]}, "smoke", "api")
        with self.assertRaises(ValueError):
            select_args({**self.profiles, "full": ["-q"]}, "full", "api")

    def test_scenario_links(self):
        links = re.findall(r"\((scenarios/[^)]+\.md)\)", (SKILL / "SKILL.md").read_text("utf8"))
        self.assertEqual(len(set(links)), 8)
        for link in links:
            self.assertIn("$star-automation-testing", (SKILL / link).read_text("utf8"))


if __name__ == "__main__":
    unittest.main()
