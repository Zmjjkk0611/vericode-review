#!/usr/bin/env python3
"""把 VeriCode Review 安装到本地 Agent 的 skills 目录。

面向「让 AI 自己装」：AI 克隆仓库后跑一条命令即可，安装器负责
自动检测目录、复制文件、写安装清单、并跑一遍自检。

用法:
    python install.py                      # 自动检测已存在的 skills 目录
    python install.py --target dsh         # 指定：dsh / claude / codex / cursor / all
    python install.py --dest ~/my/skills   # 自定义 skills 根目录
    python install.py --list               # 查看各目标位置与安装状态
    python install.py --uninstall          # 卸载

退出码:
    0  成功
    1  安装失败（权限 / 目标被占用等）
    2  用法错误
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

SKILL_NAME = "vericode-review"
SOURCE = Path(__file__).resolve().parent

# 各客户端的 skills 根目录（相对用户主目录）
TARGETS: dict[str, tuple[str, str]] = {
    "dsh": (".dsh/skills", "DeepSeek Harness"),
    "claude": (".claude/skills", "Claude Code"),
    "codex": (".agents/skills", "Codex / 通用 agent"),
    "cursor": (".cursor/skills", "Cursor"),
}

# 安装内容：够用即可，不带 .github / docs
COPY_ITEMS = ("SKILL.md", "README.md", "LICENSE", "scripts", "examples", "tests")
MANIFEST = ".vericode-install.json"


def read_version() -> str:
    """从 hallucination_check.py 读版本号，避免两份版本漂移。"""
    try:
        text = (SOURCE / "scripts" / "hallucination_check.py").read_text(encoding="utf-8")
    except OSError:
        return "0.0.0"
    match = re.search(r'^VERSION = "([^"]+)"', text, re.MULTILINE)
    return match.group(1) if match else "0.0.0"


def target_path(name: str) -> Path:
    return Path.home() / TARGETS[name][0]


def installed_version(path: Path) -> str | None:
    try:
        data = json.loads((path / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data.get("version")


def detect_targets() -> list[str]:
    """优先装到「已经存在」的 skills 目录；都没有就默认 Claude Code。"""
    found = [name for name in TARGETS if target_path(name).is_dir()]
    return found or ["claude"]


def _copy_tree(src: Path, dst: Path) -> None:
    shutil.copytree(
        src,
        dst,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", "*.egg-info"),
    )


def install_one(
    name: str,
    skills_root: Path,
    *,
    dry_run: bool,
    force: bool,
    verify: bool,
) -> dict:
    destination = skills_root / SKILL_NAME
    if destination.exists():
        if installed_version(destination) is None and not force:
            raise SystemExit(
                f"目标已存在且不是 VeriCode 安装目录：{destination}\n"
                f"确认要覆盖请加 --force"
            )
    if dry_run:
        return {"target": name, "path": str(destination), "action": "would-install"}

    skills_root.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        shutil.rmtree(destination)  # 升级：整份替换，避免残留旧文件
    destination.mkdir(parents=True)

    for item in COPY_ITEMS:
        source = SOURCE / item
        if not source.exists():
            continue
        if source.is_dir():
            _copy_tree(source, destination / item)
        else:
            shutil.copy2(source, destination / item)

    manifest = {
        "skill": SKILL_NAME,
        "version": read_version(),
        "installed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": str(SOURCE),
        "python": sys.version.split()[0],
    }
    (destination / MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    checked = "未验证"
    if verify:
        checked = run_self_check(destination)
    return {
        "target": name,
        "path": str(destination),
        "action": "installed",
        "version": manifest["version"],
        "verify": checked,
    }


def run_self_check(destination: Path) -> str:
    """在安装目录里对示例跑一次闸门，确认脚本可用。

    故意不用单元测试做自检：安装后的 tests/ 里包含安装器自己的测试，
    跑全量会递归安装。
    """
    try:
        proc = subprocess.run(
            [sys.executable, "scripts/gate.py", "examples/demo_project", "--json"],
            cwd=destination,
            capture_output=True,
            text=True,
            timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"自检失败: {exc}"
    try:
        payload = json.loads(proc.stdout)
        fatal = payload["before"]["fatal"]
    except (json.JSONDecodeError, KeyError):
        return "自检失败: 输出无法解析"
    if payload.get("verdict") == "block" and fatal >= 1:
        return f"通过（示例正确检出 {fatal} 个致命问题）"
    return "自检失败: 示例未被拦截"


def resolve_roots(args) -> list[tuple[str, Path]]:
    if args.dest:
        return [("custom", Path(args.dest).expanduser())]
    if args.target == "all":
        return [(name, target_path(name)) for name in TARGETS]
    if args.target:
        return [(args.target, target_path(args.target))]
    return [(name, target_path(name)) for name in detect_targets()]


def cmd_list(as_json: bool) -> int:
    rows = []
    for name, (relative, label) in TARGETS.items():
        path = Path.home() / relative
        version = installed_version(path / SKILL_NAME)
        rows.append(
            {
                "target": name,
                "label": label,
                "path": str(path / SKILL_NAME),
                "exists": path.is_dir(),
                "installed": version,
            }
        )
    if as_json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    print("VeriCode Review 安装位置")
    for row in rows:
        if row["installed"]:
            status = f"已安装 v{row['installed']}"
        elif row["exists"]:
            status = "目录存在，未安装"
        else:
            status = "目录不存在"
        print(f"  {row['target']:<8} {row['path']}  [{status}]")
    return 0


def cmd_uninstall(args) -> int:
    roots = resolve_roots(args)
    removed = 0
    for name, root in roots:
        destination = root / SKILL_NAME
        if not destination.exists():
            print(f"  {name}: 未安装，跳过")
            continue
        if installed_version(destination) is None and not args.force:
            print(f"  {name}: 不是 VeriCode 安装目录，跳过（确认要删加 --force）")
            continue
        if args.dry_run:
            print(f"  {name}: 将删除 {destination}")
            continue
        shutil.rmtree(destination)
        removed += 1
        print(f"  {name}: 已删除 {destination}")
    if removed == 0 and not args.dry_run:
        print("没有删除任何东西。")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="把 VeriCode Review 装到本地 Agent 的 skills 目录"
    )
    parser.add_argument(
        "--target",
        choices=[*TARGETS, "all"],
        help="装哪个客户端；默认自动检测（一个都没有就装 Claude Code）",
    )
    parser.add_argument("--dest", help="自定义 skills 根目录（会创建 <dest>/vericode-review）")
    parser.add_argument("--list", action="store_true", help="列出各目标位置与安装状态")
    parser.add_argument("--uninstall", action="store_true", help="卸载")
    parser.add_argument("--dry-run", action="store_true", help="只演示，不写盘")
    parser.add_argument("--force", action="store_true", help="覆盖非本工具创建的目录")
    parser.add_argument("--no-verify", action="store_true", help="跳过安装后的自检")
    parser.add_argument("--json", action="store_true", help="机器可读输出")
    args = parser.parse_args(argv)

    if args.target and args.dest:
        print("--target 与 --dest 不能同时使用", file=sys.stderr)
        return 2

    try:
        if args.list:
            return cmd_list(args.json)
        if args.uninstall:
            return cmd_uninstall(args)

        roots = resolve_roots(args)
        results = []
        for name, root in roots:
            results.append(
                install_one(
                    name,
                    root,
                    dry_run=args.dry_run,
                    force=args.force,
                    verify=not args.no_verify and not args.dry_run,
                )
            )
    except SystemExit as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"version": read_version(), "results": results}, ensure_ascii=False, indent=2))
        return 0

    print(f"VeriCode Review v{read_version()}")
    for result in results:
        suffix = ""
        if result.get("version"):
            suffix = f"（v{result['version']}，自检：{result.get('verify', '未验证')}）"
        print(f"  {result['target']}: {result['path']}{suffix}")
    if args.dry_run:
        print("（--dry-run：没有写任何文件）")
    else:
        print("\n完成。在你的 AI 里说「审查这段 AI 代码」即可触发；")
        print("也可以直接跑： python scripts/gate.py <文件或目录> --fix --write")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
