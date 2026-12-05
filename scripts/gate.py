#!/usr/bin/env python3
"""VeriCode 闸门：AI 生成的代码在合入前必须过这一关。

一条命令完成闭环：

    证伪（幻觉检测） → 能确定的自动修 → 复验 → 给出 PASS / BLOCK

用法:
    python gate.py <file|dir> [--fix] [--write] [--json]

退出码:
    0  PASS（没有达到阈值的发现）
    1  BLOCK（需要修复或人工处理）
    2  用法错误
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import fix as fixer  # noqa: E402
import hallucination_check as hc  # noqa: E402

def _scan(targets: list[Path], check_attributes: bool = True):
    results = hc.run(targets, check_attributes=check_attributes)
    return results, hc.summarize(results)


def _count_files(results) -> int:
    return len(results)


def run_gate(
    targets: list[Path],
    *,
    fix: bool,
    write: bool,
    fail_on: str,
    check_attributes: bool = True,
) -> dict:
    results, before = _scan(targets, check_attributes)
    report: dict = {
        "targets": [str(t) for t in targets],
        "files": _count_files(results),
        "before": before,
        "fixed": 0,
        "diffs": [],
        "after": before,
    }

    if fix and before[hc.FATAL]:
        changed_files, edits, diffs = fixer.fix_paths(targets, write=write)
        report["fixed"] = edits
        report["diffs"] = diffs
        if write and edits:
            _, after = _scan(targets, check_attributes)
            report["after"] = after
        else:
            report["after"] = before

    blocked = hc._fail_threshold_met(report["after"], fail_on)
    report["verdict"] = "block" if blocked else "pass"
    return report


def _print_human(report: dict, fix: bool, write: bool) -> None:
    before, after = report["before"], report["after"]
    print("VeriCode Gate")
    print(f"  目标: {', '.join(report['targets'])}")
    print(f"  文件: {report['files']}")
    print(
        f"  发现: 🔴 {before[hc.FATAL]}  🟡 {before[hc.WARNING]}  🔵 {before[hc.INFO]}"
    )
    if fix and report["fixed"]:
        for diff in report["diffs"]:
            print(diff, end="" if diff.endswith("\n") else "\n")
        if write:
            print(
                f"  已自动修复 {report['fixed']} 处，复验: "
                f"🔴 {after[hc.FATAL]}  🟡 {after[hc.WARNING]}  🔵 {after[hc.INFO]}"
            )
        else:
            print(f"  可自动修复 {report['fixed']} 处（加 --write 落盘，然后复验）")
    elif fix:
        print("  没有可自动修复的问题。")
    verdict = report["verdict"]
    if verdict == "pass":
        print("  结论: ✅ PASS —— 可以合入；逻辑与安全仍需人工过一遍。")
    else:
        print("  结论: ⛔ BLOCK —— 先修掉致命问题，再重新跑一遍。")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="VeriCode 闸门：证伪 → 修复 → 复验")
    parser.add_argument("targets", nargs="+", metavar="target")
    parser.add_argument("--fix", action="store_true", help="尝试自动修复能确定的问题")
    parser.add_argument("--write", action="store_true", help="配合 --fix：真正写回文件")
    parser.add_argument("--json", action="store_true", help="机器可读输出")
    parser.add_argument(
        "--fail-on",
        choices=["fatal", "warning", "info", "none"],
        default="fatal",
        help="达到该级别即 BLOCK，默认 fatal",
    )
    parser.add_argument("--no-attr", action="store_true", help="跳过属性检查")
    args = parser.parse_args(argv)

    targets = [Path(t) for t in args.targets]
    for target in targets:
        if not target.exists():
            print(f"路径不存在: {target}", file=sys.stderr)
            return 2

    report = run_gate(
        targets,
        fix=args.fix or args.write,  # --write 隐含 --fix
        write=args.write,
        fail_on=args.fail_on,
        check_attributes=not args.no_attr,
    )

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_human(report, args.fix, args.write)

    return 0 if report["verdict"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
