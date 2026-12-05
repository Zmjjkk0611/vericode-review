#!/usr/bin/env python3
"""闸门测试：证伪 → 修复 → 复验 → PASS/BLOCK。"""
from __future__ import annotations

import contextlib
import importlib.util
import sys
import io
import json
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
_spec = importlib.util.spec_from_file_location("vericode_gate", SCRIPTS / "gate.py")
gate = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = gate
_spec.loader.exec_module(gate)


def run_cli(args: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = gate.main(args)
    return code, out.getvalue(), err.getvalue()


class GateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, name: str, content: str) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_clean_code_passes(self):
        path = self.write("ok.py", "import json\njson.dumps({})\n")
        code, out, _ = run_cli([str(path)])
        self.assertEqual(code, 0)
        self.assertIn("PASS", out)

    def test_fatal_blocks(self):
        path = self.write("bad.py", "from json import nope\n")
        code, out, _ = run_cli([str(path)])
        self.assertEqual(code, 1)
        self.assertIn("BLOCK", out)

    def test_fixable_code_is_repaired_then_passes(self):
        path = self.write("fix.py", "from collections import Mapping\nMapping()\n")
        code, out, _ = run_cli([str(path), "--fix", "--write"])
        self.assertEqual(code, 0)
        self.assertIn("PASS", out)
        self.assertIn("collections.abc", path.read_text(encoding="utf-8"))

    def test_dry_run_leaves_file_unchanged(self):
        source = "from collections import Mapping\n"
        path = self.write("fix.py", source)
        code, out, _ = run_cli([str(path), "--fix"])
        self.assertEqual(code, 1)
        self.assertIn("可自动修复", out)
        self.assertEqual(path.read_text(encoding="utf-8"), source)

    def test_warning_does_not_block_by_default(self):
        path = self.write("warn.py", "import ai_magic_utils\n")
        code, _, _ = run_cli([str(path)])
        self.assertEqual(code, 0)

    def test_fail_on_warning_blocks(self):
        path = self.write("warn.py", "import ai_magic_utils\n")
        code, out, _ = run_cli([str(path), "--fail-on", "warning"])
        self.assertEqual(code, 1)
        self.assertIn("BLOCK", out)

    def test_json_output(self):
        path = self.write("bad.py", "from json import nope\n")
        code, out, _ = run_cli([str(path), "--json"])
        payload = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(payload["verdict"], "block")
        self.assertEqual(payload["before"]["fatal"], 1)
        self.assertIn("after", payload)
        self.assertEqual(payload["files"], 1)

    def test_missing_target(self):
        code, _, err = run_cli([str(self.root / "nope.py")])
        self.assertEqual(code, 2)
        self.assertIn("路径不存在", err)

    def test_directory_target(self):
        self.write("pkg/a.py", "from json import nope\n")
        self.write("pkg/b.py", "import json\n")
        code, out, _ = run_cli([str(self.root / "pkg")])
        self.assertEqual(code, 1)
        self.assertIn("文件: 2", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
