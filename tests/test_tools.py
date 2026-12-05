#!/usr/bin/env python3
"""static_scan / report 的测试。

静态扫描本身依赖外部工具，这里用 mock 覆盖「装了」「没装」「报错」三种路径；
报告生成则真的跑一遍，检查产物结构。
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


static_scan = load("static_scan")
report = load("report")


def run_cli(module, args: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        code = module.main(args)
    return code, buf.getvalue()


class StaticScanTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.file = self.root / "sample.py"
        self.file.write_text("print('hi')\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_no_tools_installed_is_graceful(self):
        with mock.patch.object(static_scan.shutil, "which", return_value=None):
            code, out = run_cli(static_scan, [str(self.file)])
        self.assertEqual(code, 0)
        self.assertIn("所有工具都未安装", out)

    def test_clean_tool_run_returns_zero(self):
        with mock.patch.object(static_scan.shutil, "which", return_value="/usr/bin/tool"), \
             mock.patch.object(static_scan, "run", return_value=(0, "")):
            code, out = run_cli(static_scan, [str(self.file)])
        self.assertEqual(code, 0)
        self.assertIn("无问题", out)

    def test_tool_findings_return_one(self):
        with mock.patch.object(static_scan.shutil, "which", return_value="/usr/bin/tool"), \
             mock.patch.object(static_scan, "run", return_value=(1, "E501 line too long")):
            code, _ = run_cli(static_scan, [str(self.file)])
        self.assertEqual(code, 1)

    def test_no_fail_flag_suppresses_exit_code(self):
        with mock.patch.object(static_scan.shutil, "which", return_value="/usr/bin/tool"), \
             mock.patch.object(static_scan, "run", return_value=(1, "issue")):
            code, _ = run_cli(static_scan, [str(self.file), "--no-fail"])
        self.assertEqual(code, 0)

    def test_missing_target_returns_two(self):
        code, _ = run_cli(static_scan, [str(self.root / "nope.py")])
        self.assertEqual(code, 2)

    def test_timeout_is_not_counted_as_finding(self):
        with mock.patch.object(static_scan.shutil, "which", return_value="/usr/bin/tool"), \
             mock.patch.object(static_scan, "run", return_value=(-2, "(超时)")):
            code, _ = run_cli(static_scan, [str(self.file)])
        self.assertEqual(code, 0)


class ReportTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.target = self.root / "app.py"
        self.target.write_text("import json\n", encoding="utf-8")
        self.out = self.root / "report.md"

    def tearDown(self):
        self._tmp.cleanup()

    def test_report_is_created_with_sections(self):
        code, _ = run_cli(report, [str(self.target), "-o", str(self.out)])
        self.assertEqual(code, 0)
        text = self.out.read_text(encoding="utf-8")
        for heading in ("# VeriCode Review 报告", "## 概览", "## 1. 幻觉检测",
                        "## 2. 静态扫描", "## 3. 逻辑审查"):
            self.assertIn(heading, text)
        self.assertIn("✅", text)  # 干净文件给出正向结论

    def test_report_marks_fatal_as_not_mergeable(self):
        bad = self.root / "bad.py"
        bad.write_text("from json import dumps_string\n", encoding="utf-8")
        run_cli(report, [str(bad), "-o", str(self.out)])
        text = self.out.read_text(encoding="utf-8")
        self.assertIn("不建议合入", text)
        self.assertIn("H002", text)

    def test_missing_target_returns_two(self):
        code, _ = run_cli(report, [str(self.root / "nope.py")])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
