#!/usr/bin/env python3
"""VeriCode 幻觉检测器。

用 Python 标准库 AST 验证代码里 import 的模块 / API / 属性是否真实存在，
找出 AI 幻觉出来的 API 和库。零第三方依赖。

能查出六类问题：
    H001  模块不存在（或未安装）    import 了一个编造出来的库
    H002  from X import Y 中 Y 不存在
    H003  属性访问不存在            import os 后写 os.path_join(...)
    H004  可选依赖（try/except 兜底，不算错，仅提示）
    H005  类型检查期导入（TYPE_CHECKING，运行时不执行，仅提示）
    H006  已被标准库移除的模块      import distutils（3.12 起移除）

安全边界：**不执行被审查的代码**。本地项目模块会被识别并直接跳过，
只有已安装在环境里的模块才会被 import 以核对属性。

用法:
    python hallucination_check.py <file|dir> [<file|dir> ...] [--json|--sarif] [--fail-on ...]

退出码:
    0  没有达到阈值的发现
    1  有达到阈值的发现
    2  用法错误
"""
from __future__ import annotations

import argparse
import ast
import difflib
import importlib
import importlib.util
import inspect
import json
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

VERSION = "0.6.0"

FATAL = "fatal"
WARNING = "warning"
INFO = "info"

_SEVERITY_RANK = {INFO: 0, WARNING: 1, FATAL: 2}
_SEVERITY_ICON = {FATAL: "🔴", WARNING: "🟡", INFO: "🔵"}

# 这些异常处理器意味着「这个 import 允许失败」
_IMPORT_ERROR_NAMES = {"ImportError", "ModuleNotFoundError", "Exception", "BaseException"}
# 视为「只在类型检查期存在」的判断
_TYPE_CHECK_NAMES = {"TYPE_CHECKING"}

_SUPPRESS_MARKERS = ("# vericode: ignore", "#vericode:ignore", "# noqa: vericode")

# 已被 Python 标准库移除的模块：名字 -> (移除版本, 依据)
# AI 训练数据里这些模块大量存在，生成的代码拿到新解释器上会直接 ImportError。
REMOVED_STDLIB: dict[str, tuple[tuple[int, int], str]] = {
    # Python 3.12
    "distutils": ((3, 12), "PEP 632"),
    "imp": ((3, 12), "PEP 594"),
    "asynchat": ((3, 12), "PEP 594"),
    "asyncore": ((3, 12), "PEP 594"),
    "smtpd": ((3, 12), "PEP 594"),
    # Python 3.13（PEP 594 批量移除）
    "aifc": ((3, 13), "PEP 594"),
    "audioop": ((3, 13), "PEP 594"),
    "cgi": ((3, 13), "PEP 594"),
    "cgitb": ((3, 13), "PEP 594"),
    "chunk": ((3, 13), "PEP 594"),
    "crypt": ((3, 13), "PEP 594"),
    "imghdr": ((3, 13), "PEP 594"),
    "lib2to3": ((3, 13), "PEP 594"),
    "mailcap": ((3, 13), "PEP 594"),
    "msilib": ((3, 13), "PEP 594"),
    "nis": ((3, 13), "PEP 594"),
    "nntplib": ((3, 13), "PEP 594"),
    "ossaudiodev": ((3, 13), "PEP 594"),
    "pipes": ((3, 13), "PEP 594"),
    "sndhdr": ((3, 13), "PEP 594"),
    "spwd": ((3, 13), "PEP 594"),
    "sunau": ((3, 13), "PEP 594"),
    "telnetlib": ((3, 13), "PEP 594"),
    "uu": ((3, 13), "PEP 594"),
    "xdrlib": ((3, 13), "PEP 594"),
}

