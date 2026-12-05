"""AI 生成、且 VeriCode 能自动修的示例 —— 演示闸门的修复闭环。

这几类都是「确定能改对」的：
  - collections 搬家
  - 关键字参数名与真实签名高度相似

⚠️ 故意埋雷，仅作演示。运行 `gate.py --fix --write` 可自动修好。
"""
import collections
import re
from collections import Mapping


def mapping_type():
    return collections.Mapping


def match(pattern: str, text: str):
    return re.match(patern=pattern, string=text)


print(Mapping)
