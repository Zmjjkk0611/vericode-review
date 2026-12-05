#!/usr/bin/env python3
"""安全修复器测试：只改确定的部分，其余不动。"""
from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
_spec = importlib.util.spec_from_file_location("vericode_fix", SCRIPTS / "fix.py")
fix = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = fix
_spec.loader.exec_module(fix)

hc = fix.hc


def apply(source: str) -> str:
    """把源码写到临时文件，跑一遍修复，返回修复后的内容。"""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "sample.py"
        path.write_text(source, encoding="utf-8")
        ctx = fix.build_context(path.parent)
        _, edits = fix.plan_file(path, ctx)
        return fix.apply_edits(source, edits)


class CollectionsFixTests(unittest.TestCase):
    def test_from_import_is_rewritten(self):
        fixed = apply("from collections import Mapping\n")
        self.assertEqual(fixed, "from collections.abc import Mapping\n")

    def test_multiple_abc_names_are_rewritten(self):
        fixed = apply("from collections import Mapping, Sequence\n")
        self.assertTrue(fixed.startswith("from collections.abc import"))

    def test_mixed_import_is_left_alone(self):
        source = "from collections import Mapping, OrderedDict\n"
        self.assertEqual(apply(source), source)

    def test_attribute_access_is_rewritten(self):
        fixed = apply("import collections\ncollections.Mapping\n")
        self.assertIn("collections.abc.Mapping", fixed)

    def test_attribute_with_alias_is_rewritten(self):
        fixed = apply("import collections as c\nc.Mapping\n")
        self.assertIn("c.abc.Mapping", fixed)


class NumpyFixTests(unittest.TestCase):
    def test_attribute_rename(self):
        fixed = apply("import numpy as np\nnp.float_\n")
        self.assertIn("np.float64", fixed)

    def test_attribute_rename_with_full_module_name(self):
        fixed = apply("import numpy\nnumpy.NaN\n")
        self.assertIn("numpy.nan", fixed)

    def test_from_import_rename_keeps_alias(self):
        fixed = apply("from numpy import float_ as f\n")
        self.assertIn("from numpy import float64 as f", fixed)

    def test_expression_replacement_is_not_applied(self):
        # pandas.DataFrame.append 的替代是表达式，不能机械替换
        source = "import pandas as pd\npd.DataFrame.append\n"
        self.assertEqual(apply(source), source)


class KeywordFixTests(unittest.TestCase):
    def test_near_miss_keyword_is_renamed(self):
        fixed = apply("import re\nre.match(patern='x', string='y')\n")
        self.assertIn("pattern=", fixed)

    def test_keyword_without_close_match_is_left_alone(self):
        source = "import re\nre.match(xyzzy='x', string='y')\n"
        self.assertEqual(apply(source), source)

    def test_valid_keyword_untouched(self):
        source = "import re\nre.match(pattern='x', string='y')\n"
        self.assertEqual(apply(source), source)


class FixBehaviourTests(unittest.TestCase):
    def test_syntax_error_yields_no_edits(self):
        self.assertEqual(apply("def broken(:\n"), "def broken(:\n")

    def test_dry_run_does_not_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.py"
            source = "from collections import Mapping\n"
            path.write_text(source, encoding="utf-8")
            files, edits, diffs = fix.fix_paths([path], write=False)
            self.assertEqual(files, 1)
            self.assertTrue(edits)
            self.assertIn("-from collections import Mapping", diffs[0])
            self.assertEqual(path.read_text(encoding="utf-8"), source)

    def test_write_applies_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.py"
            path.write_text("from collections import Mapping\n", encoding="utf-8")
            fix.fix_paths([path], write=True)
            self.assertIn("collections.abc", path.read_text(encoding="utf-8"))

    def test_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.py"
            path.write_text("from collections import Mapping\n", encoding="utf-8")
            fix.fix_paths([path], write=True)
            files, edits, _ = fix.fix_paths([path], write=True)
            self.assertEqual((files, edits), (0, 0))

    def test_missing_path_is_reported(self):
        import contextlib
        import io

        with contextlib.redirect_stderr(io.StringIO()):
            code = fix.main(["/definitely/not/here.py"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