# 知名库中被移除 / 改名的 API：(模块, 属性...或类, 方法) -> (版本, 替代方案)
# 只收录确定的信息；命中时给出「换什么」，这是 AI 最常编错的一类。
REMOVED_APIS: dict[tuple[str, ...], tuple[str, str]] = {
    # --- Python 标准库搬家 ---
    ("collections", "Mapping"): ("3.10", "collections.abc.Mapping"),
    ("collections", "MutableMapping"): ("3.10", "collections.abc.MutableMapping"),
    ("collections", "Sequence"): ("3.10", "collections.abc.Sequence"),
    ("collections", "MutableSequence"): ("3.10", "collections.abc.MutableSequence"),
    ("collections", "Iterable"): ("3.10", "collections.abc.Iterable"),
    ("collections", "Iterator"): ("3.10", "collections.abc.Iterator"),
    ("collections", "Callable"): ("3.10", "collections.abc.Callable"),
    ("collections", "Set"): ("3.10", "collections.abc.Set"),
    ("collections", "MutableSet"): ("3.10", "collections.abc.MutableSet"),
    ("collections", "Hashable"): ("3.10", "collections.abc.Hashable"),
    ("collections", "Sized"): ("3.10", "collections.abc.Sized"),
    ("asyncio", "coroutine"): ("3.11", "async def / asyncio.to_thread"),
    ("inspect", "getargspec"): ("3.11", "inspect.getfullargspec"),
    ("inspect", "formatargspec"): ("3.11", "inspect.formatargspec 已无替代"),
    ("pkgutil", "ImpImporter"): ("3.12", "importlib.machinery"),
    ("pkgutil", "ImpLoader"): ("3.12", "importlib.machinery"),
    # --- numpy 2.0 ---
    ("numpy", "float_"): ("2.0", "np.float64"),
    ("numpy", "complex_"): ("2.0", "np.complex128"),
    ("numpy", "string_"): ("2.0", "np.bytes_"),
    ("numpy", "unicode_"): ("2.0", "np.str_"),
    ("numpy", "NaN"): ("2.0", "np.nan"),
    ("numpy", "NAN"): ("2.0", "np.nan"),
    ("numpy", "Inf"): ("2.0", "np.inf"),
    ("numpy", "Infinity"): ("2.0", "np.inf"),
    ("numpy", "infty"): ("2.0", "np.inf"),
    ("numpy", "mat"): ("2.0", "np.asmatrix"),
    ("numpy", "alltrue"): ("2.0", "np.all"),
    ("numpy", "sometrue"): ("2.0", "np.any"),
    ("numpy", "cumproduct"): ("2.0", "np.cumprod"),
    ("numpy", "product"): ("2.0", "np.prod"),
    ("numpy", "round_"): ("2.0", "np.round"),
    ("numpy", "msort"): ("2.0", "np.sort"),
    ("numpy", "set_string_function"): ("2.0", "np.set_printoptions"),
    ("numpy", "deprecate"): ("2.0", "warnings.warn"),
    ("numpy", "deprecate_with_doc"): ("2.0", "warnings.warn"),
    # --- pandas 2.0 ---
    ("pandas", "DataFrame", "append"): ("2.0", "pd.concat([df1, df2])"),
    ("pandas", "Series", "append"): ("2.0", "pd.concat([s1, s2])"),
    ("pandas", "DataFrame", "iteritems"): ("2.0", "df.items()"),
    ("pandas", "Series", "iteritems"): ("2.0", "s.items()"),
    ("pandas", "DataFrame", "lookup"): ("2.0", "df.loc / df.melt"),
    ("pandas", "DataFrame", "swapaxes"): ("2.0", "df.transpose()"),
    ("pandas", "Series", "swapaxes"): ("2.0", "s.transpose()"),
    ("pandas", "Int64Index"): ("2.0", "pd.Index"),
    ("pandas", "Float64Index"): ("2.0", "pd.Index"),
    ("pandas", "UInt64Index"): ("2.0", "pd.Index"),
    ("pandas", "Panel"): ("0.25", "xarray"),
    ("pandas", "np"): ("1.0", "import numpy as np"),
}

# SARIF / 文档用：规则编号 -> (短名, 标题, 默认级别)
RULE_META: dict[str, tuple[str, str, str]] = {
    "H001": ("hallucinated-module", "模块不存在或未安装", WARNING),
    "H002": ("hallucinated-import", "from X import Y 中 Y 不存在", FATAL),
    "H003": ("hallucinated-attribute", "属性访问不存在", FATAL),
    "H004": ("optional-dependency", "可选依赖未安装（有兜底）", INFO),
    "H005": ("type-checking-import", "仅类型检查期存在的导入", INFO),
    "H006": ("removed-stdlib-module", "模块已从标准库移除", FATAL),
    "H007": ("unknown-keyword-argument", "函数没有这个参数", FATAL),
    "H008": ("removed-library-api", "库 API 已移除 / 改名", FATAL),
    "H009": ("missing-local-symbol", "本地模块中没有这个符号", FATAL),
    "E001": ("syntax-error", "语法错误", FATAL),
    "E002": ("read-error", "文件无法读取", FATAL),
}

_SARIF_LEVEL = {FATAL: "error", WARNING: "warning", INFO: "note"}


@dataclass
class Finding:
    severity: str
    path: str
    line: int
    code: str
    message: str

    @property
    def confidence(self) -> str:
        """结论的可信度：medium 表示存在「未安装 / **kwargs」等不确定性。"""
        if self.code == "H001":
            return "medium"  # 可能是幻觉，也可能只是没装
        if self.code == "H007" and self.severity == WARNING:
            return "medium"  # 函数接受 **kwargs，只能提示
        return "high"

    def to_dict(self) -> dict:
        return {
            "severity": self.severity,
            "confidence": self.confidence,
            "path": self.path,
            "line": self.line,
            "code": self.code,
            "message": self.message,
        }

    def __str__(self) -> str:
        icon = _SEVERITY_ICON.get(self.severity, "")
        return f"  {icon} [{self.severity.upper()}] {self.path}:{self.line}: {self.message}"


@dataclass
class Context:
    """一次分析所需的共享状态。"""

    root: Path
    local_names: set[str] = field(default_factory=set)
    local_files: dict[str, Path] = field(default_factory=dict)
    local_symbols: dict[str, set[str] | None] = field(default_factory=dict)
    check_attributes: bool = True
    _spec_cache: dict[str, bool] = field(default_factory=dict)
    _module_cache: dict[str, object | None] = field(default_factory=dict)

    def is_local(self, module: str) -> bool:
        return module.split(".", 1)[0] in self.local_names


# --------------------------------------------------------------------------- #
# 模块 / 属性存在性
# --------------------------------------------------------------------------- #
def collect_local_names(root: Path) -> set[str]:
    """收集目标目录下用户自己的模块名，避免把它们当成幻觉。"""
    names: set[str] = set()
    if (root / "__init__.py").is_file():
        names.add(root.name)  # 目标目录本身就是一个包
    try:
        entries = list(root.iterdir())
    except OSError:
        return names
    for entry in entries:
        try:
            if entry.is_file() and entry.suffix == ".py":
                names.add(entry.stem)
            elif entry.is_dir() and (entry / "__init__.py").is_file():
                names.add(entry.name)
        except OSError:
            continue
    return names


