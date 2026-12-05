# VeriCode Review

[![tests](https://github.com/Zmjjkk0611/vericode-review/actions/workflows/test.yml/badge.svg)](https://github.com/Zmjjkk0611/vericode-review/actions/workflows/test.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](#快速开始)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

> **AI 写的代码，先过我这关。** 专抓「看起来对、实际会炸」的 AI 代码。

VeriCode Review 是一个专门审查 **AI 生成代码** 的 skill / 工具集。它不只做风格建议，核心是**验证代码的"真实性"**——找出 AI 幻觉出来的 API、库和属性。

一句话：**别人查「好不好」，VeriCode 查「真不真」。**

**亮点**

- 🔍 **只查「不存在」**：不存在的库 / 符号 / 属性 / 调用参数，以及已移除的 API（H001–H009）
- 🔁 **查完能修**：`gate.py` 证伪 → 自动修 → 复验，BLOCK 不许交付
- ⚡ **零依赖**：纯标准库 AST，`.py` / `.ipynb` 都支持，400 个文件约 2 秒
- 🤖 **一句话安装**：把仓库链接丢给你的 AI，让它自己装（见下方）
- 🔌 **能落地**：只查改动行、SARIF、pre-commit、GitHub Actions

![VeriCode Review 演示：一条命令揪出 AI 代码里的 3 个幻觉](docs/demo.svg)

---

## 安装

### 让 AI 自己装（推荐）

把这句话直接发给你在用的 AI（Claude Code / Codex / Cursor / DeepSeek Harness 都行）：

> 帮我把这个 skill 装到本地：https://github.com/Zmjjkk0611/vericode-review
> 按仓库里的 INSTALL.md 操作：clone 后运行 `python3 install.py --target auto`，
> 再用 `python3 install.py --list` 确认路径，最后跑一次自检并把结果告诉我。

AI 会自己检测你的 skills 目录、复制文件、跑自检，你什么都不用手动改。

### 手动装

```bash
git clone --depth 1 https://github.com/Zmjjkk0611/vericode-review /tmp/vericode-review
cd /tmp/vericode-review
python3 install.py            # 自动检测客户端
python3 install.py --list     # 确认装到了哪
```

支持 `--target dsh|claude|codex|cursor|all`，卸载与无 git 的装法见 [INSTALL.md](INSTALL.md)。

---

## 为什么需要它

AI 生成的代码有个共性：**看起来专业、注释齐全，但可能一跑就崩**。它会：

- 幻觉出不存在的库和 API（`from json import dumps_string`）
- 把函数名/属性名记串（`os.path_join`、`json.encoder_typo`）
- 用错版本（旧版 API 已被移除，如 pandas 2.0 的 `DataFrame.append`）
- 写出「看似对、实则错」的逻辑（忽略边界条件、异常路径）

通用代码审查盯着风格和命名，**不会去验证「这个函数到底存不存在」**。VeriCode 就是干这个的。

---

## 核心亮点

### 1. 专打「AI 幻觉」⭐ 核心

| 编号 | 检测项 | 举例 |
|------|--------|------|
| `H001` | 模块不存在 / 未安装 | `import ai_magic_utils` |
| `H002` | `from X import Y` 中 Y 不存在 | `from json import dumps_string` |
| `H003` | 属性访问不存在 | `import os` 后写 `os.path_join(...)` |
| `H004` | 可选依赖（仅提示，不算错） | `try: import ujson` |
| `H005` | 类型检查期导入（仅提示） | `if TYPE_CHECKING: import pandas` |
| `H006` | 已从标准库移除的模块 | `import distutils`（3.12 起没了）|
| `H007` | 调用参数名不存在 | `json.dumps({}, ensureascii=True)` |
| `H008` | 库 API 已移除 / 改名 | `pd.DataFrame(...).append(...)`、`collections.Mapping` |
| `H009` | 本地模块中没有这个符号 | `from utils import slugify`（utils 里没有）|

### 2. 输出「可落地的修复」，不是泛泛意见

每个问题都给出五件套：**问题 → 原因 → 风险 → 修复代码 → 验证命令**，拿到就能改。

### 3. 「LLM 判断 + 真实工具扫描」双引擎

不靠 AI 嘴炮。VeriCode 带脚本跑真实工具：

- `ruff` —— 静态 / 风格
- `bandit` —— 安全漏洞
- `mypy` —— 类型检查
- `pip-audit` —— 依赖 CVE 漏洞

LLM 管逻辑和幻觉，工具管客观事实，**结论有工具背书**。

### 4. 零依赖、秒出结果

核心幻觉检测用 **Python 标准库 AST** 实现，不装任何第三方包就能跑。`.py` 和 `.ipynb`
都支持（notebook 可跨 cell 追踪 import）。126 个单元测试守住误报与回归。

### 5. 可接入 CI 流水线

附 GitHub Actions 示例：AI 生成代码 → 提交 PR → 自动跑 VeriCode 把关。`--json` 输出可直接喂给其他工具。

---

## 闭环：生成 → 证伪 → 修复 → 复验

审查不该是"事后看一眼"，而是 AI 代码的必经工序：

```bash
$ python scripts/gate.py examples/demo_fixable.py --fix
VeriCode Gate
  目标: examples/demo_fixable.py
  文件: 1
  发现: 🔴 3  🟡 0  🔵 0
--- a/examples/demo_fixable.py
+++ b/examples/demo_fixable.py
@@ -8,15 +8,15 @@
 """
 import collections
 import re
-from collections import Mapping
+from collections.abc import Mapping
 
 
 def mapping_type():
-    return collections.Mapping
+    return collections.abc.Mapping
 
 
 def match(pattern: str, text: str):
-    return re.match(patern=pattern, string=text)
+    return re.match(pattern=pattern, string=text)
 
 
 print(Mapping)
  可自动修复 3 处（加 --write 落盘，然后复验）
  结论: ⛔ BLOCK —— 先修掉致命问题，再重新跑一遍。
```

`--fix --write` 会真正改文件，并**自动再跑一遍**：从 BLOCK 变成 PASS 才算完。

- **能自动修的只做三类**：`collections` 搬家、`numpy` 移除属性改名、参数名与真实签名高度相似
- **其余一律不猜**：编造的库、编造的函数、本地缺失符号、方法级移除 → 只报告，交给人工
- 退出码 1 可直接当 CI 闸门；`fix.py` 单独用只输出补丁，默认不落盘

---

## 快速开始

```bash
# 0. 闸门：证伪 → 自动修 → 复验（推荐入口）
python scripts/gate.py path/to/file.py --fix --write

# 1. 只审查，不改代码（零依赖）
python scripts/hallucination_check.py path/to/file.py
python scripts/hallucination_check.py path/to/notebook.ipynb

# 2. 附加静态扫描（需要时先 pip install ruff bandit mypy pip-audit）
python scripts/static_scan.py path/to/file.py

# 3. 一键生成 markdown 报告
python scripts/report.py path/to/file.py
```

常用参数：

```bash
python scripts/hallucination_check.py . --json            # 机器可读输出
python scripts/hallucination_check.py . --fail-on fatal   # CI：只拦致命问题
python scripts/hallucination_check.py . --no-attr         # 只查 import 语句
python scripts/hallucination_check.py . --sarif           # SARIF，喂给 GitHub Code Scanning
python scripts/hallucination_check.py . --diff origin/main # 只报改动行（PR 场景）
```

在代码里某行确实需要放行时，加注释即可：

```python
import ai_magic_utils  # vericode: ignore
```

---

## 效果演示

### 单文件：揪出编造的库

```bash
$ python scripts/hallucination_check.py examples/demo_bug.py

=== examples/demo_bug.py ===
  🟡 [WARNING] examples/demo_bug.py:9: 模块 'ai_magic_utils' 不存在或未安装

共发现 0 个致命、1 个警告、0 个提示。
```

### 多文件项目：既抓幻觉，也不误伤自己的模块

```bash
$ python scripts/hallucination_check.py examples/demo_project

=== examples/demo_project/app.py ===
  🟡 [WARNING] examples/demo_project/app.py:14: 模块 'ai_magic_utils' 不存在或未安装
  🔴 [FATAL] examples/demo_project/app.py:15: 'json' 中不存在 'dumps_string'
  🔴 [FATAL] examples/demo_project/app.py:18: 本地模块 'utils' 中没有 'slugify'（它定义了：normalize_name）
  🔵 [INFO] examples/demo_project/app.py:21: 模块 'ujson' 不存在或未安装（可选依赖，有 try/except 兜底，不算错）
  🔴 [FATAL] examples/demo_project/app.py:33: 'json' 中不存在属性 'encoder_typo'
  🔴 [FATAL] examples/demo_project/app.py:38: 'os' 中不存在属性 'path_join'

共发现 4 个致命、1 个警告、1 个提示。
```

注意 `import utils` 本身没有被报「模块不存在」——本地模块会被识别出来，**也不执行**。
但 `from utils import slugify` 会被静态核对：`utils.py` 里只有 `normalize_name`，所以报 H009。
跨文件查符号、又不执行被审代码，这是审查 AI 生成项目的关键。

### Notebook：跨 cell 追踪 import

```bash
$ python scripts/hallucination_check.py examples/demo_notebook.ipynb

=== examples/demo_notebook.ipynb ===
  🟡 [WARNING] examples/demo_notebook.ipynb:3: [cell 2] 模块 'ai_magic_utils' 不存在或未安装
  🔴 [FATAL] examples/demo_notebook.ipynb:2: [cell 3] 'json' 中不存在属性 'encoder_typo'

共发现 1 个致命、1 个警告、0 个提示。
```

`%matplotlib`、`!pip install` 这类魔术命令会被跳过，`%%bash` 整个 cell 不当作 Python。

### 再深一层：不只是「import 写错了」

AI 幻觉不止发生在 import 上，更常见的是**名字记串**：

```bash
$ python scripts/hallucination_check.py examples/demo_hallucinations.py

=== examples/demo_hallucinations.py ===
  🔴 [FATAL] examples/demo_hallucinations.py:8: 'collections.Mapping' 在 3.10 已移除，改用 collections.abc.Mapping
  🔴 [FATAL] examples/demo_hallucinations.py:13: 'datetime' 中不存在属性 'date.fromiso_format'
  🔴 [FATAL] examples/demo_hallucinations.py:18: 're.match' 没有参数 'patern'（它接受：pattern, string, flags）
  🟡 [WARNING] examples/demo_hallucinations.py:23: 参数名 'ensureascii' 可疑：签名里最接近的是 'ensure_ascii'（该函数接受 **kwargs，需人工确认）
```

- **H007 参数名**：拿真实函数签名对照。函数接受 `**kwargs` 时不武断，只在名字和真实参数「几乎一样」时提示。
- **H008 已移除 API**：内置 `pandas.DataFrame.append`、`numpy.float_`、`collections.Mapping` 等表，
  命中直接告诉你替代写法。方法级检测需要库已安装（否则先报 H001）。

再配合 VeriCode 的逻辑审查，还能发现：

- 🔴 `parse_user_data("")` 空字符串传进 `json.loads` 直接抛异常
- 🟡 下载后不检查状态码、不处理网络异常就写文件
- 🔴 文件名拼接用户输入，存在路径穿越风险
- 🔴 `DataFrame.append` 在 pandas 2.0 已移除（脚本查不出，标注为需人工核对）

---

## 和 mypy / ruff 是什么关系

不是替代，是补位。VeriCode 不需要类型存根，直接问解释器「这个属性到底在不在」：

| 场景 | mypy | VeriCode |
|------|------|----------|
| 标准库里拼错属性（`os.path_join`） | ✅ | ✅ |
| 第三方库没有类型存根（`requests.get_json`） | ❌ 常被 `ignore_missing_imports` 放行 | ✅ |
| 已移除的标准库模块（`distutils`） | ⚠️ 要配 `python_version` | ✅ 直接报「3.12 已移除」 |
| 方法被版本移除（`df.append`） | ⚠️ 依赖存根版本 | ❌ 交给 LLM 人工核查 |
| 不装依赖、拿到一段代码就跑 | ⚠️ 需要环境 | ✅ |

结论：**用 VeriCode 拦住「不存在的东西」，用 ruff / bandit / mypy 保证风格与安全，用 LLM 判断逻辑。**

---

## 设计取舍（诚实披露）

1. **「不存在」和「未安装」脚本分不清**：在没装 `requests` 的环境里，`import requests` 也会被标出，
   所以措辞是「不存在**或**未安装」，级别为 warning，不是 fatal。
   建议在项目自己的虚拟环境里跑（先 `pip install -r requirements.txt`）。
2. **只查 import / 属性，不查方法调用**：`pd.DataFrame(...).append(...)` 这类「方法被移除」的问题
   静态 AST 判断不了，交给 LLM 人工核查——这也是「双引擎」的意义。
3. **不执行被审查的代码**：本地项目模块会被识别并跳过，只有环境里已安装的第三方 / 标准库才会被
   `import` 以核对属性。所以审查 AI 生成的陌生项目是安全的。
4. **可选依赖不算错**：`try: import ujson except ImportError` 是正常写法，只给 🔵 提示。
5. **宁可漏报，不误报**：以下几类一律跳过——本地模块、被局部变量遮蔽的模块名、
   `if sys.platform` / `sys.version_info` 条件分支、`hasattr` / `getattr` 探针、
   `try/except AttributeError` 兜底、私有属性（`os._name`）、Windows-only API。
   在 pip 源码（400 个文件）上，这套规则把误报从 46 个压到 10 个，剩下的是该解释器上真会崩的 distutils。
6. **每个结论都有置信度**：`--json` / `--sarif` 输出里带 `confidence`。
   H001（未安装 vs 不存在）和 `**kwargs` 近名提示是 `medium`，其余是 `high`。

> 遇到误报请用 issue 模板提交，附最小复现代码——**误报比漏报更影响可用性**，
> 每条都会变成测试用例。

---

## 目录结构

```
vericode-review/
├── SKILL.md                        # skill 定义：定位、幻觉清单、审查流程、输出格式
├── INSTALL.md                      # 安装说明（含让 AI 装的话术）
├── install.py                      # 安装器：自动检测 skills 目录
├── scripts/
│   ├── gate.py                     # 闸门：证伪 → 修复 → 复验（PASS/BLOCK）
│   ├── fix.py                      # 安全修复：只改确定的部分
│   ├── hallucination_check.py      # AST 幻觉检测（零依赖，H001–H009）
│   ├── static_scan.py              # 静态扫描（ruff/bandit/mypy/pip-audit）
│   └── report.py                   # 一键生成 markdown 报告
├── tests/
│   ├── test_hallucination_check.py # 幻觉检测 / 精度：60 个用例
│   ├── test_notebook.py            # notebook 支持：11 个用例
│   ├── test_diff.py                # diff 模式：9 个用例
│   ├── test_fix.py                 # 自动修复：17 个用例
│   ├── test_gate.py                # 闸门：9 个用例
│   ├── test_install.py             # 安装器：11 个用例
│   └── test_tools.py               # 扫描 / 报告：9 个用例
├── docs/
│   ├── demo.svg                    # README 演示动画
│   └── make_demo_svg.py            # 用真实输出重新生成演示
├── examples/
│   ├── demo_bug.py                 # 单文件埋雷示例
│   ├── demo_hallucinations.py      # 参数名 / 已移除 API 示例
│   ├── demo_fixable.py             # 可自动修复的示例
│   ├── demo_notebook.ipynb         # notebook 示例（跨 cell 检查）
│   └── demo_project/               # 多文件项目示例（本地模块不误报）
├── .github/workflows/
│   ├── vericode.yml                # 接入你仓库的 CI 示例（含 SARIF 上传）
│   └── test.yml                    # 本项目自测（3.10 / 3.12 / 3.13）
├── .pre-commit-hooks.yaml          # pre-commit 钩子
├── .github/ISSUE_TEMPLATE/         # 误报 / 漏报模板
├── CHANGELOG.md
└── README.md
```

---

## 跑测试

```bash
python -m unittest discover -s tests -v
```

---

## 接入你的工作流

1. **手动**：AI 生成代码后跑 `python scripts/gate.py <file> --fix --write`（要存档报告时再用 `report.py`）
2. **CI**：把 `.github/workflows/vericode.yml` 复制到你的仓库，PR 自动审查
3. **只看改动**：`--diff origin/main`（或 `--diff-file changes.diff`），PR 里只报这次改到的行
4. **Code Scanning**：CI 里 `--sarif > vericode.sarif` 再上传，问题会直接标在 PR 的代码行上
5. **pre-commit**：commit 前就拦住，`.pre-commit-config.yaml` 里加：

```yaml
repos:
  - repo: https://github.com/Zmjjkk0611/vericode-review
    rev: v0.6.0
    hooks:
      - id: vericode-review
```

6. **当 skill 用**：把整个目录放进 Claude Skills / 你的 Agent 的 skills 目录，
   之后说「审查这段 AI 代码」即可触发
7. **强制每个 AI 改动都过闸门**：在项目的 `AGENTS.md` / `CLAUDE.md` 里写一行约定：

```markdown
任何代码修改完成后，必须运行 `python scripts/gate.py <改动目录> --fix --write`；
BLOCK 状态不得提交，并把 gate 输出作为交付证据。
```

---

## English TL;DR

VeriCode Review reviews **AI-generated Python** by checking whether the code is *real*:
modules, `from ... import` symbols and attribute chains (`os.path_join`) are verified
against the actual interpreter, and imports of modules removed from the stdlib
(`distutils`, `telnetlib`, PEP 594) are flagged with the version that removed them.

- Zero dependencies — pure stdlib AST — 126 unit tests; handles `.py` and `.ipynb`
- One-command gate: `python scripts/gate.py <path> --fix --write` (verify → repair → re-verify)
- Install by prompt: tell your agent to follow [INSTALL.md](INSTALL.md), or `python3 install.py`
- No false positives on your own project modules or optional `try/except` imports
- `python scripts/hallucination_check.py <path> [--json|--sarif] [--fail-on fatal]`
- Optional second engine: ruff / bandit / mypy / pip-audit
- SARIF output for GitHub Code Scanning, plus a pre-commit hook

---

## 许可

MIT
