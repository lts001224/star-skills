"""Business evidence and selection safeguards, without a running application."""

import runpy
import unittest
from pathlib import Path

q = runpy.run_path(
    str(
        Path(__file__).resolve().parents[1]
        / "skills/star-automation-testing/scripts/quality.py"
    )
)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        node = "test_quantity.py::test_limit"
        self.rule = {
            "id": "R",
            "priority": "P0",
            "issues": [],
            "tests": [node],
            "selected": [node],
            "checks": [
                {
                    "kind": "边界",
                    "id": "zero",
                    "node": node,
                    "parameter": "0",
                    "expect": "disabled",
                }
            ],
            "basis": "confirmed",
            "reference": "spec 1",
        }
        self.report = {
            "rules": [self.rule],
            "unmapped": [],
            "review": [],
            "result": {"status": "passed"},
            "observed": {node: [{"name": "test_limit[0]", "status": "passed"}]},
        }
        self.case = self.report["observed"][node][0]

    def test_exact(self):
        self.assertEqual(q["assess"](self.report)["metrics"]["P0"], [1, 1])

    def test_wrong_parameter(self):
        self.case["name"] = "test_limit[2]"
        result = q["assess"](self.report)
        self.assertEqual(result["verdict"], "阻塞")
        self.assertEqual(result["metrics"]["P0"], [0, 1])

    def test_skipped(self):
        self.case["status"] = "skipped"
        self.assertEqual(q["assess"](self.report)["verdict"], "阻塞")

    def test_unresolved_defect(self):
        self.rule["defects"] = [{"id": "D1", "state": "open"}]
        self.assertEqual(q["assess"](self.report)["verdict"], "阻塞")

    def test_inferred(self):
        self.rule.pop("reference")
        self.assertEqual(q["assess"](self.report)["verdict"], "需评审")

    def test_plan_without_evidence(self):
        self.report.pop("result")
        self.assertEqual(q["assess"](self.report)["metrics"]["P0"], [0, 1])

    def test_dependency_cycle(self):
        rules = [
            {"id": "A", "files": ["a"], "depends_on": ["C"]},
            {"id": "B", "files": ["b"], "depends_on": ["A"]},
            {"id": "C", "files": ["c"], "depends_on": ["B"]},
            {"id": "D", "files": ["d"]},
        ]
        self.assertEqual(q["scope"](rules, {"a"}), {"A": [], "B": ["A"], "C": ["B"]})
        with self.assertRaises(ValueError):
            q["scope"](rules[:2], {"a"})

    def test_knowledge_delta(self):
        prev = {"source": "s", "project": "p", "rules": [{"id": "B"}]}
        current = {**prev, "rules": [self.rule]}
        self.assertEqual(q["knowledge"](current, prev)["removed"], ["B"])
        with self.assertRaises(ValueError):
            q["knowledge"](current, {**prev, "source": "other"})

    def test_bounds(self):
        self.rule["design_spec"] = {"integer": {"amount": [1, 5]}}
        self.assertEqual(len(q["designs"](self.rule)), 7)
        self.assertEqual(q["assess"](self.report)["metrics"]["全部场景"], [1, 1])
