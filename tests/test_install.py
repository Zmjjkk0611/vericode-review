#!/usr/bin/env python3
"""安装器测试：只写临时目录，不碰真实 HOME。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("vericode_install", ROOT / "install.py")
install = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(install)


def run_cli(args: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = install.main(args)
    return code, out.getvalue(), err.getvalue()


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.skills = self.root / "skills"

    def tearDown(self):
        self._tmp.cleanup()

    def test_install_to_custom_destination(self):
        code, out, _ = run_cli(["--dest", str(self.skills), "--no-verify"])
        self.assertEqual(code, 0)
        installed = self.skills / "vericode-review"
        self.assertTrue((installed / "SKILL.md").is_file())
        self.assertTrue((installed / "scripts" / "gate.py").is_file())
        manifest = json.loads((installed / ".vericode-install.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["skill"], "vericode-review")
        self.assertEqual(manifest["version"], install.read_version())
        self.assertIn("vericode-review", out)

    def test_dry_run_writes_nothing(self):
        code, _, _ = run_cli(["--dest", str(self.skills), "--dry-run"])
        self.assertEqual(code, 0)
        self.assertFalse((self.skills / "vericode-review").exists())

    def test_reinstall_upgrades_in_place(self):
        run_cli(["--dest", str(self.skills), "--no-verify"])
        code, _, _ = run_cli(["--dest", str(self.skills), "--no-verify"])
        self.assertEqual(code, 0)
        installed = self.skills / "vericode-review"
        self.assertTrue((installed / ".vericode-install.json").is_file())

    def test_foreign_directory_needs_force(self):
        foreign = self.skills / "vericode-review"
        foreign.mkdir(parents=True)
        (foreign / "someone-elses.txt").write_text("keep me", encoding="utf-8")
        code, _, err = run_cli(["--dest", str(self.skills), "--no-verify"])
        self.assertEqual(code, 1)
        self.assertIn("--force", err)
        self.assertTrue((foreign / "someone-elses.txt").exists())

        code, _, _ = run_cli(["--dest", str(self.skills), "--no-verify", "--force"])
        self.assertEqual(code, 0)
        self.assertFalse((foreign / "someone-elses.txt").exists())

    def test_uninstall(self):
        run_cli(["--dest", str(self.skills), "--no-verify"])
        self.assertTrue((self.skills / "vericode-review").is_dir())
        code, _, _ = run_cli(["--dest", str(self.skills), "--uninstall"])
        self.assertEqual(code, 0)
        self.assertFalse((self.skills / "vericode-review").exists())

    def test_self_check_runs(self):
        code, out, _ = run_cli(["--dest", str(self.skills)])
        self.assertEqual(code, 0)
        self.assertIn("自检：通过", out)


class DetectionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)
        self.env = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self._tmp.cleanup()

    def test_auto_detect_existing_target(self):
        (self.home / ".dsh" / "skills").mkdir(parents=True)
        code, out, _ = run_cli(["--no-verify"])
        self.assertEqual(code, 0)
        self.assertTrue((self.home / ".dsh" / "skills" / "vericode-review" / "SKILL.md").is_file())
        self.assertIn("dsh", out)

    def test_defaults_to_claude_when_nothing_exists(self):
        code, _, _ = run_cli(["--no-verify"])
        self.assertEqual(code, 0)
        self.assertTrue((self.home / ".claude" / "skills" / "vericode-review").is_dir())

    def test_install_all_targets(self):
        code, _, _ = run_cli(["--target", "all", "--no-verify"])
        self.assertEqual(code, 0)
        for relative in (".dsh/skills", ".claude/skills", ".agents/skills", ".cursor/skills"):
            self.assertTrue((self.home / relative / "vericode-review" / "SKILL.md").is_file())

    def test_list_json_reports_installation(self):
        run_cli(["--target", "dsh", "--no-verify"])
        code, out, _ = run_cli(["--list", "--json"])
        self.assertEqual(code, 0)
        rows = {row["target"]: row for row in json.loads(out)}
        self.assertEqual(rows["dsh"]["installed"], install.read_version())
        self.assertIsNone(rows["cursor"]["installed"])

    def test_target_and_dest_are_exclusive(self):
        code, _, err = run_cli(["--target", "dsh", "--dest", str(self.home / "x")])
        self.assertEqual(code, 2)
        self.assertIn("不能同时使用", err)


if __name__ == "__main__":
    unittest.main(verbosity=2)
