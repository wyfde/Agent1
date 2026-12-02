# Agent1 — 从零实现的 Function Calling Agent

用 `openai` SDK + DeepSeek，**不用任何 Agent 框架**，手写完整的 Agent 主循环：
模型决定调用哪个工具 → 本地执行 → 结果回填 → 再次请求，直到模型给出最终答案。

目的是把 Function Calling 的协议细节（`tool_calls` 配平、消息角色顺序、JSON Schema 生成）
和工程约束（轮数上限、token 计费、离线可测）拆开写清楚，而不是调一个 `AgentExecutor` 就结束。

## 它能做什么

- **手写主循环**：`for` + `MAX_STEPS` 兜底，不做无限调用；一次返回多个 `tool_calls` 会全部执行、全部回填
- **工具注册表**：新增工具只改 `tools.py` 一处，`agent.py` 一行不动，JSON Schema 由 Pydantic 自动生成
- **system prompt 约束**：角色、工具使用边界、失败处理都集中在 `config.py` 一处，不放主循环
- **错误分类**：参数错误回传给模型让它自己改；工具内部 bug 只记日志、回固定文案，避免模型反复重试坏调用
- **返回值兜底**：工具返回 dict/list 也能安全转成字符串，不会让 `tool` 消息变成非法类型
- **token 计费**：每次调用落一行 JSONL 到 `usage.log`，可按天汇总、逐条与平台账单对账
- **离线冒烟测试**：注入假 client，不联网、不花钱、秒级验证消息序列与用量记录

## 架构

```
main.py                        入口，只负责调用
  └─ agent.run_agent()
       ├─ config.create_client()      OpenAI SDK → DeepSeek / 官方 OpenAI
       ├─ tools.TOOLS                 注册表 → 给模型看的 tools 数组（JSON Schema）
       ├─ tools.execute_tool()        校验参数 → 执行 → 返回字符串（错误也返回文本）
       └─ usage.UsageTracker()        record() 记账 → usage.log（JSONL）

依赖方向：main → agent → {config, tools, usage}；tools 与 usage 互不依赖。
```

主循环每一步：

```python
for _step in range(1, MAX_STEPS + 1):
    response = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS)
    tracker.record(response)                    # 记 token
    message = response.choices[0].message
    if not message.tool_calls:                  # 不再要工具 = 最终答案
        break
    messages.append(message.model_dump(exclude_none=True))   # 先存 assistant 的调用请求
    for tc in message.tool_calls:                            # 再逐个回填结果
        messages.append({"role": "tool", "tool_call_id": tc.id,
                         "content": execute_tool(tc.function.name, tc.function.arguments)})
```

## 快速开始

需要 Python 3.9+（推荐 3.10）。下面以 Windows PowerShell 为例，自带 venv 已包含依赖。

```powershell
# 1. 建环境（已有 venv 可跳过）
py -3.10 -m venv venv

# 2. 装依赖
.\venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. 配 Key
Copy-Item .env.example .env
notepad .env          # 填 DEEPSEEK_API_KEY

# 4. 跑一次
.\venv\Scripts\python.exe main.py
# 或双击 run.cmd

# 5. 离线自测（不联网、不花钱）
.\venv\Scripts\python.exe tests\smoke_test.py

# 6. 看累计用量
.\venv\Scripts\python.exe usage_report.py --detail
```

## 一次运行的输出

`tests/smoke_test.py` 的真实输出（用假 client，结果确定、可复现）：

```
👤 用户提问：测试问题
   📊 第 1 次调用：输入 100（缓存命中 0） + 输出 10 = 110 tokens
🤖 Agent 决定调用工具: search_web (id=call_a)
   模型传过来的参数: {"query": "今天天气"}
🤖 Agent 决定调用工具: search_web (id=call_b)
   模型传过来的参数: {"query": "AI 学习"}
   📊 第 2 次调用：输入 200（缓存命中 0） + 输出 10 = 210 tokens
✨ Agent 最终回答：都查好了，适合学习！
[smoke_test] PASS：多工具调用 / 历史回填 / 用量记录 全部正常
```

注意第 1 轮的 `输入 100` 与第 2 轮的 `输入 200`：历史会随轮数增长，这也是"为什么必须做上下文裁剪"的直接证据。

## 目录结构

```
Agent1/
├── main.py                 # 入口：版本检查 + 调用 run_agent()
├── run.cmd                 # Windows 启动脚本（用项目 venv，绕开旧版 python）
├── requirements.txt        # 依赖与版本
├── agent/
│   ├── __init__.py         # 包入口：统一 UTF-8 + 对外导出
│   ├── config.py           # .env 读取、system prompt、模型与价格、MAX_STEPS、创建 client
│   ├── tools.py            # 参数模型 + 实现 + 注册表 + 执行分发
│   ├── usage.py            # token 提取、日志、汇总、费用估算
│   └── agent.py            # 主循环（唯一一份实现）
├── usage_report.py         # 用量报表：按天汇总 + 逐条明细
├── tests/smoke_test.py     # 离线冒烟测试
└── docs/
    ├── 代码导读.md          # 结构、数据流、协议、面试题、练习计划
    ├── agent_annotated.py  # 学习副本：agent.py 的逐行大白话注释（不参与运行）
    └── run_agent_simple.py # 学习副本：把主循环拆成两个小函数的精简版（不参与运行）
```

`docs/` 下的两个 `.py` 是阅读材料，**不参与运行**，改逻辑只改 `agent/`。

## 设计取舍

| 决定 | 理由 | 代价 |
|---|---|---|
| 不用 LangChain | 循环只有 30 行，框架会把它藏起来；面试要能讲清协议 | 记忆、检索、多 Agent 都得自己写 |
| 自己写 `load_dotenv` | 少一个依赖，且能控制"已存在的环境变量优先" | 不支持 `export`、行内注释等语法 |
| 工具错误返回文本而不是抛异常 | 让模型看到错误并自我修正，这是 Agent 的纠错回路 | 必须区分"参数错"和"内部故障"，否则模型会重试坏调用 |
| system prompt 放在 config.py | 行为可调、可被环境变量覆盖，主循环保持干净 | prompt 变长会持续消耗 prompt token |
| 只用 `print`，不引日志库 | 当前是本地脚本，输出即给人看 | 没有级别、没有 trace_id，无法上服务 |
| `client` 作为参数注入 | 测试可用假 client，零成本离线跑 | 略微增加调用方负担 |

## 已知限制

- **工具是模拟实现**：`search_web` 返回写死文本，没有真实外部调用，因此没有验证过超时、限流、非 200、鉴权过期
- **没有超时与重试策略**：`OpenAI()` 未显式设置 `timeout` / `max_retries`，网络卡住时按 SDK 默认值等待
- **单轮对话**：每次运行独立，无会话持久化、无历史裁剪
- **测试覆盖窄**：只测 happy path 与工具错误分类，未覆盖跑满 `MAX_STEPS`、401、工具内部异常

## Roadmap

1. 真实工具（HTTP 搜索）+ 超时/重试/非 200 处理
2. eval 脚本：固定用例集 + 工具选择准确率，作为改 prompt 的回归基线
3. 历史裁剪（token 预算）、多轮会话与记忆
4. FastAPI + SSE 流式输出；工具接入 MCP

## 相关文档

- [`docs/代码导读.md`](docs/代码导读.md)：逐文件讲解、三个核心协议、面试题、一周练习计划

> 本仓库只放项目代码。求职材料（简历、投递记录、面经）在仓库外维护，不要提交进来。