#!/usr/bin/env python3
"""VeriCode 对 Jupyter notebook（.ipynb）的支持测试。"""
from __future__ import annotations

import importlib.util
import sys
import json
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
_spec = importlib.util.spec_from_file_location(
    "hallucination_check_nb", SCRIPTS / "hallucination_check.py"
)
hc = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = hc
_spec.loader.exec_module(hc)


def notebook(*cells: tuple[str, list[str]]) -> dict:
    return {
        "cells": [
            {"cell_type": kind, "metadata": {}, "source": source} for kind, source in cells
        ],
        "metadata": {},
        "nbformat": 4,
        "nbformat_minor": 5,
    }


def analyze(data: dict) -> list:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "demo.ipynb"
        path.write_text(json.dumps(data), encoding="utf-8")
        ctx = hc.Context(
            root=path.parent,
            local_names=hc.collect_local_names(path.parent),
            local_files=hc.collect_local_modules(path.parent),
        )
        return hc.analyze_file(path, ctx)


class NotebookTests(unittest.TestCase):
    def test_code_cell_is_analyzed(self):
        findings = analyze(notebook(("code", ["import ai_magic_utils\n"])))
        self.assertEqual([f.code for f in findings], ["H001"])
        self.assertIn("[cell 1]", findings[0].message)

    def test_markdown_cells_are_ignored(self):
        findings = analyze(
            notebook(("markdown", ["import ai_magic_utils\n"]), ("code", ["import json\n"]))
        )
        self.assertEqual(findings, [])

    def test_cell_magic_is_sanitized(self):
        findings = analyze(notebook(("code", ["%matplotlib inline\n", "import json\n"])))
        # 魔术命令被替换成 pass，不会引发语法错误
        self.assertEqual(findings, [])

    def test_shell_escape_is_sanitized(self):
        findings = analyze(notebook(("code", ["!pip install foo\n", "import json\n"])))
        self.assertEqual(findings, [])

    def test_non_python_cell_magic_is_skipped(self):
        # %%bash 里的内容是 shell，不该被当成 Python 报语法错误
        findings = analyze(notebook(("code", ["%%bash\n", "echo hello\n"])))
        self.assertEqual(findings, [])

    def test_attribute_check_inside_cell(self):
        findings = analyze(notebook(("code", ["import os\n", "os.path_join('a', 'b')\n"])))
        self.assertEqual([f.code for f in findings], ["H003"])
        self.assertEqual(findings[0].line, 2)

    def test_import_from_earlier_cell_is_resolved(self):
        # notebook 里 import 通常在第一个 cell，用法在后面，必须能跨 cell 追到
        findings = analyze(
            notebook(
                ("code", ["import os\n"]),
                ("code", ["os.path_join('a', 'b')\n"]),
            )
        )
        self.assertEqual([f.code for f in findings], ["H003"])
        self.assertIn("[cell 2]", findings[0].message)
        self.assertEqual(findings[0].line, 1)

    def test_broken_cell_does_not_hide_others(self):
        # 某个 cell 语法不完整时，退化为逐 cell 分析，其余 cell 仍要报出来
        findings = analyze(
            notebook(
                ("code", ["def incomplete(\n"]),
                ("code", ["import ai_magic_utils\n"]),
            )
        )
        self.assertIn("H001", [f.code for f in findings])
        self.assertIn("E001", [f.code for f in findings])

    def test_cell_number_is_reported(self):
        findings = analyze(
            notebook(
                ("markdown", ["# title"]),
                ("code", ["import json\n"]),
                ("code", ["from json import nope\n"]),
            )
        )
        self.assertEqual(len(findings), 1)
        self.assertIn("[cell 3]", findings[0].message)

    def test_broken_notebook_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.ipynb"
            path.write_text("{not json", encoding="utf-8")
            ctx = hc.Context(root=path.parent, local_names=set())
            findings = hc.analyze_file(path, ctx)
        self.assertEqual([f.code for f in findings], ["E002"])

    def test_clean_notebook(self):
        findings = analyze(notebook(("code", ["import json\n", "json.dumps({})\n"])))
        self.assertEqual(findings, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
