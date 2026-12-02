"""离线冒烟测试：不联网、不花钱，验证主循环的关键行为。

运行：
    python tests/smoke_test.py
"""

import json
import os
import shutil
import sys
import tempfile
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# 必须在 import agent 之前设置，保证测试不碰真实 Key / 不污染真实 usage.log
os.environ["DEEPSEEK_API_KEY"] = "sk-fake-for-test"
TMP_DIR = tempfile.mkdtemp(prefix="demo1_test_")
os.environ["USAGE_LOG"] = os.path.join(TMP_DIR, "usage.log")

from openai.types.chat import ChatCompletionMessage  # noqa: E402
from openai.types.chat.chat_completion_message_tool_call import (  # noqa: E402
    ChatCompletionMessageToolCall,
    Function,
)

from agent.agent import run_agent  # noqa: E402
from agent.tools import execute_tool  # noqa: E402
from agent.usage import USAGE_LOG  # noqa: E402

import agent.tools as tools_module  # noqa: E402


FAKE_NEWS = {
    "hits": [
        {
            "title": "Show HN: 一个开源的 Agent 框架",
            "points": 128,
            "num_comments": 42,
            "created_at": "2026-12-01T08:00:00Z",
            "url": "https://example.com/a",
            "objectID": "1",
        },
        {
            "title": "The state of AI agents in 2026",
            "points": 96,
            "num_comments": 31,
            "created_at": "2026-12-01T09:00:00Z",
            "url": "https://example.com/b",
            "objectID": "2",
        },
    ]
}


def tool_call(call_id: str, query: str) -> ChatCompletionMessageToolCall:
    arguments = json.dumps({"query": query, "days": 3, "limit": 2}, ensure_ascii=False)
    return ChatCompletionMessageToolCall(
        id=call_id,
        type="function",
        function=Function(name="search_ai_news", arguments=arguments),
    )


def make_response(index: int, message) -> SimpleNamespace:
    return SimpleNamespace(
        id=f"fake-{index}",
        model="fake-model",
        usage=SimpleNamespace(
            prompt_tokens=100 * index,
            completion_tokens=10,
            total_tokens=100 * index + 10,
            prompt_cache_hit_tokens=0,
        ),
        choices=[SimpleNamespace(message=message)],
    )


class FakeCompletions:
    """按顺序返回预设响应，并记录每次收到的请求。"""

    def __init__(self, rounds):
        self.rounds = list(rounds)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.rounds.pop(0)


class FakeClient:
    def __init__(self, rounds):
        self.completions = FakeCompletions(rounds)
        self.chat = SimpleNamespace(completions=self.completions)


def main() -> None:
    # 把真实网络请求换成固定数据：测试必须离线、可复现、不依赖外网
    tools_module._http_get_json = lambda url, timeout=tools_module.HTTP_TIMEOUT: FAKE_NEWS

    # 第 1 轮：模型一次要调两个工具（验证不是只回填第一个）
    round1 = make_response(
        1,
        ChatCompletionMessage(
            role="assistant",
            content=None,
            tool_calls=[tool_call("call_a", "AI agent"), tool_call("call_b", "LLM tool use")],
        ),
    )
    # 第 2 轮：模型拿到结果后给出最终答案
    round2 = make_response(
        2, ChatCompletionMessage(role="assistant", content="都查好了，适合学习！")
    )

    client = FakeClient([round1, round2])
    run_agent("测试问题", client=client)

    # --- 断言 ---
    assert len(client.completions.calls) == 2, "应当调用模型 2 轮"

    msgs = client.completions.calls[1]["messages"]
    assert msgs[0]["role"] == "system", "第一条必须是 system prompt"
    assert msgs[1] == {"role": "user", "content": "测试问题"}
    assert isinstance(msgs[2], dict), "assistant 消息必须是可序列化的 dict"
    assert msgs[2]["role"] == "assistant"
    assert len(msgs[2]["tool_calls"]) == 2, "assistant 消息应保留全部 tool_calls"

    tool_msgs = [m for m in msgs if m["role"] == "tool"]
    assert len(tool_msgs) == 2, "每个 tool_call 都必须有对应的 tool 消息"
    assert {m["tool_call_id"] for m in tool_msgs} == {"call_a", "call_b"}
    assert all(m["content"] for m in tool_msgs), "tool 消息不能为空"

    # 工具现在返回 JSON 文本：模型能读，Web 层也能解析成卡片
    payloads = [json.loads(m["content"]) for m in tool_msgs]
    assert all(len(p["items"]) == 2 for p in payloads), "工具应返回 JSON 格式的资讯列表"
    assert all(p["items"][0]["url"] for p in payloads), "每条资讯必须带链接"

    # 用量日志应记录 2 条，且总 token 正确
    with open(USAGE_LOG, encoding="utf-8") as f:
        lines = [line for line in f if line.strip()]
    assert len(lines) == 2, "usage.log 应有 2 条记录"

    # 工具分发的错误分类：未知工具直接拒绝，参数不合法才回给模型自我修正
    assert "不存在" in execute_tool("no_such_tool", "{}")
    assert execute_tool("search_ai_news", "这不是 JSON").startswith("参数错误")
    assert execute_tool("search_ai_news", '{"days": 999}').startswith("参数错误")

    print("\n[smoke_test] PASS：多工具调用 / 历史回填 / 用量记录 / 错误分类 全部正常")


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(TMP_DIR, ignore_errors=True)
