#!/usr/bin/env python3
"""VeriCode 安全修复器。

只做「确定能改对」的修复，其余一律不猜：

    H008  collections 搬家          collections.Mapping -> collections.abc.Mapping
    H008  numpy 移除属性改名        np.float_ -> np.float64
    H007  关键字参数名高度相似       ensureascii= -> ensure_ascii=

默认只打印 unified diff，加 ``--write`` 才落盘。改完请再跑一次
``hallucination_check.py`` 复验（gate.py 会自动做这件事）。

用法:
    python fix.py <file|dir> [--write]
"""
from __future__ import annotations

import argparse
import ast
import difflib
import inspect
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import hallucination_check as hc  # noqa: E402

# collections 里被搬到 collections.abc 的名字
_COLLECTIONS_ABC = {
    "Mapping",
    "MutableMapping",
    "Sequence",
    "MutableSequence",
    "Iterable",
    "Iterator",
    "Callable",
    "Set",
    "MutableSet",
    "Hashable",
    "Sized",
}

_PARAM_SIMILARITY = 0.85


@dataclass
class Edit:
    line: int
    start: int
    end: int
    replacement: str
    reason: str


def _maps(tree: ast.AST):
    """alias 名 -> 模块；from-import 绑定；被重新绑定的名字。"""
    aliases: dict[str, str] = {}
    from_imports: dict[str, tuple[str, list[str]]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                bound = alias.asname or alias.name.split(".", 1)[0]
                aliases[bound] = alias.name if alias.asname else alias.name.split(".", 1)[0]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            for alias in node.names:
                if alias.name != "*":
                    from_imports[alias.asname or alias.name] = (node.module, [alias.name])
    return aliases, from_imports, hc.collect_bound_names(list(ast.walk(tree)))


def _callable_path(func: ast.AST, aliases, from_imports, shadowed):
    if isinstance(func, ast.Name):
        if func.id in shadowed:
            return None
        entry = from_imports.get(func.id)
        return (entry[0], list(entry[1])) if entry else None
    if isinstance(func, ast.Attribute):
        if isinstance(func.value, ast.Call):
            base = _callable_path(func.value.func, aliases, from_imports, shadowed)
            return (base[0], [*base[1], func.attr]) if base else None
        chain = hc._attribute_chain(func)
        if chain is None:
            return None
        root, attrs = chain
        module = aliases.get(root)
        if module is None or root in shadowed:
            return None
        return module, attrs
    return None


def _module_move_edit(node: ast.ImportFrom, lines: list[str]) -> Edit | None:
    """from collections import Mapping -> from collections.abc import Mapping。"""
    if node.level != 0 or node.module != "collections":
        return None
    names = [a.name for a in node.names]
    if not names or any(name not in _COLLECTIONS_ABC for name in names):
        return None  # 混合导入（还带 OrderedDict 等）需要人工拆
    line = lines[node.lineno - 1]
    segment = line[node.col_offset :]
    match = re.match(r"from\s+(collections)(\s+import\b)", segment)
    if match is None:
        return None
    start = node.col_offset + match.start(1)
    return Edit(node.lineno, start, start + len("collections"), "collections.abc", "H008 collections 搬家")


def _numpy_import_edits(node: ast.ImportFrom, lines: list[str]) -> list[Edit]:
    """from numpy import float_ -> from numpy import float64。"""
    if node.level != 0 or node.module != "numpy":
        return []
    edits: list[Edit] = []
    for alias in node.names:
        info = hc.REMOVED_APIS.get(("numpy", alias.name))
        if info is None:
            continue
        replacement = info[1]
        if not replacement.startswith("np.") or not replacement[3:].isidentifier():
            continue
        edits.append(
            Edit(
                alias.lineno,
                alias.col_offset,
                alias.col_offset + len(alias.name),
                replacement[3:],
                f"H008 numpy.{alias.name} 改名",
            )
        )
    return edits


def _attribute_edit(node: ast.Attribute, aliases, shadowed) -> Edit | None:
    if node.lineno != node.end_lineno:
        return None  # 跨行不自动改
    chain = hc._attribute_chain(node)
    if chain is None:
        return None
    root, attrs = chain
    module = aliases.get(root)
    if module is None or root in shadowed:
        return None
    info = hc.REMOVED_APIS.get((module, *attrs))
    if info is None:
        return None
    replacement = info[1]
    if module == "collections" and replacement.startswith("collections."):
        new_text = root + replacement[len("collections") :]
    elif module == "numpy" and replacement.startswith("np.") and replacement[3:].isidentifier():
        new_text = f"{root}.{replacement[3:]}"
    else:
        return None  # pandas 这类给的是表达式，不能机械替换
    return Edit(node.lineno, node.col_offset, node.end_col_offset, new_text, f"H008 {module} 已移除 API")


def _keyword_edit(node: ast.Call, ctx, aliases, from_imports, shadowed) -> Edit | None:
    if not node.keywords:
        return None
    path = _callable_path(node.func, aliases, from_imports, shadowed)
    if path is None:
        return None
    module, attrs = path
    if ctx.is_local(module) or not hc.module_exists(ctx, module):
        return None
    target = hc.resolve_object(ctx, module, attrs)
    if target is None or not callable(target) or inspect.ismodule(target):
        return None
    if getattr(target, "__wrapped__", None) is not None:
        return None
    try:
        signature = inspect.signature(target)
    except (TypeError, ValueError):
        return None
    params = [
        name
        for name, param in signature.parameters.items()
        if param.kind
        not in (inspect.Parameter.VAR_KEYWORD, inspect.Parameter.VAR_POSITIONAL)
        and name not in {"self", "cls"}
    ]
    for keyword in node.keywords:
        if keyword.arg is None or keyword.arg in signature.parameters:
            continue
        close = difflib.get_close_matches(
            keyword.arg, params, n=2, cutoff=_PARAM_SIMILARITY
        )
        if len(close) != 1:
            continue  # 没有候选或有歧义，交给人
        return Edit(
            keyword.lineno,
            keyword.col_offset,
            keyword.col_offset + len(keyword.arg),
            close[0],
            f"H007 参数名 {keyword.arg} -> {close[0]}",
        )
    return None


def plan_file(path: Path, ctx) -> tuple[str, list[Edit]]:
    """返回 (原文本, 待应用的编辑)。语法错误时返回 (文本, [])。"""
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return "", []
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError:
        return source, []

    lines = source.splitlines(keepends=True)
    aliases, from_imports, shadowed = _maps(tree)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    edits: list[Edit] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            move = _module_move_edit(node, lines)
            if move is not None:
                edits.append(move)
            else:
                edits.extend(_numpy_import_edits(node, lines))
        elif isinstance(node, ast.Attribute):
            parent = parents.get(node)
            if isinstance(parent, ast.Attribute) and parent.value is node:
                continue  # 只改最长的链
            edit = _attribute_edit(node, aliases, shadowed)
            if edit is not None:
                edits.append(edit)
        elif isinstance(node, ast.Call):
            edit = _keyword_edit(node, ctx, aliases, from_imports, shadowed)
            if edit is not None:
                edits.append(edit)

    return source, edits


def apply_edits(source: str, edits: list[Edit]) -> str:
    lines = source.splitlines(keepends=True)
    by_line: dict[int, list[Edit]] = defaultdict(list)
    for edit in edits:
        if 1 <= edit.line <= len(lines):
            by_line[edit.line].append(edit)
    for lineno, items in by_line.items():
        line = lines[lineno - 1]
        for edit in sorted(items, key=lambda e: e.start, reverse=True):
            line = line[: edit.start] + edit.replacement + line[edit.end :]
        lines[lineno - 1] = line
    return "".join(lines)


def build_context(root: Path) -> hc.Context:
    return hc.Context(
        root=root,
        local_names=hc.collect_local_names(root),
        local_files=hc.collect_local_modules(root),
    )


def fix_paths(targets: list[Path], write: bool) -> tuple[int, int, list[str]]:
    """返回 (改动文件数, 改动处数, diff 文本列表)。"""
    changed_files = 0
    total_edits = 0
    diffs: list[str] = []
    for target in targets:
        root = (target if target.is_dir() else target.parent).resolve()
        ctx = build_context(root)
        for path in hc.iter_python_files(target):
            if path.suffix != ".py":
                continue
            source, edits = plan_file(path, ctx)
            if not edits:
                continue
            updated = apply_edits(source, edits)
            if updated == source:
                continue
            changed_files += 1
            total_edits += len(edits)
            try:
                display = str(path.relative_to(Path.cwd()))
            except ValueError:
                display = str(path).lstrip("/")
            diff = "".join(
                difflib.unified_diff(
                    source.splitlines(keepends=True),
                    updated.splitlines(keepends=True),
                    fromfile=f"a/{display}",
                    tofile=f"b/{display}",
                )
            )
            diffs.append(diff)
            if write:
                path.write_text(updated, encoding="utf-8")
    return changed_files, total_edits, diffs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="VeriCode 安全修复（只改确定的部分）")
    parser.add_argument("targets", nargs="+", metavar="target")
    parser.add_argument("--write", action="store_true", help="真正写回文件（默认只打印 diff）")
    args = parser.parse_args(argv)

    targets = [Path(t) for t in args.targets]
    for target in targets:
        if not target.exists():
            print(f"路径不存在: {target}", file=sys.stderr)
            return 2

    files, edits, diffs = fix_paths(targets, write=args.write)
    for diff in diffs:
        print(diff, end="" if diff.endswith("\n") else "\n")
    if files == 0:
        print("✅ 没有可自动修复的问题（其余需要人工判断）。")
        return 0
    verb = "已修复" if args.write else "可修复"
    print(f"{verb} {edits} 处，涉及 {files} 个文件。")
    if not args.write:
        print("提示：加 --write 才会写回；改完请跑 hallucination_check.py 复验。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
