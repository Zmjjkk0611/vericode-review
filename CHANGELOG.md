# Changelog

## v0.6.0

### 新增：一条话术让 AI 自己安装

- `install.py`：自动检测 Claude Code / Codex / Cursor / DeepSeek Harness 的 skills 目录，
  复制技能、写安装清单（`.vericode-install.json`）、装完跑自检。
  支持 `--target auto|all|dsh|claude|codex|cursor`、`--dest`、`--list`、
  `--uninstall`、`--dry-run`、`--force`。
- `INSTALL.md`：给 AI 执行的步骤 + 中英文安装话术 + 升级/卸载/无 git 场景。
- README 增加「安装」章节：让 AI 装（可直接复制的话术）与手动装。

### 测试

- 新增 `tests/test_install.py`（11），共 126 个用例。
- 安装器自检不会跑安装器自己的测试，避免递归。

## v0.5.0

### 新增：闭环闸门（生成 → 证伪 → 修复 → 复验）

- **`scripts/gate.py`**：一条命令跑完「检测 → 自动修 → 复验 → PASS/BLOCK」，
  退出码可直接当 CI 闸门；`--fix` 预览、`--fix --write` 落盘。
- **`scripts/fix.py`**：只做确定性修复，默认只出 unified diff、不写盘。
  覆盖三类：`collections` 搬家、`numpy` 移除属性改名、关键字参数名与真实签名高度相似。
  其余一律不猜（编造的库 / 函数、本地缺失符号、方法级移除只报告）。
- SKILL.md 增加**强制闸门**章节：AI 生成或修改代码后，交付前必须跑 gate；
  BLOCK 状态不许说「已完成」，并把 gate 结果作为交付证据。

### 测试

- 新增 `tests/test_fix.py`（17）与 `tests/test_gate.py`（9），共 115 个用例。
- 新增 `examples/demo_fixable.py`。

## v0.4.0

### 新增：更深一层的幻觉检测

- **H007 调用参数名**：解析真实函数签名。函数没有这个参数 → 致命；
  函数接受 `**kwargs` 时不武断，只在名字与真实参数高度相似时提示（`ensureascii` vs `ensure_ascii`）。
- **H008 已移除 / 改名的库 API**：内置 numpy 2.0、pandas 2.0、标准库搬家等表，
  命中直接给替代写法；支持方法级（`pd.DataFrame(...).append(...)`），前提是库已安装。
- **H009 本地模块符号**：跨文件静态索引项目自己的模块，
  `from utils import slugify` 而 `utils.py` 里没有 → 直接报（不执行被审查代码）。
- **diff 模式**：`--diff <base>` / `--diff-file <unified.diff>`，PR 场景只报改动行。

### 新增：精度治理（宁可漏报，不误报）

- 变量遮蔽（`stat = os.stat(p)` 后 `stat.st_size`）不再误报
- `if sys.platform` / `sys.version_info` 条件分支 → 降为 🔵 提示
- `hasattr` / `getattr` 探针、`try/except AttributeError` 兜底 → 跳过
- 私有属性（`os._name`）、Windows-only / PyPy-only 属性 → 跳过
- 默认跳过 `site-packages`、`.venv`、`node_modules` 等依赖目录
- 在 pip 源码（400 文件）上：误报 46 → 10（剩下的是该解释器上真会崩的 distutils）

### 新增：可核查性

- 每条结论带 `confidence`（`high` / `medium`），`medium` 不允许当致命结论用
- `--stats` 输出扫描耗时与吞吐（真实语料实测 ~220 文件/秒）
- 一次 AST 遍历替代 6 次，扫描速度约 2×

### 文档

- SKILL.md 重写为「先证伪，再评审」方法论：范围控制、证据纪律、置信度、评论预算、反模式
- 新增 `examples/demo_hallucinations.py`、`examples/demo_notebook.ipynb`

### 测试

- 89 个纯标准库单元测试（幻觉与精度 60 / notebook 11 / diff 9 / 扫描与报告 9）

## v0.3.0

### 新增

- **Jupyter notebook 支持**：分析 `.ipynb` 的 code cell，import 可跨 cell 追踪；
  魔术命令（`%matplotlib`、`!pip`）自动跳过，`%%bash` 等非 Python cell 忽略。
- **H006 已移除标准库检测**：`distutils`（3.12）、`telnetlib` 等 PEP 594 模块，
  按当前解释器版本报告「已移除」或「将移除」。
- **SARIF 2.1.0 输出**（`--sarif`）：可直接上传 GitHub Code Scanning，问题标在 PR 代码行上。
- **pre-commit 钩子**（`.pre-commit-hooks.yaml`）：commit 前拦截。
- `--version`；`--json` / `--sarif` 互斥。

### 修复

- 多文件项目里 `import myapp.utils` 被误报为幻觉——现在会识别并跳过本地模块，
  且**不执行被审查的代码**。
- `import urllib.request` 后的 `urllib.request.urlopen` 被误报（子模块未提前 import）。
- `try: import ujson except ImportError` 这类可选依赖被当成错误——降为 🔵 提示。
- `if TYPE_CHECKING:` 里的导入被当成运行时依赖——同样降为提示。

### 变更

- 属性访问现在也参与检查（H003），不再只看 import 语句。
- `static_scan.py` 在有工具报错时返回 1，CI 可真正拦截（`--no-fail` 可关闭）。
- `report.py` 报告顶部增加结论与计数，致命问题直接给出「不建议合入」。

### 测试

- 57 个纯标准库单元测试（幻觉 32 / notebook 11 / 扫描与报告 14）。

## v0.1.0

- 首个版本：AST 幻觉检测（H001/H002）、静态扫描包装、markdown 报告、示例与 CI 示例。
