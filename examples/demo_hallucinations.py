"""AI 生成的「名字记串」示例 —— 演示参数名幻觉与已移除 API。

⚠️ 故意埋雷，仅作演示，不要运行。
"""
import datetime
import json
import re
from collections import Mapping  # 🔴 H008：3.10 起搬到 collections.abc


def parse_date(raw: str) -> datetime.date:
    # 🔴 H003：date.fromisoformat 才是真名
    return datetime.date.fromiso_format(raw)


def match_name(pattern: str, text: str):
    # 🔴 H007：re.match 没有 patern 这个参数
    return re.match(patern=pattern, string=text)


def dumps(payload: dict) -> str:
    # 🟡 H007：ensureascii 与 ensure_ascii 只差下划线（json.dumps 接受 **kwargs，只提示）
    return json.dumps(payload, ensureascii=False)


def mapping_type():
    return Mapping
