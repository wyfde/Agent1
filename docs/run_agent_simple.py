"""run_agent 的“拍平版”：只保留骨架，把嵌套拆成小函数。

对比正式版 agent/agent.py，这里做了两件事：
1. 把“问一次模型”抽成 ask_model()；
2. 把“执行这一轮的所有工具并写回历史”抽成 run_tools()。

于是主函数从 50 行缩到 10 行，读起来接近伪代码。
为了让结构一眼看清，这里**故意省略了 try/except 错误处理和用量汇总**，
正式版里那些代码是工程需要，不是逻辑本身。

运行：python docs/run_agent_simple.py   （会产生一次真实 API 调用）
"""

import os
import sys

# 本文件在 docs/ 里，先把项目根目录塞进 sys.path，才能 import 到 agent 包
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent.config import MAX_STEPS, MODEL, create_client
from agent.tools import TOOLS, execute_tool
from agent.usage import UsageTracker


def ask_model(client, messages):
    """把当前对话发给模型，拿回它这一轮说的话。"""
    response = client.chat.completions.create(
        model=MODEL, messages=messages, tools=TOOLS
    )
    return response


def run_tools(message, messages):
    """模型这一轮要用的工具，全执行一遍，结果写回 messages。

    两件事必须成对出现：
    - 先把 assistant 的 tool_calls 消息存进历史；
    - 再为每个 tool_call 存一条 role="tool" 的结果。
    """
    messages.append(message.model_dump(exclude_none=True))

    for tool_call in message.tool_calls:
        name = tool_call.function.name
        arguments = tool_call.function.arguments
        print(f"🤖 调用工具 {name}，参数 {arguments}")

        messages.append({
            "role": "tool",
            "tool_call_id": tool_call.id,
            "content": execute_tool(name, arguments),
        })


def run_agent(question, client=None):
    """主循环：问 → 判断 → 执行 → 再问，直到模型不再要工具。"""
    client = client or create_client()
    tracker = UsageTracker()
    messages = [{"role": "user", "content": question}]

    for step in range(1, MAX_STEPS + 1):
        display_step = f"[第 {step} 回合]"

        response = ask_model(client, messages)
        tracker.record(response)
        message = response.choices[0].message

        if not message.tool_calls:
            print(f"{display_step} 模型给出了最终答案：\n{message.content}")
            break

        print(f"{display_step} 模型要求调用 {len(message.tool_calls)} 个工具")
        run_tools(message, messages)

    tracker.print_summary()


if __name__ == "__main__":
    run_agent("帮我查一下今天适不适合学 AI")
