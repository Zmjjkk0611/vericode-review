#!/usr/bin/env python3
"""VeriCode 报告生成器。

一键运行幻觉检测 + 静态扫描，输出结构化 markdown 报告。

用法:
    python report.py <file|dir> [-o vericode-report.md]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent

_SEVERITY_LABEL = {"fatal": "🔴 致命", "warning": "🟡 警告", "info": "🔵 提示"}


def run_py(script: Path, *args: str) -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def collect_hallucinations(target: str) -> tuple[dict, list[dict], str]:
    code, out = run_py(HERE / "hallucination_check.py", target, "--json", "--fail-on", "none")
    try:
        payload = json.loads(out)
    except json.JSONDecodeError:
        return {"fatal": 0, "warning": 0, "info": 0}, [], out.strip()
    return payload.get("summary", {}), payload.get("findings", []), ""


def verdict(summary: dict) -> str:
    if summary.get("fatal"):
        return "❌ 不建议合入：存在致命问题（幻觉 API / 属性），代码很可能跑不通。"
    if summary.get("warning"):
        return "⚠️ 谨慎合入：存在依赖缺失或可疑 import，请先确认环境。"
    return "✅ 未发现幻觉类问题；仍需人工核对逻辑与安全。"


def build_report(target: str, out: Path) -> int:
    summary, findings, raw_error = collect_hallucinations(target)
    static_code, static_out = run_py(HERE / "static_scan.py", target, "--no-fail")

    lines = [
        "# VeriCode Review 报告",
        "",
        f"- 目标：`{target}`",
        f"- 时间：{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
        f"- 结论：{verdict(summary)}",
        "",
        "## 概览",
        "",
        "| 级别 | 数量 |",
        "|------|------|",
        f"| {_SEVERITY_LABEL['fatal']} | {summary.get('fatal', 0)} |",
        f"| {_SEVERITY_LABEL['warning']} | {summary.get('warning', 0)} |",
        f"| {_SEVERITY_LABEL['info']} | {summary.get('info', 0)} |",
        "",
        "## 1. 幻觉检测（import / API / 属性真实性）",
        "",
    ]

    if raw_error:
        lines += ["```", raw_error, "```"]
    elif not findings:
        lines.append("✅ 未发现疑似幻觉。")
    else:
        lines.append("| 级别 | 位置 | 编号 | 说明 |")
        lines.append("|------|------|------|------|")
        for item in findings:
            label = _SEVERITY_LABEL.get(item["severity"], item["severity"])
            location = f"`{item['path']}:{item['line']}`"
            lines.append(f"| {label} | {location} | {item['code']} | {item['message']} |")

    lines += [
        "",
        "## 2. 静态扫描（ruff / bandit / mypy / pip-audit）",
        "",
        f"退出码：{static_code}",
        "",
        "```",
        static_out.strip() or "（工具未安装或未发现问题）",
        "```",
        "",
        "## 3. 逻辑审查（人工 / LLM 补充）",
        "",
        "> 逐个核对：边界条件（空 / None / 0 / 负数）、异常路径（网络 / 文件）、",
        "> 并发竞态、类型混淆、注入与密钥。按 🔴🟡🔵 分级并给出修复代码。",
        "",
    ]
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"报告已生成：{out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="VeriCode 报告生成器")
    parser.add_argument("target", help="要审查的文件或目录")
    parser.add_argument("-o", "--output", default="vericode-report.md")
    args = parser.parse_args(argv)

    target = Path(args.target)
    if not target.exists():
        print(f"路径不存在：{target}")
        return 2

    return build_report(args.target, Path(args.output))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
