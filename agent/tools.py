"""工具层：工具的参数定义、真实实现、注册表与执行分发。

新增一个工具只需要两步：
1. 写一个参数模型（BaseModel）+ 一个真实函数；
2. 在 TOOL_REGISTRY 里加一行 —— TOOLS（给模型的说明书）会自动生成。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Callable
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from pydantic import BaseModel, Field, ValidationError

from .logging_setup import get_logger

logger = get_logger("tools")


# ---------- 通用 HTTP：显式超时 + 有限重试 ----------
HN_SEARCH_URL = "https://hn.algolia.com/api/v1/search_by_date"
HTTP_TIMEOUT = 8.0   # 秒。不设超时的话，网络一卡会把整个 Agent 拖住
HTTP_RETRIES = 2     # 总尝试次数（1 次 + 1 次重试）


def _http_get_json(url: str, timeout: float = HTTP_TIMEOUT) -> dict:
    """GET 一个 JSON 接口。失败时抛 RuntimeError，由调用方决定怎么回给模型。

    测试里会把这个函数替换掉，所以真实网络调用只发生在线上运行。
    """
    last_error: Exception | None = None
    for attempt in range(1, HTTP_RETRIES + 1):
        try:
            request = Request(url, headers={"User-Agent": "Agent1-demo/1.0"})
            with urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        # URLError 覆盖 DNS 失败、连接拒绝、HTTPError(4xx/5xx)；TimeoutError 是读超时
        except (URLError, TimeoutError, json.JSONDecodeError) as e:
            last_error = e
            if attempt < HTTP_RETRIES:
                time.sleep(0.5 * attempt)   # 简单退避后再试
    raise RuntimeError(f"请求失败（已尝试 {HTTP_RETRIES} 次）：{last_error}")


# ---------- 工具 1：AI Agent 技术资讯 ----------
class NewsInput(BaseModel):
    query: str = Field(default="AI agent", description="搜索关键词，例如 AI agent、LLM tool use")
    days: int = Field(default=3, ge=1, le=30, description="只看最近几天的资讯")
    limit: int = Field(default=5, ge=1, le=10, description="最多返回几条")


def fetch_news(query: str, days: int, limit: int) -> list[dict]:
    """从 Hacker News 取数据，返回结构化列表（Web 层直接拿它渲染卡片）。"""
    params = urlencode({
        "query": query,
        "tags": "story",
        "hitsPerPage": limit,
        "numericFilters": f"created_at_i>{int(time.time()) - days * 86400}",
    })
    data = _http_get_json(f"{HN_SEARCH_URL}?{params}")

    items: list[dict] = []
    for hit in data.get("hits", []):
        if not hit.get("title"):
            continue
        items.append({
            "title": hit["title"],
            "url": hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}",
            "points": hit.get("points") or 0,
            "comments": hit.get("num_comments") or 0,
            "date": (hit.get("created_at") or "")[:10],
        })
    return items


def search_ai_news(query: str, days: int, limit: int) -> str:
    """工具对模型暴露的形态：JSON 文本。

    模型能直接读 JSON，Web 层也能 json.loads 后渲染成卡片 —— 一份数据两处用。
    """
    try:
        items = fetch_news(query, days, limit)
    except RuntimeError as e:
        # 网络类失败是"预期内"的，转成一句人话，而不是抛异常变成工具内部故障
        return json.dumps({"error": f"查询失败：{e}", "items": []}, ensure_ascii=False)

    if not items:
        return json.dumps(
            {"error": f"最近 {days} 天没有找到与「{query}」相关的资讯，可以放宽天数或换关键词", "items": []},
            ensure_ascii=False,
        )
    return json.dumps({"query": query, "days": days, "items": items}, ensure_ascii=False)


@dataclass(frozen=True)
class ToolSpec:
    """一个工具的完整描述：参数模型 + 执行函数 + 给模型看的说明。"""

    model: type[BaseModel]
    func: Callable[..., Any]
    description: str


TOOL_REGISTRY: dict[str, ToolSpec] = {
    "search_ai_news": ToolSpec(
        model=NewsInput,
        func=search_ai_news,
        description=(
            "查询最近几天 Hacker News 上关于 AI Agent / LLM 的技术资讯与讨论，"
            "返回标题、热度、评论数和链接。用户问最新动态时优先调用它。"
        ),
    ),
}


def build_tools() -> list[dict]:
    """把注册表翻译成 OpenAI 需要的 tools 数组（Pydantic → JSON Schema）。"""
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": spec.description,
                "parameters": spec.model.model_json_schema(),
            },
        }
        for name, spec in TOOL_REGISTRY.items()
    ]


TOOLS = build_tools()


# 工具内部故障时回给模型的文案：明确告诉它"这不是你的参数问题"，避免它反复重试
TOOL_FAILED_TEXT = (
    "工具内部故障（与你的参数无关）：请勿重复调用同一工具，改为向用户说明该能力暂不可用。"
)


def _to_text(result: Any) -> str:
    """把工具返回值统一转成字符串 —— OpenAI 协议要求 tool 消息的 content 是字符串。"""
    if isinstance(result, str):
        return result
    return json.dumps(result, ensure_ascii=False, default=str)


def execute_tool(name: str, arguments: str) -> str:
    """执行工具：校验参数 → 执行 → 把结果（或错误信息）转成字符串回给模型。

    错误分两类，处理方式不同：
    - 参数问题（JSON 不合法、字段缺失/类型错）：回给模型，让它下一轮自己修正；
    - 工具内部故障（代码 bug、网络异常）：记日志，回一段固定文案，不让模型误以为是自己参数错。
    """
    spec = TOOL_REGISTRY.get(name)
    if spec is None:
        return f"错误：不存在名为 {name} 的工具"

    # Pydantic 同时负责"JSON 能不能解析"和"字段对不对"，两类都抛 ValidationError
    try:
        validated = spec.model.model_validate_json(arguments)
    except ValidationError as e:
        return f"参数错误，请修正后重试：{e}"

    # 工具内部的 bug 不能伪装成参数问题，否则模型会反复重试同一个坏调用，烧钱且永远修不好
    try:
        return _to_text(spec.func(**validated.model_dump()))
    except Exception:
        logger.error("工具内部错误：%s", name, exc_info=True)
        return TOOL_FAILED_TEXT
