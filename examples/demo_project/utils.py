"""AI 生成项目里的本地工具模块。

这个文件是「项目自己的代码」，VeriCode 不会把它当成幻觉，
也不会 import 它来核对属性 —— 审查过程不执行被审查的代码。
"""


def normalize_name(raw: str) -> str:
    return raw.strip().lower()
