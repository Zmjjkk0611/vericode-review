# 安装 VeriCode Review

> 你可以自己装，也可以把下面这句话直接丢给你的 AI，让它装。

## 一、让 AI 装（推荐）

把整段话复制给你的 AI（Claude Code / Codex / Cursor / DeepSeek Harness 都行）：

**中文话术**

```
帮我把这个 skill 装到本地：
https://github.com/Zmjjkk0611/vericode-review

按仓库里的 INSTALL.md 操作：
1. git clone 到临时目录
2. 运行 python3 install.py --target auto（自动检测我的客户端）
3. 运行 python3 install.py --list 确认装到哪
4. 进入安装目录跑一次自检：python3 scripts/gate.py examples/demo_project
   （它应该报 4 个致命并返回退出码 1，这是示例代码，属于正常）
5. 把安装路径和自检结果告诉我，别改我项目里的任何文件
```

**English**

```
Install this skill locally:
https://github.com/Zmjjkk0611/vericode-review

Follow INSTALL.md in the repo:
1. git clone into a temp dir
2. run `python3 install.py --target auto` (auto-detects my client)
3. run `python3 install.py --list` to confirm the path
4. run the self-check in the installed dir: `python3 scripts/gate.py examples/demo_project`
   (it should report 4 fatal findings and exit 1 — that demo code is intentionally broken)
5. report the install path and self-check result; don't touch any of my project files
```

## 二、手动装

```bash
git clone --depth 1 https://github.com/Zmjjkk0611/vericode-review /tmp/vericode-review
cd /tmp/vericode-review
python3 install.py                 # 自动检测已存在的 skills 目录
python3 install.py --list          # 确认装到了哪
```

想装到指定客户端：

```bash
python3 install.py --target dsh     # DeepSeek Harness   ~/.dsh/skills
python3 install.py --target claude  # Claude Code        ~/.claude/skills
python3 install.py --target codex   # Codex / 通用 agent ~/.agents/skills
python3 install.py --target cursor  # Cursor             ~/.cursor/skills
python3 install.py --target all     # 全部
```

自定义目录：

```bash
python3 install.py --dest ~/my-skills
```

## 三、装到哪

| target | 目录 | 说明 |
|--------|------|------|
| `dsh` | `~/.dsh/skills/vericode-review` | DeepSeek Harness |
| `claude` | `~/.claude/skills/vericode-review` | Claude Code |
| `codex` | `~/.agents/skills/vericode-review` | Codex / 通用 agent |
| `cursor` | `~/.cursor/skills/vericode-review` | Cursor |

`--target auto`（默认）会装到**已经存在**的目录；一个都不存在时装到 Claude Code。
安装器只写 `vericode-review/` 这一个子目录，并留下 `.vericode-install.json`
（记录版本和时间），不会动你的其它技能。

## 四、验证装好了

```bash
cd ~/.dsh/skills/vericode-review      # 换成你的路径
python3 -m unittest discover -s tests  # 126 个测试
python3 scripts/gate.py examples/demo_project
```

`gate.py` 对示例代码应输出 `BLOCK`、4 个致命问题，退出码 1——**这是对的**，
示例本来就是故意写坏的。换成你自己的代码就是真实结论。

## 五、安装后怎么用

在 AI 里直接说：

- 「审查这段 AI 代码」
- 「检查一下这个文件有没有幻觉」
- 「用 VeriCode 过一遍」

或者自己跑：

```bash
python3 scripts/gate.py path/to/file.py --fix --write
python3 scripts/hallucination_check.py path/to/dir --json
```

如果客户端没有立刻识别新技能，**新开一个会话**（技能目录通常在新会话时加载）。

## 六、升级 / 卸载

```bash
# 升级：重新跑一次安装即可（整份替换，不清空别的技能）
python3 install.py --target auto

# 卸载
python3 install.py --uninstall --target all
```

## 七、没有 git 怎么办

在 GitHub 页面点 **Code → Download ZIP**，解压后进入目录：

```bash
python3 install.py --target auto
```

## 八、常见问题

- **没有 `python3`**：把命令里的 `python3` 换成 `python`。
- **提示 `目标已存在且不是 VeriCode 安装目录`**：那个目录里有别的东西，
  确认要覆盖再加 `--force`。
- **权限错误**：检查目标目录是否可写；也可以 `--dest` 换一个位置。
- **装完没反应**：新开会话 / 重启客户端后再试。
