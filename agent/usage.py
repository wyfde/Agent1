"""用量层：从 API 响应里提取 token 用量、写日志、汇总、估算费用。

数据来源是 response.usage —— 服务端返回的真实计费数字，不是本地估算。
"""

from __future__ import annotations

import datetime
import json
import os
from typing import Any

from .config import (
    BASE_DIR,
    MODEL,
    PRICE_INPUT_CACHED_PER_1M,
    PRICE_INPUT_PER_1M,
    PRICE_OUTPUT_PER_1M,
)
from .logging_setup import get_logger

logger = get_logger("usage")

# 默认写在项目根目录的 usage.log；测试时可用环境变量指到临时文件
USAGE_LOG = os.environ.get("USAGE_LOG") or os.path.join(BASE_DIR, "usage.log")


def extract_usage(usage: Any) -> dict:
    """把 API 返回的 usage 统一成 dict，兼容 OpenAI 与 DeepSeek 的字段差异。

    OpenAI : prompt_tokens / completion_tokens / total_tokens
             prompt_tokens_details.cached_tokens
    DeepSeek: prompt_cache_hit_tokens / prompt_cache_miss_tokens
    """
    if usage is None:  # 少数后端/流式场景不返回 usage
        return {"prompt": 0, "completion": 0, "total": 0, "cached": 0}

    prompt = getattr(usage, "prompt_tokens", 0) or 0
    completion = getattr(usage, "completion_tokens", 0) or 0
    total = getattr(usage, "total_tokens", 0) or (prompt + completion)

    cached = 0
    details = getattr(usage, "prompt_tokens_details", None)
    if details is not None:
        cached = getattr(details, "cached_tokens", 0) or 0
    if not cached:  # DeepSeek 的字段名
        cached = getattr(usage, "prompt_cache_hit_tokens", 0) or 0

    return {"prompt": prompt, "completion": completion, "total": total, "cached": cached}


def estimate_cost(prompt: int, cached: int, completion: int) -> float | None:
    """估算费用（元）。没配置单价时返回 None。"""
    if PRICE_INPUT_PER_1M <= 0 and PRICE_INPUT_CACHED_PER_1M <= 0 and PRICE_OUTPUT_PER_1M <= 0:
        return None

    uncached = max(prompt - cached, 0)
    return (
        uncached / 1_000_000 * PRICE_INPUT_PER_1M
        + cached / 1_000_000 * PRICE_INPUT_CACHED_PER_1M
        + completion / 1_000_000 * PRICE_OUTPUT_PER_1M
    )


class UsageTracker:
    """一次运行的用量累加器：record() 记一次，summary() 出总账。"""

    def __init__(self, requested_model: str = MODEL, log_path: str = USAGE_LOG):
        self.requested_model = requested_model
        self.log_path = log_path
        self.calls = 0
        self.prompt = 0
        self.cached = 0
        self.completion = 0
        self.total = 0

    def record(self, response: Any) -> dict:
        """记录一次 API 调用：累加 + 打印 + 追加日志，返回本条明细。"""
        usage = extract_usage(getattr(response, "usage", None))
        self.calls += 1
        self.prompt += usage["prompt"]
        self.cached += usage["cached"]
        self.completion += usage["completion"]
        self.total += usage["total"]

        entry = {
            "time": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "request_id": getattr(response, "id", "unknown"),
            "call": self.calls,
            "model_requested": self.requested_model,
            # 平台按“实际模型”统计，可能和请求名不同（如 deepseek-chat → deepseek-flash）
            "model_served": getattr(response, "model", self.requested_model),
            "prompt_tokens": usage["prompt"],
            "cached_tokens": usage["cached"],
            "completion_tokens": usage["completion"],
            "total_tokens": usage["total"],
        }
        self._append_log(entry)
        self._echo(entry)
        return entry

    def _append_log(self, entry: dict) -> None:
        """追加一行 JSON，用于和平台账单逐条对账。"""
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError as e:
            logger.warning("⚠️ 写入日志失败：%s", e)

    @staticmethod
    def _echo(entry: dict) -> None:
        logger.info(
            "   📊 第 %s 次调用：输入 %s（缓存命中 %s） + 输出 %s = %s tokens",
            entry["call"],
            f"{entry['prompt_tokens']:,}",
            f"{entry['cached_tokens']:,}",
            f"{entry['completion_tokens']:,}",
            f"{entry['total_tokens']:,}",
        )
        logger.info("   🔗 请求 ID: %s", entry["request_id"])
        logger.info("   🧠 实际服务模型: %s", entry["model_served"])

    def print_summary(self) -> None:
        if self.calls == 0:
            return

        logger.info("%s", "\n" + "─" * 46)
        logger.info("📊 本次运行 Token 用量")
        logger.info("   模型调用次数   : %s 次", self.calls)
        logger.info("   输入 prompt    : %s tokens（其中缓存命中 %s）",
                    f"{self.prompt:,}", f"{self.cached:,}")
        logger.info("   输出 completion: %s tokens", f"{self.completion:,}")
        logger.info("   合计           : %s tokens", f"{self.total:,}")

        cost = estimate_cost(self.prompt, self.cached, self.completion)
        if cost is None:
            logger.info(
                "   估算费用       : 未配置单价（在 .env 里设置 PRICE_INPUT_PER_1M / "
                "PRICE_OUTPUT_PER_1M 即可显示）"
            )
        else:
            logger.info("   估算费用       : ≈ ¥%.6f（按 .env 中单价估算）", cost)
        logger.info("   明细日志       : %s（每次请求一行，可逐条对账）", self.log_path)
        logger.info("%s", "─" * 46)
