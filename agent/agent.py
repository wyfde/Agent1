"""Agent 层：主循环（The Loop）。

职责很单一：发请求 → 判断要不要调工具 → 执行并回填 → 再发请求，直到模型给出最终答案。
"""

from __future__ import annotations

from openai import APIError, AuthenticationError

from .config import MAX_STEPS, MODEL, SYSTEM_PROMPT, create_client
from .tools import TOOLS, execute_tool
from .usage import UsageTracker


def run_agent(question: str, client=None) -> None:
    """跑完一轮完整的 Agent 对话。

    client 参数是为了可测试性：传假 client 就能离线跑单元测试。
    """
    client = client or create_client()
    tracker = UsageTracker()
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]

    print(f"👤 用户提问：{question}\n")

    try:
        for _step in range(1, MAX_STEPS + 1):
            try:
                response = client.chat.completions.create(
                    model=MODEL, messages=messages, tools=TOOLS
                )
            except AuthenticationError:
                print(
                    "❌ API Key 无效（401）：请检查 DEEPSEEK_API_KEY 是否正确，"
                    "以及 BASE_URL 是否和该 Key 匹配（DeepSeek/中转/官方地址不能混用）。"
                )
                return
            except APIError as e:
                print(f"❌ 调用模型失败：{e}")
                return

            tracker.record(response)
            message = response.choices[0].message

            if not message.tool_calls:
                # 没有工具调用 = 最终答案，结束循环
                print(f"\n✨ Agent 最终回答：\n{message.content}")
                break

            # 先把 assistant 的调用请求写进历史（协议要求：tool 消息必须紧跟它）
            messages.append(message.model_dump(exclude_none=True))

            # 模型一次可能返回多个 tool_calls，必须逐个执行、逐个回填，
            # 否则 API 会报 400：insufficient tool messages following tool_calls message
            for tool_call in message.tool_calls:
                name = tool_call.function.name
                arguments = tool_call.function.arguments

                print(f"🤖 Agent 决定调用工具: {name} (id={tool_call.id})")
                print(f"   模型传过来的参数: {arguments}")

                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": execute_tool(name, arguments),
                })
        else:
            print(f"\n⚠️ 已达到最大轮数 {MAX_STEPS}（可设环境变量 MAX_STEPS 调整），强制结束")
    finally:
        # 正常结束、401、网络错误，都会走这里，保证用量一定被打印
        tracker.print_summary()
