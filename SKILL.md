---
name: vericode-review
description: 审查 AI 生成的代码，先证伪再评审——验证 import / from-import / 属性访问 / 调用参数是否真实存在（H001–H009），再检查逻辑与安全，输出可落地修复。当用户提交 AI 生成的代码、说「审查/检查/质检 AI 代码」、或 AI 生成代码后需要把关时使用。Falsification-first review for AI-generated code: verify that imported modules, symbols, attributes and keyword arguments actually exist before judging style or logic.
---

# VeriCode Review

> AI 写的代码，先过我这关。

本 skill 只做一件多数审查者不做的事：**证明代码里引用的东西是否真实存在**。
风格和命名有大把工具在管；「这个函数根本不存在」没人管，而它恰恰是 AI 代码最常见的死法。

## 强制闸门：生成即审查（最高优先级）

**只要本次会话生成或修改了代码，交付前必须跑闸门：**

```bash
python scripts/gate.py <本次改动的文件或目录>
```

- 退出码 `1`（BLOCK）= **不许说「已完成」**，先修
- 能确定修的跑 `--fix --write`，它会自动改并复验
- 修不了的（编造的库 / 函数、本地缺失符号）逐条按五件套给建议
- 把 gate 的 PASS 或剩余问题作为交付证据贴出来

这条规则优先于本文档其他内容——审查不是"用户要求才做"，而是 AI 代码的必经工序。

## 何时使用

- 用户说「审查 / 检查 / 质检这段 AI 代码」
- AI 刚生成一段代码，合入前需要把关
- 用户怀疑代码「看着对但跑不通」

## 方法论：先证伪，再评审

普通审查问「这段代码好不好」——主观、容易变成风格警察。
VeriCode 先问「这段代码里有哪些东西根本不存在」——客观、能用命令证明。

**审查者自己也不许幻觉。** 任何「某 API 不存在 / 参数不对」的结论，必须由
`hallucination_check.py` 的实际输出支撑；**不许凭记忆断言**。脚本没覆盖到的，
明确标注「需人工核实」，不许写成结论。

## 审查顺序（不要跳步）

1. **证伪**：跑脚本，确认代码引用的模块 / 符号 / 属性 / 参数是否真实存在
2. **安全**：注入、密钥、路径穿越、反序列化
3. **逻辑**：边界值、异常路径、竞态、类型混淆
4. **性能 / 风格**：只有在 1–3 都干净时才提，且必须能指出具体行

> 第 1 步有致命问题时，先让用户修；在幻觉代码上讨论命名没有意义。

## 范围控制

- 用户给了 **diff / PR**：用 `--diff <base>` 或 `--diff-file`，只审改动行及其直接影响。
- 不要在 diff 之外顺手审整个仓库——那会把 PR 淹没在存量问题里。
- **超过 ~400 行**的改动：先建议拆分再审查。大 diff 的审查质量必然崩塌。
- 用户没给范围：按目录跑脚本，人工只看脚本报出的文件。

## 自动化边界（脚本能做什么，不能做什么）

| 编号 | 检测项 | 谁负责 |
|------|--------|--------|
| `H001` | 模块不存在 / 未安装 | ✅ 脚本（medium 置信度） |
| `H002` | `from X import Y` 中 Y 不存在 | ✅ 脚本 |
| `H003` | 属性访问不存在（`os.path_join`、`datetime.date.fromiso_format`） | ✅ 脚本 |
| `H004` | 可选依赖 / 平台或版本条件分支 | ✅ 脚本（🔵 提示，不算错） |
| `H005` | `TYPE_CHECKING` 里的导入 | ✅ 脚本（🔵 提示） |
| `H006` | 已从标准库移除（`distutils`、`telnetlib`） | ✅ 脚本 |
| `H007` | 调用参数名不存在（`ensureascii` vs `ensure_ascii`） | ✅ 脚本（`**kwargs` 时只提示） |
| `H008` | 库 API 已移除 / 改名（`DataFrame.append`、`collections.Mapping`） | ✅ 脚本（库需已安装） |
| `H009` | 本地模块中没有这个符号（`from utils import 不存在`） | ✅ 脚本（静态索引，不执行） |
| — | 方法被版本移除但无法解析接收者、参数个数、签名语义、注释与代码不一致 | ❌ LLM 人工核查 |

脚本**不执行被审查的代码**：本地模块只做静态符号索引（用于 H009），不会被 import；
只有环境里已安装的第三方 / 标准库才会被导入核对。

## 流程

```bash
# 0. 闸门：证伪 → 自动修 → 复验（日常首选）
python scripts/gate.py <file|dir> [--fix --write]

# 1. 只证伪（零依赖）
python scripts/hallucination_check.py <file|dir> [--json|--sarif]
python scripts/hallucination_check.py <file|dir> --diff origin/main   # 只报改动行

# 2. 客观工具（可选，没装则自动跳过）
python scripts/static_scan.py <file|dir>

# 3. 一键报告
python scripts/report.py <file|dir> -o vericode-report.md
```

然后人工完成第 2–4 步。用脚本输出作为证据，不要复述一遍脚本结论就交差——
脚本只回答「存在吗」，你还要回答「用对了吗」。

`gate.py` 能自动修的范围（其余一律不猜）：`collections` 搬家、`numpy` 移除属性改名、
关键字参数名与真实签名高度相似。改完它会再跑一遍，剩多少致命一目了然。
另外两个命令：`fix.py` 只出补丁（默认不写盘），`report.py` 生成 markdown 报告。

## 输出格式

每个问题一行标题 + 五件套，**必须带证据**：

```
🔴 [致命] path/to/file.py:42  json.dumps 的参数名写错了
   类别：幻觉（H007）
   证据：python scripts/hallucination_check.py x.py
         → 'json.dumps' 没有参数 'ensureascii'（它接受：ensure_ascii, ...）
   原因：AI 把 ensure_ascii 记成了 ensureascii，运行时 TypeError
   风险：序列化路径稳定崩溃；若在请求处理里，表现为 500
   修复：json.dumps(payload, ensure_ascii=False)
   验证：python -c "import json; json.dumps({}, ensureascii=False)"  # 应报 TypeError
```

- 严重级别：🔴 运行即崩 / 幻觉 / 安全；🟡 边界、异常路径；🔵 可维护性
- 置信度：`high` 才允许标 🔴；`medium`（如 H001「未安装」）必须写明不确定性
- **预算：一次最多 10 条**。超过说明代码需要重写而不是逐条批注，直接建议重写

## 反模式（出现任何一条，这次审查就是失败的）

- ❌ **复述脚本**：把脚本输出贴一遍当审查结论，不判断「用对了吗」
- ❌ **无行号结论**：「这里逻辑可能有问题」——指哪一行？说不出就是无效评论
- ❌ **凭记忆断言 API**：「我记得这个函数没有这个参数」——跑脚本，别猜
- ❌ **风格警察**：20 条评论里 18 条在讲引号，却漏了一个空指针
- ❌ **性能臆测**：没有数据就说「这个循环可能慢」
- ❌ **顺手 LGTM**：给幻觉代码放行，只因为「看起来挺专业」
- ❌ **过度断言**：把 H001 的「未安装」写成「不存在」——措辞必须和置信度一致

## 最后给结论

- 整体可信度：高 / 中 / 低（依据：致命数、是否可运行、是否有测试）
- 是否建议合入：是 / 否 + 一句话理由
- 如果只有 🔵 级别问题，明确说「可以合入，以下是可选优化」
