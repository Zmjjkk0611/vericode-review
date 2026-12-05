#!/usr/bin/env python3
"""VeriCode 幻觉检测器测试。

只用标准库 unittest，零依赖：

    python -m unittest discover -s tests -v
    # 或
    python tests/test_hallucination_check.py
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
_spec = importlib.util.spec_from_file_location(
    "hallucination_check", SCRIPTS / "hallucination_check.py"
)
hc = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = hc
_spec.loader.exec_module(hc)


def check(source: str, *, extra: dict[str, str] | None = None, check_attributes: bool = True):
    """在临时目录里分析一段源码，返回 findings。"""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "sample.py").write_text(source, encoding="utf-8")
        for rel, content in (extra or {}).items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        ctx = hc.Context(
            root=root,
            local_names=hc.collect_local_names(root),
            local_files=hc.collect_local_modules(root),
            check_attributes=check_attributes,
        )
        return hc.analyze_file(root / "sample.py", ctx)


def codes(findings) -> list[str]:
    return [f.code for f in findings]


def run_cli(args: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        code = hc.main(args)
    return code, buf.getvalue()


class CleanCodeTests(unittest.TestCase):
    def test_stdlib_imports_are_clean(self):
        findings = check("import os\nimport json\nimport sys\n")
        self.assertEqual(findings, [])

    def test_from_import_submodule_is_clean(self):
        findings = check(
            "from os import path\nfrom os.path import join\n"
            "import xml.etree.ElementTree as ET\nfrom json.decoder import JSONDecoder\n"
        )
        self.assertEqual(findings, [])

    def test_relative_imports_are_ignored(self):
        findings = check("from . import sibling\nfrom .mod import thing\nfrom ..pkg import x\n")
        self.assertEqual(findings, [])

    def test_star_import_does_not_crash(self):
        self.assertEqual(check("from os.path import *\n"), [])

    def test_empty_file(self):
        self.assertEqual(check(""), [])

    def test_forward_annotations(self):
        findings = check("from __future__ import annotations\nimport typing\n")
        self.assertEqual(findings, [])


class HallucinationTests(unittest.TestCase):
    def test_nonexistent_module_is_warning(self):
        findings = check("import ai_magic_utils\n")
        self.assertEqual(codes(findings), ["H001"])
        self.assertEqual(findings[0].severity, hc.WARNING)

    def test_nonexistent_submodule_is_warning(self):
        findings = check("import json.nonexistent_sub\n")
        self.assertEqual(codes(findings), ["H001"])

    def test_nonexistent_from_import_is_fatal(self):
        findings = check("from json import definitely_not_there\n")
        self.assertEqual(codes(findings), ["H002"])
        self.assertEqual(findings[0].severity, hc.FATAL)

    def test_nonexistent_attribute_is_fatal(self):
        findings = check("import os\nos.path_join('a', 'b')\n")
        self.assertEqual(codes(findings), ["H003"])
        self.assertEqual(findings[0].severity, hc.FATAL)

    def test_real_attribute_is_clean(self):
        findings = check("import os\nprint(os.path.join('a', 'b'))\nprint(os.environ.get('X'))\n")
        self.assertEqual(findings, [])

    def test_imported_submodule_attribute_is_clean(self):
        # import urllib.request 之后 urllib.request.urlopen 是合法的
        findings = check("import urllib.request\nurllib.request.urlopen('https://x')\n")
        self.assertEqual(findings, [])

    def test_nested_chain_reports_once(self):
        findings = check("import os\nos.path.notthere('a')\n")
        self.assertEqual(len(findings), 1)
        self.assertIn("path.notthere", findings[0].message)

    def test_missing_attribute_after_missing_segment(self):
        findings = check("import json\njson.nope.deep()\n")
        self.assertEqual(len(findings), 1)
        self.assertIn("nope.deep", findings[0].message)

    def test_attribute_check_can_be_disabled(self):
        findings = check("import os\nos.path_join('a', 'b')\n", check_attributes=False)
        self.assertEqual(findings, [])

    def test_removed_stdlib_module_is_fatal(self):
        current = sys.version_info[:2]
        if current < (3, 12):
            self.skipTest("3.12 之前的解释器里 imp 仍然存在")
        findings = check("import imp\n")
        self.assertEqual(codes(findings), ["H006"])
        self.assertEqual(findings[0].severity, hc.FATAL)

    def test_removed_stdlib_in_optional_block_is_info(self):
        current = sys.version_info[:2]
        if current < (3, 12):
            self.skipTest("3.12 之前的解释器里 imp 仍然存在")
        findings = check("try:\n    import imp\nexcept ImportError:\n    imp = None\n")
        self.assertEqual(codes(findings), ["H004"])

    def test_syntax_error_is_reported(self):
        findings = check("def broken(:\n")
        self.assertEqual(codes(findings), ["E001"])

    def test_duplicate_findings_on_same_line_are_deduped(self):
        findings = check("import ai_magic_utils, ai_magic_utils\n")
        self.assertEqual(len(findings), 1)

    def test_same_issue_on_different_lines_is_reported_each_time(self):
        findings = check("import ai_magic_utils\nimport ai_magic_utils\n")
        self.assertEqual([f.line for f in findings], [1, 2])


class LocalProjectTests(unittest.TestCase):
    """审查多文件项目时，项目自己的模块不能被当成幻觉。"""

    def test_local_package_is_skipped(self):
        extra = {
            "myapp/__init__.py": "",
            "myapp/utils.py": "def helper():\n    return 1\n",
        }
        findings = check(
            "from myapp.utils import helper\nfrom myapp import utils\nimport myapp.utils\n",
            extra=extra,
        )
        self.assertEqual(findings, [])

    def test_local_single_file_module_is_skipped(self):
        findings = check("import helpers\n", extra={"helpers.py": "X = 1\n"})
        self.assertEqual(findings, [])

    def test_missing_symbol_in_local_module_is_reported(self):
        # 本地模块不会被 import（不执行被审查代码），但会静态核对顶层符号
        extra = {"myapp/__init__.py": "", "myapp/utils.py": "def helper():\n    return 1\n"}
        findings = check("from myapp.utils import no_such_helper\n", extra=extra)
        self.assertEqual(codes(findings), ["H009"])
        self.assertIn("helper", findings[0].message)

    def test_existing_local_symbol_is_clean(self):
        extra = {"myapp/__init__.py": "", "myapp/utils.py": "def helper():\n    return 1\n"}
        self.assertEqual(check("from myapp.utils import helper\n", extra=extra), [])

    def test_local_submodule_import_is_clean(self):
        extra = {"myapp/__init__.py": "", "myapp/utils.py": "def helper():\n    return 1\n"}
        self.assertEqual(check("from myapp import utils\n", extra=extra), [])

    def test_local_module_with_star_import_is_skipped(self):
        extra = {
            "myapp/__init__.py": "",
            "myapp/utils.py": "from os.path import *\n",
        }
        self.assertEqual(check("from myapp.utils import anything\n", extra=extra), [])

    def test_local_module_reexport_is_clean(self):
        extra = {
            "myapp/__init__.py": "from .utils import helper\n",
            "myapp/utils.py": "def helper():\n    return 1\n",
        }
        self.assertEqual(check("from myapp import helper\n", extra=extra), [])


class PackageRootTests(unittest.TestCase):
    def test_scanning_a_package_directory_directly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "myapp"
            (root / "sub").mkdir(parents=True)
            (root / "__init__.py").write_text("", encoding="utf-8")
            (root / "utils.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
            (root / "sub" / "app.py").write_text(
                "from myapp.utils import missing\n", encoding="utf-8"
            )
            results = hc.run([root])
        findings = [f for items in results.values() for f in items]
        self.assertEqual([f.code for f in findings], ["H009"])


class ContextTests(unittest.TestCase):
    def test_optional_dependency_is_info(self):
        findings = check("try:\n    import ujson\nexcept ImportError:\n    import json\n")
        self.assertEqual(codes(findings), ["H004"])
        self.assertEqual(findings[0].severity, hc.INFO)

    def test_bare_except_counts_as_optional(self):
        self.assertEqual(codes(check("try:\n    import ujson\nexcept:\n    pass\n")), ["H004"])

    def test_type_checking_import_is_info(self):
        findings = check(
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import pandas\n"
        )
        self.assertEqual(codes(findings), ["H005"])
        self.assertEqual(findings[0].severity, hc.INFO)

    def test_plain_import_is_not_optional(self):
        findings = check("import ujson\n")
        self.assertEqual(findings[0].severity, hc.WARNING)


class SuppressionTests(unittest.TestCase):
    def test_inline_ignore_comment(self):
        findings = check("import ai_magic_utils  # vericode: ignore\n")
        self.assertEqual(findings, [])

    def test_suppression_is_per_line(self):
        findings = check("import ai_magic_utils  # vericode: ignore\nimport ai_magic_utils\n")
        self.assertEqual(len(findings), 1)


class KeywordArgumentTests(unittest.TestCase):
    """H007：调用参数名幻觉（AI 最常犯的错误之一）。"""

    def test_unknown_keyword_is_fatal(self):
        findings = check("import re\nre.match(patern='x', string='y')\n")
        self.assertEqual(codes(findings), ["H007"])
        self.assertIn("patern", findings[0].message)

    def test_valid_keyword_is_clean(self):
        self.assertEqual(check("import re\nre.match(pattern='x', string='y')\n"), [])

    def test_instance_method_keyword_is_checked(self):
        findings = check(
            "from pathlib import Path\nPath('x').read_text(encodingg='utf-8')\n"
        )
        self.assertEqual(codes(findings), ["H007"])

    def test_near_miss_with_var_kwargs_is_warning(self):
        findings = check("import json\njson.dumps({}, ensureascii=True)\n")
        self.assertEqual(codes(findings), ["H007"])
        self.assertEqual(findings[0].severity, hc.WARNING)
        self.assertIn("ensure_ascii", findings[0].message)

    def test_unrelated_kwarg_with_var_kwargs_is_ignored(self):
        # 函数有 **kwargs 时，无关的自定义参数可能是转发，不该报
        self.assertEqual(check("import json\njson.dumps({}, some_custom_kw=1)\n"), [])

    def test_kwargs_unpacking_is_ignored(self):
        self.assertEqual(check("import re\nre.match(**payload)\n"), [])


class RemovedApiTests(unittest.TestCase):
    """H008：库 API 被移除 / 改名。"""

    def test_collections_mapping_attribute(self):
        if sys.version_info < (3, 10):
            self.skipTest("3.10 之前 collections.Mapping 仍存在")
        findings = check("import collections\ncollections.Mapping\n")
        self.assertEqual(codes(findings), ["H008"])
        self.assertIn("3.10", findings[0].message)

    def test_collections_mapping_from_import(self):
        if sys.version_info < (3, 10):
            self.skipTest("3.10 之前 collections.Mapping 仍存在")
        findings = check("from collections import MutableMapping\n")
        self.assertEqual(codes(findings), ["H008"])

    def test_method_level_removal(self):
        # 用注入的规则验证机制（真实规则如 pandas.DataFrame.append 依赖已安装的 pandas）
        table = {("collections", "Counter", "most_common_typo"): ("9.9", "most_common")}
        with unittest.mock.patch.dict(hc.REMOVED_APIS, table, clear=False):
            findings = check(
                "import collections\ncollections.Counter().most_common_typo()\n"
            )
        self.assertEqual(codes(findings), ["H008"])
        self.assertIn("9.9", findings[0].message)


class PrecisionTests(unittest.TestCase):
    """不误报：这些写法都不该被当成幻觉。"""

    def test_shadowed_module_name_is_skipped(self):
        source = (
            "import stat\n"
            "import os\n"
            "def size(path):\n"
            "    stat = os.stat(path)\n"
            "    return stat.st_size\n"
        )
        self.assertEqual(check(source), [])

    def test_platform_guard_is_not_an_error(self):
        findings = check("import sys\nif sys.platform == 'win32':\n    import winreg\n")
        self.assertEqual(codes(findings), ["H004"])
        self.assertEqual(findings[0].severity, hc.INFO)

    def test_version_guard_is_not_an_error(self):
        # 用必然不存在的模块，避免依赖某版本标准库里是否还有 distutils
        findings = check(
            "import sys\nif sys.version_info < (3, 12):\n    import ai_magic_guarded\n"
        )
        self.assertEqual(codes(findings), ["H004"])
        self.assertEqual(findings[0].severity, hc.INFO)

    def test_hasattr_probe_is_skipped(self):
        findings = check(
            "import sys\n"
            "if hasattr(sys, 'pypy_version_info'):\n"
            "    print(sys.pypy_version_info.releaselevel)\n"
        )
        self.assertEqual(findings, [])

    def test_attribute_error_guard_is_skipped(self):
        findings = check(
            "import os\ntry:\n    print(os.not_real)\nexcept AttributeError:\n    pass\n"
        )
        self.assertEqual(findings, [])

    def test_private_attribute_is_skipped(self):
        self.assertEqual(check("import os\nos._name\n"), [])

    def test_fallback_import_in_handler_is_info(self):
        findings = check("try:\n    import ujson\nexcept ImportError:\n    import simplejson\n")
        self.assertEqual({f.code for f in findings}, {"H004"})
        self.assertTrue(all(f.severity == hc.INFO for f in findings))

    def test_windows_only_attr_is_skipped_on_linux(self):
        if sys.platform == "win32":
            self.skipTest("Windows 上这些属性存在")
        self.assertEqual(check("from ctypes import WinDLL\n"), [])


class ExclusionTests(unittest.TestCase):
    def test_dependency_directories_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "site-packages").mkdir()
            (root / "site-packages" / "bad.py").write_text(
                "import ai_magic_utils\n", encoding="utf-8"
            )
            (root / "app.py").write_text("import json\n", encoding="utf-8")
            code, out = run_cli([str(root)])
        self.assertEqual(code, 0)
        self.assertIn("未发现", out)


class CliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "bad.py").write_text("import ai_magic_utils\n", encoding="utf-8")
        (self.root / "good.py").write_text("import json\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_default_fails_on_warning(self):
        code, out = run_cli([str(self.root / "bad.py")])
        self.assertEqual(code, 1)
        self.assertIn("ai_magic_utils", out)

    def test_fail_on_none_always_zero(self):
        code, _ = run_cli([str(self.root / "bad.py"), "--fail-on", "none"])
        self.assertEqual(code, 0)

    def test_clean_file_returns_zero(self):
        code, out = run_cli([str(self.root / "good.py")])
        self.assertEqual(code, 0)
        self.assertIn("未发现", out)

    def test_json_output_is_valid(self):
        code, out = run_cli([str(self.root), "--json"])
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertEqual(payload["version"], hc.VERSION)
        self.assertEqual(payload["summary"]["warning"], 1)
        self.assertEqual(payload["findings"][0]["code"], "H001")
        self.assertEqual(
            set(payload["findings"][0]),
            {"severity", "confidence", "path", "line", "code", "message"},
        )
        self.assertEqual(payload["findings"][0]["confidence"], "medium")

    def test_sarif_output_is_valid(self):
        code, out = run_cli([str(self.root), "--sarif", "--fail-on", "none"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["version"], "2.1.0")
        run = payload["runs"][0]
        self.assertEqual(run["tool"]["driver"]["name"], "vericode-review")
        self.assertEqual([r["id"] for r in run["tool"]["driver"]["rules"]], ["H001"])
        result = run["results"][0]
        self.assertEqual(result["ruleId"], "H001")
        self.assertEqual(result["level"], "warning")
        self.assertEqual(result["locations"][0]["physicalLocation"]["region"]["startLine"], 1)

    def test_json_and_sarif_are_mutually_exclusive(self):
        with self.assertRaises(SystemExit):
            run_cli([str(self.root), "--json", "--sarif"])

    def test_version_flag(self):
        with self.assertRaises(SystemExit) as ctx:
            run_cli(["--version"])
        self.assertEqual(ctx.exception.code, 0)

    def test_missing_path_returns_two(self):
        code, _ = run_cli([str(self.root / "nope.py")])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
