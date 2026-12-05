#!/usr/bin/env python3
"""diff 模式测试：只报改动行上的问题。"""
from __future__ import annotations

import contextlib
import importlib.util
import sys
import io
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
_spec = importlib.util.spec_from_file_location(
    "hallucination_check_diff", SCRIPTS / "hallucination_check.py"
)
hc = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = hc
_spec.loader.exec_module(hc)


def run_cli(args: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        code = hc.main(args)
    return code, buf.getvalue()


DIFF = """diff --git a/app.py b/app.py
index 1111111..2222222 100644
--- a/app.py
+++ b/app.py
@@ -1,2 +1,6 @@
 import json
+from json import dumps_string
+import os
 context
@@ -10,0 +15,2 @@ def f():
+os.path_join("a", "b")
+x = 1
diff --git a/gone.py b/gone.py
deleted file mode 100644
--- a/gone.py
+++ /dev/null
@@ -1,3 +0,0 @@
-import ai_magic_utils
"""


class DiffParserTests(unittest.TestCase):
    def test_extracts_changed_ranges(self):
        ranges = hc.parse_unified_diff(DIFF)
        self.assertEqual(ranges["app.py"], [(1, 6), (15, 16)])

    def test_deleted_file_is_ignored(self):
        self.assertNotIn("gone.py", hc.parse_unified_diff(DIFF))

    def test_empty_diff(self):
        self.assertEqual(hc.parse_unified_diff(""), {})


class DiffFilterTests(unittest.TestCase):
    def test_keeps_only_changed_lines(self):
        root = Path.cwd()
        inside = hc.Finding(hc.FATAL, "app.py", 15, "H003", "x")
        outside = hc.Finding(hc.FATAL, "app.py", 3, "H002", "y")
        results = {Path("app.py"): [inside, outside]}
        filtered = hc.filter_to_diff(results, {"app.py": [(15, 16)]}, root)
        self.assertEqual([f.line for f in filtered[Path("app.py")]], [15])

    def test_untouched_file_is_dropped(self):
        results = {Path("other.py"): [hc.Finding(hc.FATAL, "other.py", 1, "H001", "z")]}
        filtered = hc.filter_to_diff(results, {"app.py": [(1, 2)]}, Path.cwd())
        self.assertEqual(filtered[Path("other.py")], [])

    def test_notebook_keeps_all_findings(self):
        findings = [hc.Finding(hc.FATAL, "nb.ipynb", 2, "H003", "a")]
        filtered = hc.filter_to_diff({Path("nb.ipynb"): findings}, {"nb.ipynb": [(1, 1)]}, Path.cwd())
        self.assertEqual(len(filtered[Path("nb.ipynb")]), 1)


class DiffCliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "app.py").write_text(
            "import ai_magic_utils\n" "x = 1\n" "from json import dumps_string\n",
            encoding="utf-8",
        )
        self.diff = self.root / "changes.diff"
        self.diff.write_text(
            "--- a/app.py\n+++ b/app.py\n@@ -2,0 +3,1 @@\n+from json import dumps_string\n",
            encoding="utf-8",
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_only_changed_line_is_reported(self):
        code, out = run_cli(
            [str(self.root / "app.py"), "--diff-file", str(self.diff), "--fail-on", "none"]
        )
        self.assertEqual(code, 0)
        self.assertIn("dumps_string", out)
        self.assertNotIn("ai_magic_utils", out)

    def test_full_scan_reports_both(self):
        _, out = run_cli([str(self.root / "app.py"), "--fail-on", "none"])
        self.assertIn("dumps_string", out)
        self.assertIn("ai_magic_utils", out)

    def test_missing_diff_file_returns_two(self):
        code, _ = run_cli([str(self.root / "app.py"), "--diff-file", str(self.root / "nope.diff")])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
