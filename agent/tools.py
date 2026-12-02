"""工具层：工具的参数定义、真实实现、注册表与执行分发。

新增一个工具只需要两步：
1. 写一个参数模型（BaseModel）+ 一个真实函数；
2. 在 TOOL_REGISTRY 里加一行 —— TOOLS（给模型的说明书）会自动生成。
"""

from __future__ import annotations

import json
import sys
import traceback
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel, Field, ValidationError


# ---------- 工具 1：搜索 ----------
class SearchInput(BaseModel):
    query: str = Field(description="搜索关键词，必须填写")


def search_web(query: str) -> str:
    """假装在搜网页，返回一段写死的内容。"""
    print(f"  [后台日志] 正在搜索：{query}...")
    return f"关于'{query}'的搜索结果：今天天气很好，适合学习 AI。"


@dataclass(frozen=True)
class ToolSpec:
    """一个工具的完整描述：参数模型 + 执行函数 + 给模型看的说明。"""

    model: type[BaseModel]
    func: Callable[..., Any]
    description: str


TOOL_REGISTRY: dict[str, ToolSpec] = {
    "search_web": ToolSpec(
        model=SearchInput,
        func=search_web,
        description="用于搜索最新网页信息的工具",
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
        print(f"  [工具内部错误] {name}\n{traceback.format_exc()}", file=sys.stderr)
        return TOOL_FAILED_TEXT
