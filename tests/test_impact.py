"""Offline safeguards for impact-based selection."""

import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

tool = runpy.run_path(
    str(
        Path(__file__).resolve().parents[1]
        / "skills/star-automation-testing/scripts/impact.py"
    )
)
NODE = "tests/test_sample.py::test_detail"


class ImpactTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.xml = self.root / "junit.xml"
        self.report = {
            "nodes": [NODE],
            "rules": [{"selected": [NODE], "issues": []}],
            "result": {"status": "passed"},
        }

    def record(self, body):
        self.xml.write_text("<testsuite>" + body + "</testsuite>")
        tool["reconcile"](self.report, self.xml)

    def test_skipped_parameter_is_a_gap(self):
        self.record(
            '<testcase classname="tests.test_sample" name="test_detail[1]"/>'
            '<testcase classname="tests.test_sample" name="test_detail[2]"><skipped/></testcase>'
        )
        self.assertTrue(self.report["rules"][0]["issues"])

    def test_absent_node_is_a_gap(self):
        self.record("")
        self.assertTrue(self.report["rules"][0]["issues"])

    def test_unselected_results_rejected(self):
        with self.assertRaises(ValueError):
            self.record('<testcase classname="other" name="test_detail"/>')

    def test_no_options_or_traversal(self):
        for node in ("-m", "../test_detail.py::test_x", "test_x.py::test_x -q"):
            with self.assertRaises(ValueError):
                tool["exists"](self.root, node)

    def test_ast_check_does_not_import(self):
        (self.root / "tests").mkdir()
        (self.root / "tests/test_sample.py").write_text(
            "raise RuntimeError()\ndef test_detail(): pass"
        )
        self.assertTrue(tool["exists"](self.root, NODE))

    def test_review_evidence_position(self):
        review = tool["review_changes"]
        diff = "diff --git a/x.js b/x.js\n+++ b/x.js\n@@ -2 +8,2 @@\n-old\n+next\n+if (status === 401) login()"
        with patch.dict(review.__globals__, git=lambda *args: diff):
            (candidate,) = review(self.root, "a", "b")
            self.assertEqual(candidate["line"], 9)
            self.assertEqual(candidate["file"], "x.js")
