"""
AI 生成的"看起来完美"的代码示例 —— 用于演示 VeriCode Review 能抓到什么。

⚠️ 这段代码故意埋了雷，仅作演示，不要直接跑。
"""
import json
from urllib.request import urlopen

import ai_magic_utils  # 🔴 幻觉：这个库不存在


def parse_user_data(raw: str) -> dict:
    """解析用户数据，返回字典。"""
    # 🔴 逻辑：raw 为空字符串 / None 时 json.loads 直接抛异常
    data = json.loads(raw)
    # 🟡 逻辑：data 若为列表或缺少字段会 KeyError
    return {"name": data["name"], "age": data["age"]}


def fetch_and_save(url: str) -> None:
    """下载并保存内容。"""
    # 🟡 逻辑：未处理网络异常、状态码、超时
    with urlopen(url) as resp:
        content = resp.read()
    # 🔴 安全：文件名拼接用户输入，存在路径穿越风险
    filename = url.split("/")[-1]
    with open(f"/tmp/{filename}.json", "wb") as f:
        f.write(content)


def main() -> None:
    parse_user_data("")
    fetch_and_save("https://example.com/api/user")


if __name__ == "__main__":
    main()
