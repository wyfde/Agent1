"""配置层：读取 .env / 环境变量，创建 API 客户端。

所有“可变的东西”（密钥、地址、模型名、单价、轮数上限）都集中在这里，
其他模块只 import 常量，不自己读环境变量。
"""

from __future__ import annotations

import os
from functools import lru_cache

from openai import OpenAI

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_FILE = os.path.join(BASE_DIR, ".env")


def load_dotenv(filename: str = ENV_FILE) -> None:
    """把 .env 里的 KEY=VALUE 灌进 os.environ（已存在的环境变量优先）。"""
    try:
        with open(filename, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and value:
                    os.environ.setdefault(key, value)
    except FileNotFoundError:
        pass


load_dotenv()

# ---- 模型接入 ----
API_KEY = os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""
BASE_URL = os.environ.get("OPENAI_BASE_URL", "https://api.deepseek.com/v1")
MODEL = os.environ.get("OPENAI_MODEL", "deepseek-chat")


# ---- Agent 行为 ----
# system prompt：定义角色、工具使用边界、失败后的处理方式。
# 想调行为优先改这里，不要改主循环逻辑。
DEFAULT_SYSTEM_PROMPT = (
    "你是一个谨慎、简洁的技术助手。\n"
    "- 需要外部信息时优先调用工具，不要凭记忆编造。\n"
    "- 工具返回『参数错误』时，按提示修正参数后重试，同一工具最多重试两次。\n"
    "- 工具返回『内部故障』时，不要重复调用，直接告知用户该能力暂不可用。\n"
    "- 用中文回答，不复述内部实现细节。"
)
SYSTEM_PROMPT = os.environ.get("SYSTEM_PROMPT") or DEFAULT_SYSTEM_PROMPT

# 单次运行最多允许的模型调用轮数，防止模型反复要工具导致死循环烧钱
MAX_STEPS = int(os.environ.get("MAX_STEPS", "8") or 8)

# 单次 API 请求超时（秒）：网络卡住时快速失败，而不是无限等
REQUEST_TIMEOUT = float(os.environ.get("REQUEST_TIMEOUT", "30") or 30)

# ---- 费用估算（单位：元 / 百万 tokens；为 0 表示不估算）----
PRICE_INPUT_PER_1M = float(os.environ.get("PRICE_INPUT_PER_1M", "0") or 0)
PRICE_INPUT_CACHED_PER_1M = float(
    os.environ.get("PRICE_INPUT_CACHED_PER_1M", str(PRICE_INPUT_PER_1M)) or 0
)
PRICE_OUTPUT_PER_1M = float(os.environ.get("PRICE_OUTPUT_PER_1M", "0") or 0)


def create_client(timeout: float | None = None) -> OpenAI:
    """创建 API 客户端；没配 Key 时给出人话提示，而不是抛一堆 traceback。"""
    if not API_KEY or API_KEY.startswith("sk-..."):
        raise SystemExit(
            "未配置 API Key：请在 main.py 同目录新建 .env 文件，写入 "
            "DEEPSEEK_API_KEY=sk-你的key；或先设置环境变量 DEEPSEEK_API_KEY。"
        )
    return OpenAI(
        api_key=API_KEY,
        base_url=BASE_URL,
        # 不设超时的话，网络卡住会一直等（SDK 默认 10 分钟），Web 端用户只能干瞪眼
        timeout=timeout or REQUEST_TIMEOUT,
        # 只让 SDK 重试 1 次，避免和业务层的重试叠加成"3×3 次"
        max_retries=1,
    )


@lru_cache(maxsize=1)
def get_client() -> OpenAI:
    """进程内复用同一个 client：连接池、TLS 会话都能复用。

    Web 服务里每个请求都新建 client 会让并发场景反复握手，这是常见的性能坑。
    测试或特殊场景仍可直接调用 create_client()。
    """
    return create_client()
