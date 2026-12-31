"""Offline project cache and trace lifecycle."""

import runpy
import subprocess
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1] / "skills/star-automation-testing"
api = runpy.run_path(str(SKILL / "scripts/project.py"))
run = api["run"]


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / "app"
        self.src.mkdir()
        self.args = Namespace(
            root=self.root,
            repo=self.src,
            module=None,
            action="init",
            id=None,
            report=None,
            token=None,
        )
        self.rules = []
        for x in ["a", "b", "c"]:
            (self.src / x).write_text(x)
            self.rules.append(
                {
                    "id": x + "-1",
                    "files": [x],
                    "tests": [],
                    "depends_on": ["a-1"] if x == "b" else [],
                }
            )
        self.save_rules()
        self.script = self.root / "test_a.py"
        self.script.write_text("def test_a(): pass")
        run(self.args)
        self.config = self.root / ".star/project.json"
        self.doc = api["read"](self.config)
        self.doc["modules"]["b"].update(
            cases="design.json",
            links={
                "C1": {
                    "impact": "b-1",
                    "tests": ["test_a.py::test_a"],
                    "scope": "partial",
                }
            },
        )
        api["write"](self.config, self.doc)
        md = (SKILL / "references/test-design/output.md").read_text("utf8")
        self.design = self.root / "design.json"
        self.design.write_text(md.split("~~~json")[1].split("~~~")[0], encoding="utf8")

    def save_rules(self):
        api["write"](self.root / "impact-rules.json", {"rules": self.rules})

    def call(self, action="context", module="b"):
        self.args.action = action
        self.args.module = module
        return run(self.args)

    def approve(self):
        ctx, code = self.call()
        self.assertEqual(code, 1)
        self.args.token = ctx["review_token"]
        self.assertEqual(self.call("accept")[1], 0)

    def test_reuse_and_scope(self):
        self.approve()
        (self.src / "c").unlink()
        with patch.dict(run.__globals__, {"review": None}):
            ctx, status = self.call("trace")
        self.assertEqual(status, 0)
        self.assertEqual(set(ctx["modules"]), {"a", "b"})
        self.assertEqual(ctx["trace"][0]["outside_plan"], ["test_a.py::test_a"])
        self.args.id = "test_a.py::test_a"
        self.assertEqual(self.call("trace")[0]["trace"][0]["case"], "C1")

    def test_dependency_and_review_race(self):
        self.approve()
        (self.src / "a").write_text("changed")
        ctx, _ = self.call()
        self.assertEqual(ctx["modules"]["b"]["state"], "stale")
        self.args.token = ctx["review_token"]
        self.script.write_text("def test_a(): return True")
        with self.assertRaises(ValueError):
            self.call("accept")
        self.assertEqual(self.call()[1], 1)

    def test_missing_node(self):
        self.approve()
        self.script.write_text("def test_other(): pass")
        with self.assertRaisesRegex(ValueError, "Missing test"):
            self.call()

    def test_design_edits(self):
        self.approve()
        data = api["read"](self.design)
        data["requirements"][0]["text"] = "updated"
        api["write"](self.design, data)
        self.assertEqual(self.call()[0]["modules"]["b"]["changed"], ["b/design"])
        data["cases"].clear()
        api["write"](self.design, data)
        with self.assertRaisesRegex(ValueError, "Orphan links"):
            self.call()

    def test_unmapped_and_escape(self):
        self.doc["modules"]["b"]["qa"] = ["../external"]
        api["write"](self.config, self.doc)
        with self.assertRaisesRegex(ValueError, "Outside root"):
            self.call()
        self.rules.append({"id": "d", "files": [], "tests": []})
        self.save_rules()
        with self.assertRaisesRegex(ValueError, "Assign new"):
            self.call()

    def test_git_changes(self):
        def git(*args):
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(self.src),
                    "-c",
                    "user.name=QA",
                    "-c",
                    "user.email=qa@example.invalid",
                    *args,
                ],
                capture_output=True,
                check=True,
            )

        git("init")
        git("add", ".")
        git("commit", "-m", "baseline")
        self.approve()
        (self.src / "c").write_text("unrelated")
        self.assertEqual(self.call()[1], 0)
        (self.src / "new").write_text("review")
        self.assertEqual(self.call()[0]["modules"]["b"]["unregistered"], ["new"])
        git("add", "new")
        git("commit", "-m", "new")
        self.assertEqual(self.call()[1], 1)

    def test_init_never_clobbers(self):
        with self.assertRaises(ValueError):
            self.call("init")
        self.assertEqual(api["read"](self.config), self.doc)
