"""日志层：把"打印"换成"日志"，让 CLI 和 Web 各取所需。

- CLI：INFO 直接打到控制台，保留原来的阅读体验；
- Web：只写文件，避免每条请求的日志混进 uvicorn 的输出。

为什么不用 print：print 无法分级、无法关闭、无法加时间戳，
在服务端还会和框架日志交织在一起，排查问题时找不到线索。
"""

from __future__ import annotations

import logging
import os
import sys

LOGGER_ROOT = "agent1"


def get_logger(name: str) -> logging.Logger:
    """拿到带统一前缀的 logger，例如 agent1.agent / agent1.tools。"""
    return logging.getLogger(f"{LOGGER_ROOT}.{name}")


def configure(verbose: bool = True, log_file: str | None = None) -> None:
    """初始化日志。重复调用不会重复添加 handler。"""
    root = logging.getLogger(LOGGER_ROOT)
    if root.handlers:
        return

    root.setLevel(logging.DEBUG)
    root.propagate = False

    if verbose:
        console = logging.StreamHandler(sys.stdout)
        console.setLevel(logging.INFO)
        console.setFormatter(logging.Formatter("%(message)s"))
        root.addHandler(console)

    path = log_file or os.environ.get("AGENT_LOG_FILE")
    if path:
        file_handler = logging.FileHandler(path, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
        )
        root.addHandler(file_handler)