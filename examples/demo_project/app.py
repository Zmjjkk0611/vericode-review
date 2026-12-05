"""AI 生成的多文件小项目 —— 演示 VeriCode 的三件事。

1. 不误报项目自己的模块（import utils）
2. 揪出编造的库 / API / 属性
3. 不把 try/except 里的可选依赖当成幻觉

（刻意只用标准库，保证在任何环境下输出一致。）

⚠️ 故意埋雷，仅作演示，不要运行。
"""
import json
import os

import ai_magic_utils            # 🟡 编造的库：H001
from json import dumps_string   # 🔴 编造的 API：H002

import utils                    # ✅ 本地模块，不报
from utils import slugify       # 🔴 H009：utils.py 里没有 slugify

try:
    import ujson                # 🔵 可选依赖：仅提示 H004
except ImportError:
    ujson = json


def load(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save(payload: dict) -> str:
    # 🔴 属性名编造：json 模块里没有 encoder_typo
    return json.encoder_typo(payload)


def main() -> None:
    name = utils.normalize_name(" Alice ")
    os.path_join("data", name)  # 🔴 os.path 里没有 path_join
    print(dumps_string({"name": name}))


if __name__ == "__main__":
    main()
