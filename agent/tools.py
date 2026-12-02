"""工具层：工具的参数定义、真实实现、注册表与执行分发。

新增一个工具只需要两步：
1. 写一个参数模型（BaseModel）+ 一个真实函数；
2. 在 TOOL_REGISTRY 里加一行 —— TOOLS（给模型的说明书）会自动生成。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel, Field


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


def execute_tool(name: str, arguments: str) -> str:
    """执行工具：先校验参数，再把结果（或错误信息）转成字符串回给模型。

    注意：参数错误不抛异常，而是变成一段文本返回 —— 模型下一轮会自己改正，
    这就是 Agent 的自我纠错回路。
    """
    spec = TOOL_REGISTRY.get(name)
    if spec is None:
        return f"错误：不存在名为 {name} 的工具"

    try:
        validated = spec.model.model_validate_json(arguments)
        return spec.func(**validated.model_dump())
    except Exception as e:  # 含 JSON 解析错误和字段校验错误
        return f"参数错误，请修正后重试：{e}"
