"""agent.py 逐行注释读本（给读不懂 Python 的人）

说明：
- 本文件逻辑与 `agent/agent.py` **完全相同**，只是每行代码上方多了一句大白话。
- 阅读用。要改逻辑，请改 `agent/agent.py`，不要改这里（否则两份代码会分叉）。
- 运行：python docs/agent_annotated.py
"""

# 让类型注解在旧版本 Python 上也能用（比如写 list[dict] 而不报错），照抄即可
from __future__ import annotations

# 本文件在 docs/ 里，先把项目根目录塞进 sys.path，才能 import 到 agent 包
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 从 openai 库里拿两个"异常类型"，用来专门接住这两种错误
from openai import APIError, AuthenticationError

# 从 agent 文件夹下的 config.py 拿三个东西（轮数上限、模型名、建客户端的函数）
# 注：这里用 agent.xxx 而不是 .xxx，是为了让你能直接在根目录运行 python agent_annotated.py
from agent.config import MAX_STEPS, MODEL, SYSTEM_PROMPT, create_client

# 从 agent/tools.py 拿"给模型看的工具说明书"和"执行工具的函数"
from agent.tools import TOOLS, execute_tool

# 从 agent/usage.py 拿"记账员"这个类的模板
from agent.usage import UsageTracker


# def = 定义一个函数；冒号后面跟类型是"类型注解"，只是给人和 IDE 看的提示，Python 不强制检查
# question: str 表示"这个参数应该是字符串"；-> None 表示"这个函数不返回东西"
# client=None 表示这个参数可以不传，不传就是 None（后面用它换假客户端做测试）
def run_agent(question: str, client=None) -> None:
    # 三引号的是文档字符串（docstring），写给人看的说明，程序不会执行它
    """跑完一轮完整的 Agent 对话。

    client 参数是为了可测试性：传假 client 就能离线跑单元测试。
    """
    # `or` 短路：如果 client 是 None（假值），就用 create_client() 真建一个；否则用传进来的
    client = client or create_client()
    # 创建一个记账员实例（每跑一次对话，账本都是新的，不会和上次串账）
    tracker = UsageTracker()
    # 一个列表，里面装"消息"。第一条是 system（规则），第二条是用户的问题；
    # 这些消息（加上后面每一轮写回的 tool 结果）就是模型看到的全部工作记忆
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]

    # f"..." 是 f-string：花括号里可以直接放变量。\n 是换行
    print(f"👤 用户提问：{question}\n")

    # try/finally：中间不管正常结束还是报错，finally 里的代码一定会执行（保证账单一定打印）
    try:
        # range(1, MAX_STEPS + 1) 生成 1,2,3...MAX_STEPS；最多循环 8 次，防止无限调用烧钱
        # 变量名前面的下划线表示"我知道有它，但循环体里用不到"
        for _step in range(1, MAX_STEPS + 1):
            # 内层 try：只负责接住"调用模型"这一步可能出的错
            try:
                # 真正发网络请求：把模型名、整段对话历史、工具说明书一起发给服务端
                response = client.chat.completions.create(
                    model=MODEL, messages=messages, tools=TOOLS
                )
            # 专门接"Key 不对"这个错误（401）
            except AuthenticationError:
                # 打印人话提示，而不是让用户看一堆红色报错
                print(
                    "❌ API Key 无效（401）：请检查 DEEPSEEK_API_KEY 是否正确，"
                    "以及 BASE_URL 是否和该 Key 匹配（DeepSeek/中转/官方地址不能混用）。"
                )
                # 直接结束函数（但外层 finally 仍会执行）
                return
            # 接住其他所有接口层错误，把错误内容打出来
            except APIError as e:
                print(f"❌ 调用模型失败：{e}")
                return

            # 记账：从这次响应里取 token 用量，累加、打印、写日志
            tracker.record(response)
            # choices 是列表（模型可能给多个候选答案），取第 0 个；.message 是那条消息
            message = response.choices[0].message

            # 没有 tool_calls = 模型认为可以回答了 = 循环的终点
            if not message.tool_calls:
                # 把模型的文字回答打出来
                print(f"\n✨ Agent 最终回答：\n{message.content}")
                # break 跳出 for 循环，后面的 else 分支就不会执行
                break

            # 先把 assistant 这条"我要调工具"的消息写进历史（协议要求：tool 消息必须紧跟它）
            # model_dump() 把 SDK 对象转成普通字典；exclude_none=True 表示值为 None 的字段不要
            messages.append(message.model_dump(exclude_none=True))

            # 模型一次可能返回多个 tool_calls，必须逐个执行、逐个回填，
            # 否则 API 会报 400：insufficient tool messages following tool_calls message
            for tool_call in message.tool_calls:
                # 工具名，例如 "search_ai_news"
                name = tool_call.function.name
                # 参数是一段 JSON 字符串，例如 '{"query": "天气"}'，注意还是字符串，没有解析
                arguments = tool_call.function.arguments

                # 打印一下模型的决定，方便你观察它每一步在想什么
                print(f"🤖 Agent 决定调用工具: {name} (id={tool_call.id})")
                print(f"   模型传过来的参数: {arguments}")

                # 往历史里追加一条 role="tool" 的消息：这是"把工具结果送回给模型"的唯一方式
                # tool_call_id 必须和上面那个 id 一模一样，否则 API 报 400
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    # execute_tool 负责校验参数 + 执行 + 把结果或错误变成字符串
                    "content": execute_tool(name, arguments),
                })
        # for...else：循环"正常跑完"（没被 break）才执行；这里表示跑满 8 轮还没结束
        else:
            print(f"\n⚠️ 已达到最大轮数 {MAX_STEPS}（可设环境变量 MAX_STEPS 调整），强制结束")
    # 不管上面发生什么（正常结束、401、网络错误），这里的代码都会执行
    finally:
        # 这一次运行一共花了多少 token、多少多少钱
        tracker.print_summary()
