#!/usr/bin/env python3
"""生成 README 用的演示动画 docs/demo.svg。

不手写输出：真的跑一遍 hallucination_check.py，把**真实输出**画成终端动画。
所以 README 里的演示永远不会和实际行为脱节。

动画用 CSS 实现；CSS 被剥离时会退化成「静态完整输出」，不会变成空白。

用法:
    python docs/make_demo_svg.py
"""
from __future__ import annotations

import html
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "demo.svg"

WIDTH = 960
LINE_HEIGHT = 25
PADDING_X = 26
PADDING_TOP = 64
FONT_SIZE = 14
CYCLE = 13.0  # 动画一轮时长（秒）

COLORS = {
    "FATAL": "#ff7b72",
    "WARNING": "#e3b341",
    "INFO": "#79c0ff",
    "PROMPT": "#7ee787",
    "DIM": "#8b949e",
    "SUMMARY": "#f0f6fc",
    "DEFAULT": "#c9d1d9",
}


def capture() -> list[str]:
    cmd = [sys.executable, "scripts/hallucination_check.py", "examples/demo_project"]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    output = (proc.stdout or "").rstrip("\n").split("\n")
    return ["$ python " + " ".join(cmd[1:])] + output


def color_for(line: str) -> str:
    if line.startswith("$ "):
        return COLORS["PROMPT"]
    if "FATAL" in line:
        return COLORS["FATAL"]
    if "WARNING" in line:
        return COLORS["WARNING"]
    if "INFO" in line and "[" in line:
        return COLORS["INFO"]
    if line.startswith("==="):
        return COLORS["DIM"]
    if line.startswith("共发现"):
        return COLORS["SUMMARY"]
    return COLORS["DEFAULT"]


def keyframes(index: int, start: float) -> str:
    """第 index 行在 start 秒后出现，循环结束时淡出。"""
    fade_in = start / CYCLE * 100
    fade_out = 96.0
    return (
        f"@keyframes l{index}{{"
        f"0%,{fade_in:.2f}%{{opacity:0}}"
        f"{fade_in + 0.01:.2f}%,{fade_out:.2f}%{{opacity:1}}"
        f"{fade_out + 0.01:.2f}%,100%{{opacity:0}}}}"
    )


def render(lines: list[str]) -> str:
    rows: list[str] = []
    styles: list[str] = []
    y = PADDING_TOP
    for index, line in enumerate(lines):
        start = 0.25 + index * 0.22
        color = color_for(line)
        weight = "600" if line.startswith(("$ ", "共发现")) else "400"
        styles.append(f".l{index}{{animation:l{index} {CYCLE}s linear infinite;}}")
        styles.append(keyframes(index, start))
        content = html.escape(line, quote=False) if line else " "
        rows.append(
            f'<text class="l{index} t" x="{PADDING_X}" y="{y}" fill="{color}" '
            f'font-weight="{weight}" xml:space="preserve">{content}</text>'
        )
        y += LINE_HEIGHT

    height = y + 30
    style = "\n".join(styles)
    body = "\n".join(rows)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" role="img" aria-label="VeriCode Review 演示：检测 AI 代码幻觉">
  <title>VeriCode Review — AI 写的代码，先过我这关</title>
  <style>
    .t {{ font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas,
          "Liberation Mono", "PingFang SC", "Microsoft YaHei", monospace;
          font-size: {FONT_SIZE}px; }}
{style}
  </style>
  <rect width="{WIDTH}" height="{height}" rx="12" fill="#0d1117"/>
  <rect width="{WIDTH}" height="40" rx="12" fill="#161b22"/>
  <rect y="28" width="{WIDTH}" height="12" fill="#161b22"/>
  <circle cx="24" cy="20" r="6" fill="#ff5f56"/>
  <circle cx="44" cy="20" r="6" fill="#ffbd2e"/>
  <circle cx="64" cy="20" r="6" fill="#27c93f"/>
  <text class="t" x="{WIDTH - 26}" y="25" fill="#8b949e" text-anchor="end">vericode-review</text>
{body}
</svg>
"""


def main() -> int:
    lines = capture()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(lines), encoding="utf-8")
    print(f"已生成 {OUT}（{len(lines)} 行）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
