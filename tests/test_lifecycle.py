import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills/star-automation-testing"


class MemoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "qa"
        self.cfg = self.root / ".star/project.json"

    def call(self, *args, code=0, script="lifecycle"):
        result = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-I",
                "-B",
                SKILL / "scripts" / (script + ".py"),
                "--root",
                self.root,
                *args,
            ],
            check=False,
            capture_output=True,
            encoding="utf8",
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return json.loads(result.stdout) if code == 0 else result.stderr

    def start(self):
        self.assertEqual(
            self.call("--intent", "long", "--module", "pay")["mode"], "created"
        )
        md = (SKILL / "references/test-design/output.md").read_text("utf8")
        (self.root / "cases.json").write_text(
            md.split("~~~json")[1].split("~~~")[0], encoding="utf8"
        )
        (self.root / "req.md").write_text("1")
        result = self.call(
            "--record",
            "--cases",
            "cases.json",
            "--document",
            "req.md",
            "--summary",
            "pay",
        )
        self.call(
            "accept",
            "--module",
            "pay",
            "--token",
            result["review_token"],
            script="project",
        )

    def test_ask_then_temporary_no_files(self):
        self.assertEqual(self.call(), {"mode": "ask"})
        self.assertEqual(self.call("--intent", "temporary"), {"mode": "temporary"})
        self.assertFalse(self.root.exists())

    def test_existing_temporary_skips_index(self):
        self.cfg.parent.mkdir(parents=True)
        self.cfg.write_text("invalid")
        self.assertEqual(
            self.call("--intent", "temporary", "--record", "--summary", "x")["mode"],
            "temporary",
        )
        self.assertEqual(self.cfg.read_text(), "invalid")
        self.call("--intent", "long", code=2)

    def test_resume_and_detect(self):
        self.start()
        self.assertEqual(self.call()["mode"], "reuse")
        (self.root / "req.md").write_text("2")
        self.assertEqual(self.call()["review"], ["pay"])

    def test_incremental_merge(self):
        self.start()
        old = (self.root / "cases.json").read_bytes()
        (self.root / "patch.json").write_text(
            '{"cases":[{"id":"C1","note":"updated"}]}'
        )
        args = ["--record", "--delta", "patch.json", "--cases", "next/cases.json"]
        result = self.call(*args)
        self.assertEqual(result["mode"], "update")
        merged = json.loads((self.root / "next/cases.json").read_text("utf8"))
        self.assertEqual(merged["cases"][0]["note"], "updated")
        self.assertEqual(merged["rules"], json.loads(old)["rules"])
        self.assertEqual((self.root / "cases.json").read_bytes(), old)
        self.call(*args, code=2)

    def test_partial_and_invalid(self):
        self.start()
        before = self.cfg.read_bytes()
        (self.root / "bad.json").write_text('{"cases":[{"id":"C1","rule":"unknown"}]}')
        self.call(
            "--record", "--delta", "bad.json", "--cases", "bad-output.json", code=2
        )
        self.assertFalse((self.root / "bad-output.json").exists())
        self.call("--record", "--document", "../elsewhere", code=2)
        self.assertEqual(before, self.cfg.read_bytes())

    def test_select_and_limit(self):
        self.start()
        self.call(
            "--record",
            "--module",
            "order",
            "--summary",
            "orders",
            "--document",
            "req.md",
        )
        self.assertEqual(self.call()["mode"], "select")
        self.assertEqual(self.call("--module", "pay")["mode"], "reuse")
        self.assertEqual(list(self.call("--module", "order")["modules"]), ["order"])