def collect_local_modules(root: Path) -> dict[str, Path]:
    """把项目内的 .py 映射成模块名（供跨文件符号检查）。"""
    modules: dict[str, Path] = {}
    prefix = [root.name] if (root / "__init__.py").is_file() else []
    for path in root.rglob("*.py"):
        relative = path.relative_to(root)
        if any(part in DEFAULT_EXCLUDES for part in relative.parts[:-1]):
            continue
        parts = list(relative.with_suffix("").parts)
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        if not parts:
            continue
        modules[".".join(prefix + parts)] = path
    return modules


# 模块天然拥有、但不出现在源码里的名字
_IMPLICIT_MODULE_ATTRS = {
    "__file__",
    "__name__",
    "__doc__",
    "__package__",
    "__spec__",
    "__loader__",
    "__path__",
    "__dict__",
    "__builtins__",
    "__annotations__",
    "__cached__",
    "__all__",
}


def local_module_symbols(ctx: Context, module: str) -> set[str] | None:
    """本地模块顶层定义的符号；None 表示无法判定（star import / __getattr__）。"""
    if module in ctx.local_symbols:
        return ctx.local_symbols[module]
    path = ctx.local_files.get(module)
    if path is None:
        ctx.local_symbols[module] = None
        return None
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError):
        ctx.local_symbols[module] = None
        return None

    names: set[str] = set()
    dynamic = False
    stack: list[ast.AST] = list(tree.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
            if node.name == "__getattr__":
                dynamic = True
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.asname or alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "*":
                    dynamic = True
                else:
                    names.add(alias.asname or alias.name)
        elif isinstance(node, (ast.If, ast.Try, ast.With)):
            stack.extend(ast.iter_child_nodes(node))
    names |= _IMPLICIT_MODULE_ATTRS
    ctx.local_symbols[module] = None if dynamic else names
    return ctx.local_symbols[module]


def module_exists(ctx: Context, name: str) -> bool:
    if name in ctx._spec_cache:
        return ctx._spec_cache[name]
    try:
        ok = importlib.util.find_spec(name) is not None
    except Exception:
        ok = False
    ctx._spec_cache[name] = ok
    return ok


def _import_module(ctx: Context, name: str):
    if name in ctx._module_cache:
        return ctx._module_cache[name]
    try:
        mod = importlib.import_module(name)
    except Exception:
        mod = None
    ctx._module_cache[name] = mod
    return mod


def attribute_exists(ctx: Context, module_name: str, attrs: list[str]) -> bool | None:
    """检查 module.attr1.attr2 是否存在；无法确定时返回 None。

    属性链上的一段可能是**尚未被 import 的子模块**（``import urllib.request``
    之后 ``urllib.request.urlopen``），因此某一段取不到时先看它是不是真实子模块，
    是则导入后继续，避免把子模块误判成幻觉。
    """
    if not module_exists(ctx, module_name):
        return None
    obj = _import_module(ctx, module_name)
    if obj is None:
        return None
    path = module_name
    for part in attrs:
        try:
            if hasattr(obj, part):
                obj = getattr(obj, part)
                path = f"{path}.{part}"
                continue
        except AttributeError:
            pass
        except Exception:
            return None
        submodule = f"{path}.{part}"
        if module_exists(ctx, submodule):
            sub = _import_module(ctx, submodule)
            if sub is None:
                return None
            obj, path = sub, submodule
            continue
        return False
    return True


def resolve_object(ctx: Context, module_name: str, attrs: list[str]):
    """把 module.a.b 解析成真实对象；解析不到返回 None（不抛异常）。"""
    if not module_exists(ctx, module_name):
        return None
    obj = _import_module(ctx, module_name)
    if obj is None:
        return None
    path = module_name
    for part in attrs:
        try:
            if hasattr(obj, part):
                obj = getattr(obj, part)
                path = f"{path}.{part}"
                continue
        except Exception:
            return None
        submodule = f"{path}.{part}"
        if module_exists(ctx, submodule):
            sub = _import_module(ctx, submodule)
            if sub is None:
                return None
            obj, path = sub, submodule
            continue
        return None
    return obj


def _handler_catches_import_error(handler: ast.ExceptHandler) -> bool:
    test = handler.type
    if test is None:  # 裸 except:
        return True
    names: list[str] = []
    if isinstance(test, ast.Tuple):
        targets = test.elts
    else:
        targets = [test]
    for target in targets:
        if isinstance(target, ast.Name):
            names.append(target.id)
        elif isinstance(target, ast.Attribute):
            names.append(target.attr)
    return any(name in _IMPORT_ERROR_NAMES for name in names)


def _test_mentions(test: ast.AST, names: set[str]) -> bool:
    for node in ast.walk(test):
        if isinstance(node, ast.Name) and node.id in names:
            return True
        if isinstance(node, ast.Attribute) and node.attr in names:
            return True
    return False


def in_optional_context(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> bool:
    """import 是否位于 try/except ImportError 中（可选依赖）。"""
    current: ast.AST | None = node
    while current in parents:
        parent = parents[current]
        if isinstance(parent, ast.Try):
            catches = any(_handler_catches_import_error(h) for h in parent.handlers)
            if catches and current in parent.body:
                return True
        # try: from html import escape / except ImportError: from cgi import escape
        # 处理器里的导入是「备选方案」，同样不应算幻觉。
        # 注意处理器体里的节点，父节点是 ExceptHandler 而不是 Try。
        if isinstance(parent, ast.ExceptHandler) and current in parent.body:
            grand = parents.get(parent)
            if isinstance(grand, ast.Try) and _handler_catches_import_error(parent):
                return True
        current = parent
    return False


def in_type_checking_context(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> bool:
    current: ast.AST | None = node
    while current in parents:
        parent = parents[current]
        if isinstance(parent, ast.If) and current in parent.body:
            if _test_mentions(parent.test, _TYPE_CHECK_NAMES):
                return True
        current = parent
    return False


def is_suppressed(lines: list[str], lineno: int) -> bool:
    if 1 <= lineno <= len(lines):
        raw = lines[lineno - 1].lower()
        return any(marker in raw for marker in _SUPPRESS_MARKERS)
    return False


def _attribute_chain(node: ast.Attribute) -> tuple[str, list[str]] | None:
    """把 a.b.c 拆成 ("a", ["b", "c"])；根不是简单名字时返回 None。"""
    attrs: list[str] = []
    current: ast.AST = node
    while isinstance(current, ast.Attribute):
        attrs.append(current.attr)
        current = current.value
    if not isinstance(current, ast.Name):
        return None
    return current.id, list(reversed(attrs))


# --------------------------------------------------------------------------- #
# 主分析
# --------------------------------------------------------------------------- #
# 只在特定平台存在的属性：当前平台缺失属正常，不算幻觉。
_PLATFORM_ONLY_ATTRS = {
    ("ctypes", "WinDLL"),
    ("ctypes", "WinError"),
    ("ctypes", "HRESULT"),
    ("ctypes", "windll"),
    ("ctypes", "oledll"),
    ("ctypes", "WINFUNCTYPE"),
    ("ctypes", "LibraryLoader"),
    ("sys", "getwindowsversion"),
    ("sys", "winver"),
    ("os", "startfile"),
    ("os", "add_dll_directory"),
    ("signal", "SIGBREAK"),
}

# 只在特定 Python 实现（PyPy / Jython / IronPython）里存在的属性
_IMPLEMENTATION_ONLY_ATTRS = {
    ("sys", "pypy_version_info"),
    ("sys", "jython_version_info"),
    ("sys", "ironpython_info"),
}

# 扫描目录时默认跳过：依赖、虚拟环境、缓存
DEFAULT_EXCLUDES = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "__pycache__",
    "site-packages",
    "dist-packages",
    ".mypy_cache",
    ".pytest_cache",
    ".tox",
    "build",
    "dist",
}


def collect_bound_names(nodes: list[ast.AST]) -> set[str]:
    """文件里被重新绑定的名字。

    导入的模块名一旦被局部变量覆盖（``stat = os.stat(p)``），
    再拿它做属性检查就会误报，所以这些名字要跳过。
    """
    names: set[str] = set()
    for node in nodes:
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
    return names


def _guard_flags(test: ast.AST) -> tuple[bool, bool, set[str]]:
    """识别 ``if sys.platform == ...`` / ``if sys.version_info ...`` / ``if hasattr(x, "a")``。"""
    platform = version = False
    probes: set[str] = set()
    for node in ast.walk(test):
        if isinstance(node, ast.Attribute):
            if node.attr == "platform":
                platform = True
            elif node.attr == "version_info":
                version = True
            elif node.attr == "system":
                platform = True
            elif node.attr == "name" and isinstance(node.value, ast.Name) and node.value.id == "os":
                platform = True
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            if name in {"hasattr", "getattr"} and len(node.args) >= 2:
                target = node.args[1]
                if isinstance(target, ast.Constant) and isinstance(target.value, str):
                    probes.add(target.value)
    return platform, version, probes


def guard_context(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> tuple[bool, bool, set[str]]:
    """向上找条件分支：平台 / 版本 / hasattr 探针。"""
    platform = version = False
    probes: set[str] = set()
    current: ast.AST | None = node
    while current in parents:
        parent = parents[current]
        if isinstance(parent, ast.If):
            p, v, found = _guard_flags(parent.test)
            platform = platform or p
            version = version or v
            probes |= found
        current = parent
    return platform, version, probes


def in_attribute_error_context(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> bool:
    """属性访问是否被 try/except AttributeError 保护（有兜底就不算错）。"""
    current: ast.AST | None = node
    while current in parents:
        parent = parents[current]
        if isinstance(parent, ast.Try) and current in parent.body:
            for handler in parent.handlers:
                if handler.type is None:
                    return True
                names = []
                targets = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
                for target in targets:
                    if isinstance(target, ast.Name):
                        names.append(target.id)
                    elif isinstance(target, ast.Attribute):
                        names.append(target.attr)
                if any(n in {"AttributeError", "Exception", "BaseException"} for n in names):
                    return True
        current = parent
    return False


def analyze_source(
    source: str, display_path: str, ctx: Context
) -> list[Finding]:
    try:
        tree = ast.parse(source, filename=display_path)
    except SyntaxError as exc:
        return [
            Finding(FATAL, display_path, exc.lineno or 1, "E001", f"语法错误，无法解析: {exc.msg}")
        ]

    lines = source.splitlines()
    nodes = list(ast.walk(tree))
    parents: dict[ast.AST, ast.AST] = {}
    for node in nodes:
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    findings: list[Finding] = []
    seen: set[tuple[int, str]] = set()

    def add(severity: str, node: ast.AST, code: str, message: str) -> None:
        lineno = getattr(node, "lineno", 1) or 1
        if is_suppressed(lines, lineno):
            return
        key = (lineno, code + message)
        if key in seen:
            return
        seen.add(key)
        findings.append(Finding(severity, display_path, lineno, code, message))

    def context_kind(node: ast.AST) -> str | None:
        """判断 import 是否处于「允许失败 / 条件生效」的上下文。"""
        if in_type_checking_context(node, parents):
            return "type_checking"
        if in_optional_context(node, parents):
            return "optional"
        platform, version, _ = guard_context(node, parents)
        if platform or version:
            return "conditional"
        return None

    def emit(
        severity: str, node: ast.AST, code: str, message: str
    ) -> None:
        """按上下文决定最终级别：可选依赖降为提示，不算错误。"""
        kind = context_kind(node)
        if kind == "type_checking":
            add(INFO, node, "H005", f"{message}（仅在类型检查期存在，运行时不会执行）")
        elif kind == "optional":
            add(INFO, node, "H004", f"{message}（可选依赖，有 try/except 兜底，不算错）")
        elif kind == "conditional":
            add(INFO, node, "H004", f"{message}（平台 / 版本条件分支，仅在对应环境生效）")
        else:
            add(severity, node, code, message)

    def emit_missing_module(node: ast.AST, name: str) -> None:
        """模块缺失：先分辨是「已从标准库移除」还是「编造 / 未安装」。"""
        info = REMOVED_STDLIB.get(name.split(".", 1)[0])
        if info is not None:
            removed_in, reference = info
            current = sys.version_info[:2]
            label = f"{removed_in[0]}.{removed_in[1]}"
            if current >= removed_in:
                emit(
                    FATAL, node, "H006",
                    f"'{name}' 已在 Python {label} 从标准库移除（{reference}），"
                    f"当前解释器 {current[0]}.{current[1]} 上 import 会失败",
                )
            else:
                emit(
                    WARNING, node, "H006",
                    f"'{name}' 将在 Python {label} 从标准库移除（{reference}），建议尽快迁移",
                )
            return
        emit(WARNING, node, "H001", f"模块 '{name}' 不存在或未安装")

    # alias 名 -> 模块全名，用于后续属性访问检查
    aliases: dict[str, str] = {}
    # from X import Y 的绑定名 -> (模块, 属性路径)
    from_imports: dict[str, tuple[str, list[str]]] = {}

    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.name
                bound = alias.asname or name.split(".", 1)[0]
                aliases[bound] = name if alias.asname else name.split(".", 1)[0]
                if ctx.is_local(name):
                    continue
                if module_exists(ctx, name):
                    continue
                emit_missing_module(node, name)

        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:  # 相对导入，无法按顶层模块解析
                continue
            if node.module is None:
                continue
            module = node.module
            if ctx.is_local(module):
                symbols = local_module_symbols(ctx, module)
                if symbols is None:
                    continue  # 无法判定（star import / 动态属性）
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    if alias.name in symbols:
                        continue
                    if f"{module}.{alias.name}" in ctx.local_files:
                        continue  # 其实是子模块
                    shown = sorted(symbols - _IMPLICIT_MODULE_ATTRS)
                    if len(shown) > 8:
                        listing = ", ".join(shown[:8]) + f" …（共 {len(shown)} 个）"
                    else:
                        listing = ", ".join(shown) or "无"
                    emit(
                        FATAL, node, "H009",
                        f"本地模块 '{module}' 中没有 '{alias.name}'（它定义了：{listing}）",
                    )
                continue
            if not module_exists(ctx, module):
                emit_missing_module(node, module)
                continue
            for alias in node.names:
                if alias.name == "*":
                    continue
                if (module, alias.name) in _PLATFORM_ONLY_ATTRS:
                    continue
                if (module, alias.name) in _IMPLEMENTATION_ONLY_ATTRS:
                    continue
                full = f"{module}.{alias.name}"
                if module_exists(ctx, full):
                    continue
                exists = attribute_exists(ctx, module, [alias.name])
                if exists is False:
                    removed = REMOVED_APIS.get((module, alias.name))
                    if removed is not None:
                        version, replacement = removed
                        emit(
                            FATAL, node, "H008",
                            f"'{module}.{alias.name}' 在 {version} 已移除，改用 {replacement}",
                        )
                    else:
                        emit(FATAL, node, "H002", f"'{module}' 中不存在 '{alias.name}'")
                else:
                    bound = alias.asname or alias.name
                    from_imports[bound] = (module, [alias.name])

    if ctx.check_attributes:
        shadowed = collect_bound_names(nodes)
        for node in nodes:
            if not isinstance(node, ast.Attribute):
                continue
            parent = parents.get(node)
            if isinstance(parent, ast.Attribute) and parent.value is node:
                continue  # 只报最长的那条链，避免 urllib / urllib.request 重复报
            chain = _attribute_chain(node)
            if chain is None:
                continue
            root_name, attrs = chain
            module = aliases.get(root_name)
            if module is None or ctx.is_local(module):
                continue
            if root_name in shadowed:
                continue  # 模块名被局部变量遮蔽
            if any(part.startswith("_") for part in attrs):
                continue  # 私有属性是实现细节，常常动态生成
            if (module, attrs[0]) in _PLATFORM_ONLY_ATTRS:
                continue
            if (module, attrs[0]) in _IMPLEMENTATION_ONLY_ATTRS:
                continue
            platform, version, probes = guard_context(node, parents)
            if platform or version:
                continue  # 平台 / 版本条件分支
            if any(part in probes for part in attrs):
                continue  # 外面已经用 hasattr/getattr 探过
            if in_attribute_error_context(node, parents):
                continue  # 有 AttributeError 兜底
            if not module_exists(ctx, module):
                continue
            exists = attribute_exists(ctx, module, attrs)
            if exists is False:
                removed = REMOVED_APIS.get((module, *attrs))
                if removed is not None:
                    version, replacement = removed
                    emit(
                        FATAL, node, "H008",
                        f"'{module}.{'.'.join(attrs)}' 在 {version} 已移除，改用 {replacement}",
                    )
                else:
                    emit(FATAL, node, "H003", f"'{module}' 中不存在属性 '{'.'.join(attrs)}'")

        def callee_path(func: ast.AST) -> tuple[str, list[str]] | None:
            """解析调用目标：from 导入名 / 模块别名链 / 实例方法（类(...).method）。"""
            if isinstance(func, ast.Name):
                if func.id in shadowed:
                    return None
                entry = from_imports.get(func.id)
                if entry is not None:
                    module, attrs = entry
                    return module, list(attrs)
                return None
            if isinstance(func, ast.Attribute):
                if isinstance(func.value, ast.Call):
                    base = callee_path(func.value.func)
                    if base is None:
                        return None
                    module, attrs = base
                    return module, [*attrs, func.attr]
                chain = _attribute_chain(func)
                if chain is None:
                    return None
                root, attrs = chain
                module = aliases.get(root)
                if module is None or root in shadowed:
                    return None
                return module, attrs
            return None

        # 方法级「已移除 API」：pd.DataFrame(...).append(...)
        for node in nodes:
            if not isinstance(node, ast.Attribute) or not isinstance(node.value, ast.Call):
                continue
            base = callee_path(node.value.func)
            if base is None:
                continue
            module, attrs = base
            removed = REMOVED_APIS.get((module, *attrs, node.attr))
            if removed is None:
                continue
            if guard_context(node, parents)[0] or guard_context(node, parents)[1]:
                continue
            version, replacement = removed
            emit(
                FATAL, node, "H008",
                f"'{module}.{'.'.join(attrs)}.{node.attr}' 在 {version} 已移除，改用 {replacement}",
            )

        # 关键字参数幻觉：json.dumps(obj, ensureascii=True)
        for node in nodes:
            if not isinstance(node, ast.Call):
                continue
            if not node.keywords or any(kw.arg is None for kw in node.keywords):
                continue  # 有 **kwargs 展开时无法判断
            base = callee_path(node.func)
            if base is None:
                continue
            module, attrs = base
            if ctx.is_local(module) or not module_exists(ctx, module):
                continue
            target = resolve_object(ctx, module, attrs)
            if target is None or inspect.ismodule(target) or not callable(target):
                continue
            if getattr(target, "__wrapped__", None) is not None:
                continue  # 装饰器可能改签名，无法断言
            try:
                sig = inspect.signature(target)
            except (TypeError, ValueError):
                continue
            params = sig.parameters
            display = ".".join([module, *attrs])
            has_kwargs = any(
                p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()
            )
            if has_kwargs:
                # 有 **kwargs 时不能断言「没有这个参数」，
                # 但如果用户写的名字和某个真实参数非常接近，几乎肯定是幻觉/拼错。
                candidates = [
                    name
                    for name, param in params.items()
                    if param.kind
                    not in (inspect.Parameter.VAR_KEYWORD, inspect.Parameter.VAR_POSITIONAL)
                    and name not in {"self", "cls"}
                ]
                for keyword in node.keywords:
                    if keyword.arg is None or keyword.arg in params:
                        continue
                    close = difflib.get_close_matches(keyword.arg, candidates, n=1, cutoff=0.8)
                    if close:
                        emit(
                            WARNING, node, "H007",
                            f"参数名 '{keyword.arg}' 可疑：签名里最接近的是 '{close[0]}'"
                            "（该函数接受 **kwargs，需人工确认）",
                        )
                        break
                continue
            accepted = ", ".join(
                name
                for name, param in params.items()
                if param.kind is not inspect.Parameter.VAR_POSITIONAL and name not in {"self", "cls"}
            )
            for keyword in node.keywords:
                if keyword.arg is None:
                    continue
                param = params.get(keyword.arg)
                if param is None:
                    if accepted:
                        message = f"'{display}' 没有参数 '{keyword.arg}'（它接受：{accepted}）"
                    else:
                        message = f"'{display}' 不接受参数，但这里传了 '{keyword.arg}'"
                    emit(FATAL, node, "H007", message)
                    break
                if param.kind is inspect.Parameter.POSITIONAL_ONLY:
                    emit(
                        FATAL, node, "H007",
                        f"'{display}' 的参数 '{keyword.arg}' 只能按位置传递，不能写成关键字",
                    )
                    break

    findings.sort(key=lambda f: (f.line, -_SEVERITY_RANK[f.severity], f.code))
    return findings


def _sanitize_ipython(line: str) -> str:
    """把 IPython 魔术命令变成 pass，保持行号不变。"""
    stripped = line.lstrip()
    if not stripped:
        return line
    if stripped.startswith(("%", "!", "?")):
        return "pass"
    return line


def analyze_notebook(path: Path, ctx: Context) -> list[Finding]:
    """分析 notebook 的 code cell。

    把所有 Python cell 拼成一份源码再分析——import 通常在第一个 cell、用法在后面，
    逐 cell 分析会让属性检查全部失效。报告时再把行号映射回「第几个 cell 第几行」。
    若拼接后出现语法错误（某个 cell 本身不完整），退化为逐 cell 分析，
    避免一个坏 cell 掩盖整个 notebook。
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [Finding(FATAL, str(path), 1, "E002", f"notebook 无法解析: {exc}")]

    try:
        display = str(path.relative_to(Path.cwd()))
    except ValueError:
        display = str(path)

    cells: list[tuple[int, list[str]]] = []
    for index, cell in enumerate(data.get("cells", []), start=1):
        if cell.get("cell_type") != "code":
            continue
        raw_source = cell.get("source", "")
        text = "".join(raw_source) if isinstance(raw_source, list) else str(raw_source)
        lines = text.splitlines()
        first_code = next((ln.strip() for ln in lines if ln.strip()), "")
        if first_code.startswith("%%"):
            magic = first_code.split()[0].lower()
            if magic not in _PYTHON_CELL_MAGICS:
                continue  # %%bash / %%html 等，不是 Python
        sanitized = [_sanitize_ipython(ln) for ln in lines]
        if any(ln.strip() for ln in sanitized):
            cells.append((index, sanitized))

    joined_lines: list[str] = []
    owner: list[tuple[int, int]] = []  # 全局行号 -> (cell 序号, cell 内行号)
    for index, lines in cells:
        for local_lineno, line in enumerate(lines, start=1):
            joined_lines.append(line)
            owner.append((index, local_lineno))

    findings = analyze_source("\n".join(joined_lines), display, ctx)

    if any(f.code == "E001" for f in findings):
        findings = []
        for index, lines in cells:
            for finding in analyze_source("\n".join(lines), display, ctx):
                finding.message = f"[cell {index}] {finding.message}"
                findings.append(finding)
        return findings

    for finding in findings:
        if 1 <= finding.line <= len(owner):
            index, local_lineno = owner[finding.line - 1]
            finding.line = local_lineno
            finding.message = f"[cell {index}] {finding.message}"
    return findings


def analyze_file(path: Path, ctx: Context) -> list[Finding]:
    if path.suffix == ".ipynb":
        return analyze_notebook(path, ctx)
    try:
        source = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        try:
            source = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return [Finding(FATAL, str(path), 1, "E002", f"无法读取文件: {exc}")]
    except OSError as exc:
        return [Finding(FATAL, str(path), 1, "E002", f"无法读取文件: {exc}")]

    try:
        display = str(path.relative_to(Path.cwd()))
    except ValueError:
        display = str(path)
    return analyze_source(source, display, ctx)


_PYTHON_SUFFIXES = (".py", ".ipynb")

# 这些 cell magic 里的内容仍然是 Python，其余（%%bash / %%html 等）直接跳过
_PYTHON_CELL_MAGICS = {"%%capture", "%%time", "%%timeit", "%%prun", "%%debug", "%%pdb"}


def iter_python_files(
    target: Path, excludes: set[str] | None = None
) -> Iterable[Path]:
    if not target.is_dir():
        return [target]
    skip = DEFAULT_EXCLUDES if excludes is None else excludes
    found: list[Path] = []
    for path in target.rglob("*"):
        if not path.is_file() or path.suffix not in _PYTHON_SUFFIXES:
            continue
        if any(part in skip for part in path.relative_to(target).parts[:-1]):
            continue
        found.append(path)
    return sorted(found)


def run(targets: list[Path], check_attributes: bool = True) -> dict[Path, list[Finding]]:
    """分析一个或多个路径，返回 {文件: findings}。"""
    results: dict[Path, list[Finding]] = {}
    for target in targets:
        root = (target if target.is_dir() else target.parent).resolve()
        ctx = Context(
            root=root,
            local_names=collect_local_names(root),
            local_files=collect_local_modules(root),
            check_attributes=check_attributes,
        )
        for path in iter_python_files(target):
            results[path] = analyze_file(path, ctx)
    return results


# --------------------------------------------------------------------------- #
# 输出
# --------------------------------------------------------------------------- #
def to_sarif(results: dict[Path, list[Finding]]) -> dict:
    """转成 SARIF 2.1.0，可上传 GitHub Code Scanning（Security 页）。"""
    findings = [f for items in results.values() for f in items]
    rules = []
    for code in sorted({f.code for f in findings}):
        name, title, level = RULE_META.get(code, (code.lower(), code, WARNING))
        rules.append(
            {
                "id": code,
                "name": name,
                "shortDescription": {"text": title},
                "defaultConfiguration": {"level": _SARIF_LEVEL[level]},
            }
        )
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "vericode-review",
                        "informationUri": "https://github.com/Zmjjkk0611/vericode-review",
                        "version": VERSION,
                        "rules": rules,
                    }
                },
                "results": [
                    {
                        "ruleId": f.code,
                        "level": _SARIF_LEVEL[f.severity],
                        "message": {"text": f.message},
                        "properties": {"confidence": f.confidence},
                        "locations": [
                            {
                                "physicalLocation": {
                                    "artifactLocation": {
                                        "uri": f.path.replace("\\", "/")
                                    },
                                    "region": {"startLine": max(1, f.line)},
                                }
                            }
                        ],
                    }
                    for f in findings
                ],
            }
        ],
    }


_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def parse_unified_diff(text: str) -> dict[str, list[tuple[int, int]]]:
    """从 unified diff 提取「新文件的改动行范围」：{路径: [(start, end), ...]}。"""
    ranges: dict[str, list[tuple[int, int]]] = {}
    current: str | None = None
    for line in text.splitlines():
        if line.startswith("+++ "):
            path = line[4:].split("\t", 1)[0].strip()
            if path == "/dev/null":
                current = None
                continue
            if path.startswith(("a/", "b/")):
                path = path[2:]
            current = path
            ranges.setdefault(current, [])
        elif line.startswith("@@") and current is not None:
            match = _HUNK_RE.match(line)
            if match:
                start = int(match.group(1))
                count = int(match.group(2) or 1)
                if count > 0:
                    ranges[current].append((start, start + count - 1))
    return ranges


def filter_to_diff(
    results: dict[Path, list[Finding]],
    ranges: dict[str, list[tuple[int, int]]],
    base: Path,
) -> dict[Path, list[Finding]]:
    """只保留改动行上的结论。notebook 无法按 JSON 行号映射，整份保留。"""
    filtered: dict[Path, list[Finding]] = {}
    for path, findings in results.items():
        try:
            relative = path.resolve().relative_to(base.resolve()).as_posix()
        except ValueError:
            relative = path.as_posix()
        key = relative
        if key not in ranges:
            key = next((k for k in ranges if relative.endswith(k)), "")
        if not key:
            filtered[path] = []
            continue
        if path.suffix == ".ipynb":
            filtered[path] = findings
            continue
        filtered[path] = [
            f for f in findings
            if any(start <= f.line <= end for start, end in ranges[key])
        ]
    return filtered


def summarize(results: dict[Path, list[Finding]]) -> dict[str, int]:
    counts = {FATAL: 0, WARNING: 0, INFO: 0}
    for findings in results.values():
        for finding in findings:
            counts[finding.severity] += 1
    return counts


def _fail_threshold_met(counts: dict[str, int], threshold: str) -> bool:
    if threshold == "none":
        return False
    limit = _SEVERITY_RANK[threshold]
    return any(n and _SEVERITY_RANK[sev] >= limit for sev, n in counts.items())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="hallucination_check.py",
        description="VeriCode 幻觉检测：核查 AI 代码里 import 的模块 / API 是否真实存在。",
    )
    parser.add_argument("targets", nargs="+", metavar="target", help="要检查的文件或目录，可给多个")
    parser.add_argument("--version", action="version", version=f"vericode-review {VERSION}")
    fmt = parser.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true", help="输出 JSON（便于 CI / 二次处理）")
    fmt.add_argument("--sarif", action="store_true", help="输出 SARIF 2.1.0（GitHub Code Scanning）")
    parser.add_argument(
        "--fail-on",
        choices=["fatal", "warning", "info", "none"],
        default="warning",
        help="达到该级别即返回非零退出码，默认 warning",
    )
    parser.add_argument(
        "--no-attr",
        action="store_true",
        help="跳过属性访问检查（只查 import 语句）",
    )
    parser.add_argument("--stats", action="store_true", help="把耗时统计打印到 stderr")
    diff = parser.add_mutually_exclusive_group()
    diff.add_argument(
        "--diff",
        metavar="REF",
        help="只报 git diff REF 改动行上的问题（如 origin/main、HEAD~1）",
    )
    diff.add_argument(
        "--diff-file",
        metavar="PATH",
        help="用预先生成的 unified diff 限定范围（CI 里常用）",
    )
    args = parser.parse_args(argv)

    targets = [Path(t) for t in args.targets]
    for target in targets:
        if not target.exists():
            print(f"路径不存在: {target}", file=sys.stderr)
            return 2

    started = time.perf_counter()
    results = run(targets, check_attributes=not args.no_attr)

    if args.diff or args.diff_file:
        if args.diff_file:
            try:
                diff_text = Path(args.diff_file).read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                print(f"无法读取 diff 文件: {exc}", file=sys.stderr)
                return 2
        else:
            try:
                proc = subprocess.run(
                    ["git", "diff", "-U0", "--no-color", args.diff, "--", "."],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                print(
                    f"git diff 失败: {exc}\n"
                    "提示：如果环境不允许调用 git，可先用 git diff -U0 > changes.diff，"
                    "再用 --diff-file changes.diff",
                    file=sys.stderr,
                )
                return 2
            if proc.returncode != 0:
                print(f"git diff 失败: {proc.stderr.strip()}", file=sys.stderr)
                return 2
            diff_text = proc.stdout
        ranges = parse_unified_diff(diff_text)
        results = filter_to_diff(results, ranges, Path.cwd())

    elapsed = time.perf_counter() - started
    counts = summarize(results)
    if args.stats:
        print(
            f"[stats] 扫描 {len(results)} 个文件，用时 {elapsed:.3f}s "
            f"（{len(results) / elapsed:.0f} 文件/秒）",
            file=sys.stderr,
        )

    if args.sarif:
        print(json.dumps(to_sarif(results), ensure_ascii=False, indent=2))
    elif args.json:
        payload = {
            "tool": "vericode-hallucination-check",
            "version": VERSION,
            "targets": [str(t) for t in targets],
            "summary": counts,
            "findings": [f.to_dict() for findings in results.values() for f in findings],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        shown = False
        for path, findings in results.items():
            if not findings:
                continue
            shown = True
            print(f"\n=== {path} ===")
            for finding in findings:
                print(finding)
        if not shown:
            print("✅ 未发现疑似幻觉的 import / API / 属性。")
        else:
            print(
                f"\n共发现 {counts[FATAL]} 个致命、{counts[WARNING]} 个警告、"
                f"{counts[INFO]} 个提示。"
            )

    return 1 if _fail_threshold_met(counts, args.fail_on) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
