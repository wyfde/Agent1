"""demo1 Agent 包：配置 / 工具 / 用量 / 主循环。"""

import sys

# 统一在这里处理控制台编码：Windows 默认 GBK，打印 emoji 会抛 UnicodeEncodeError。
# 只要 import agent 包就会生效，入口脚本不需要各写一遍。
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from .agent import run_agent
from .config import MODEL, create_client
from .tools import TOOL_REGISTRY, TOOLS
from .usage import UsageTracker

__all__ = ["run_agent", "create_client", "MODEL", "TOOLS", "TOOL_REGISTRY", "UsageTracker"]
