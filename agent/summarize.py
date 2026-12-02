"""摘要层：把一批资讯标题交给模型，生成逐条中文摘要。

单独一层的原因：它不属于 Agent 主循环（没有工具调用），也不属于工具层（要调 LLM），
放在两者之间，谁需要谁调用。
"""

from __future__ import annotations

import json
from typing import Any

from .config import MODEL

SUMMARY_SYSTEM = "你是一名词条编辑，擅长把英文技术标题写成准确的中文摘要。只输出 JSON。"


def summarize_items(
    client: Any,
    items: list[dict],
    model: str = MODEL,
    tracker: Any = None,
) -> list[str]:
    """为每条资讯生成一句中文摘要；任何异常都退化成空摘要，不影响页面展示。"""
    if not items:
        return []

    listing = "\n".join(f"{index}. {item['title']}" for index, item in enumerate(items, 1))
    prompt = (
        f"下面是 {len(items)} 条 AI / 技术资讯的标题。\n"
        "请为每一条写一句不超过 30 字的中文摘要，说明它讲什么、为什么值得关注。\n"
        f'严格返回 JSON，格式为 {{"summaries": ["第 1 条摘要", "第 2 条摘要", ...]}}，'
        f"数组长度必须是 {len(items)}，顺序与输入完全一致。\n\n{listing}"
    )

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": SUMMARY_SYSTEM},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
    )
    if tracker is not None:
        tracker.record(response)

    content = response.choices[0].message.content or "{}"
    try:
        summaries = [str(s).strip() for s in json.loads(content).get("summaries", [])]
    except (json.JSONDecodeError, AttributeError, TypeError):
        return [""] * len(items)

    # 模型偶尔会少给或多给，这里强制对齐条数，避免页面错位
    summaries = (summaries + [""] * len(items))[: len(items)]
    return summaries