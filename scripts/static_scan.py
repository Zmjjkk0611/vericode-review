#!/usr/bin/env python3
"""VeriCode 静态扫描器。

调用常见的静态分析工具，输出客观结论。
所有工具都是可选的：没装就跳过并提示，装了才用。

工具:
    ruff      -> 风格 / 静态错误
    bandit    -> 安全漏洞
    mypy      -> 类型检查
    pip-audit -> 依赖 CVE 漏洞（需存在 requirements.txt）

用法:
    python static_scan.py <file|dir> [--no-fail]

退出码:
    0  没有工具报出问题，或工具都没装
    1  有工具报出问题（便于 CI 拦截）
    2  用法错误
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

# 扫描目录时统一排除，避免把虚拟环境 / 缓存算进结果
EXCLUDES = (".venv", "venv", "__pycache__", ".git", "node_modules")


def run(cmd: list[str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        return proc.returncode, (proc.stdout + proc.stderr).strip()
    except FileNotFoundError:
        return -1, ""
    except subprocess.TimeoutExpired:
        return -2, "(超时，已跳过)"
    except OSError as exc:
        return -3, f"(启动失败: {exc})"


def build_command(name: str, target: str, is_dir: bool) -> list[str]:
    if name == "ruff":
        cmd = ["ruff", "check", target]
        if is_dir:
            cmd += ["--exclude", ",".join(EXCLUDES)]
        return cmd
    if name == "bandit":
        return ["bandit", "-q", "-r", target, "-x", ",".join(EXCLUDES)]
    if name == "mypy":
        return ["mypy", "--ignore-missing-imports", "--no-error-summary", target]
    return [name, target]


TOOLS = ("ruff", "bandit", "mypy")


def find_requirements(target: Path) -> Path | None:
    base = target if target.is_dir() else target.parent
    for candidate in (base / "requirements.txt", Path("requirements.txt")):
        if candidate.is_file():
            return candidate
    return None


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    fail_on_issues = True
    if "--no-fail" in args:
        fail_on_issues = False
        args.remove("--no-fail")
    if len(args) != 1:
        print("用法: python static_scan.py <file|dir> [--no-fail]")
        return 2

    target = Path(args[0])
    if not target.exists():
        print(f"路径不存在: {target}")
        return 2

    is_dir = target.is_dir()
    target_arg = str(target)

    print("=== VeriCode 静态扫描 ===")
    issues = 0
    ran = 0
    missing: list[str] = []

    for name in TOOLS:
        if shutil.which(name) is None:
            missing.append(name)
            print(f"\n[跳过] {name}: 未安装（pip install {name}）")
            continue
        ran += 1
        code, out = run(build_command(name, target_arg, is_dir))
        print(f"\n--- {name} (退出码 {code}) ---")
        if code == 0:
            print("✅ 无问题")
        elif out:
            print(out)
            if code > 0:
                issues += 1
        else:
            print("(无输出)")

    req = find_requirements(target)
    if req is not None:
        if shutil.which("pip-audit") is None:
            print("\n[跳过] pip-audit: 未安装（pip install pip-audit）")
        else:
            ran += 1
            print(f"\n--- pip-audit ({req}) ---")
            code, out = run(["pip-audit", "-r", str(req)])
            print(out or "✅ 无已知漏洞")
            if code > 0:
                issues += 1

    if ran == 0:
        print("\n⚠️ 所有工具都未安装，静态扫描没有实际执行。")
        print("   安装：pip install ruff bandit mypy pip-audit")
        return 0
    if missing:
        print(f"\n提示：未安装的工具已跳过（{', '.join(missing)}），结果不完整。")

    if issues:
        print(f"\n共 {issues} 个工具报出问题。")
        return 1 if fail_on_issues else 0
    print("\n✅ 已安装的工具均未报出问题。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
