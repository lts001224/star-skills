import importlib.util
import json
import runpy
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "skills/star-automation-testing"
api = runpy.run_path(str(ROOT / "scripts/cases.py"))
review = api["review"]


class DesignTests(unittest.TestCase):
    def setUp(self):
        md = (ROOT / "references/test-design/output.md").read_text("utf8")
        self.doc = json.loads(md.split("~~~json")[1].split("~~~")[0])
        self.case = self.doc["cases"][0]

    def test_example_gap(self):
        report = review(self.doc)[0]
        self.assertEqual(report["summary"]["有用例的点"], 1)
        self.assertIn(["缺用例", "R1", "已完成"], report["issues"])
        self.doc.update(rules=[], cases=[], questions=[])
        self.assertEqual(review(self.doc)[0]["issues"][0][0], "未拆规则")

    def test_valid(self):
        self.doc["rules"][0]["points"].pop()
        del self.doc["questions"]
        self.assertEqual(review(self.doc)[0]["issues"], [])

    def test_invalid(self):
        for field, value in (
            ("priority", "P5"),
            ("rule", "R2"),
            ("point", "其他"),
            ("steps", " "),
        ):
            bad = deepcopy(self.doc)
            bad["cases"][0][field] = value
            with self.assertRaises(ValueError):
                review(bad)
        self.doc["cases"].append(self.case)
        with self.assertRaises(ValueError):
            review(self.doc)

    def test_duplicate_and_conflict(self):
        self.doc["cases"].append(dict(self.case, id="C2"))
        self.assertIn(["疑似重复", "C2", "C1"], review(self.doc)[0]["issues"])
        self.case["expected"] = "成功"
        kinds = [i[0] for i in review(self.doc)[0]["issues"]]
        self.assertIn("预期需细化", kinds)
        self.assertIn("预期可能冲突", kinds)

    @unittest.skipUnless(
        importlib.util.find_spec("openpyxl"), "optional Excel dependency"
    )
    def test_excel(self):
        import openpyxl

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "手工.xlsx"
            self.case["data"] = "=1+1"
            api["export"](path, *review(self.doc))
            book = openpyxl.load_workbook(path)
            self.assertEqual(book["手工用例"]["H2"].data_type, "s")
            self.assertEqual(book["手工用例"]["M2"].value, "未执行")
            self.assertEqual(book["追溯矩阵"]["E3"].value, "缺用例")
            book.close()
            with self.assertRaises(FileExistsError):
                api["export"](path, *review(self.doc))
