# Agent1 — 从零实现的 Function Calling Agent

用 `openai` SDK + DeepSeek，**不用任何 Agent 框架**，手写完整的 Agent 主循环：
模型决定调用哪个工具 → 本地执行 → 结果回填 → 再次请求，直到模型给出最终答案。

目的是把 Function Calling 的协议细节（`tool_calls` 配平、消息角色顺序、JSON Schema 生成）
和工程约束（轮数上限、token 计费、离线可测）拆开写清楚，而不是调一个 `AgentExecutor` 就结束。

日常使用时不需要读代码：启动网页，输入关键词就能看到带中文摘要的资讯卡片。

## 它能做什么

- **手写主循环**：`for` + `MAX_STEPS` 兜底，不做无限调用；一次返回多个 `tool_calls` 会全部执行、全部回填
- **工具注册表**：新增工具只改 `tools.py` 一处，`agent.py` 一行不动，JSON Schema 由 Pydantic 自动生成
- **真实工具**：`search_ai_news` 查 Hacker News 最近几天的 AI Agent 资讯，内置 8 秒超时、1 次退避重试、非 200 处理
- **Web 界面**：FastAPI + 原生 JS，输入关键词即可看到资讯卡片（AI 逐条中文摘要 + 原文链接）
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

# 4. 启动网页（日常入口）
.\venv\Scripts\python.exe -m uvicorn web.app:app --reload --port 8000
# 或双击 run_web.cmd，然后浏览器打开 http://127.0.0.1:8000

# 5. 离线自测（不联网、不花钱）
.\venv\Scripts\python.exe tests\smoke_test.py
.\venv\Scripts\python.exe tests\web_test.py

# 6. 看累计用量
.\venv\Scripts\python.exe usage_report.py --detail
```

## 页面说明

流程：输入关键词 → 后端抓 Hacker News → 调模型为每条生成一句中文摘要 → 渲染成卡片。

- 关键词、天数（1/3/7/30）、条数（3/5/8/10）都在页面上选，**不需要改任何代码**
- 抓取失败返回 502；摘要失败只影响摘要（卡片照常显示，顶部一条黄色提示）
- 每次搜索会真实调用一次模型生成摘要，费用可在 `usage.log` 里查到

## 命令行用法（可选）

```powershell
# 不带参数：交互式输入问题
.\venv\Scripts\python.exe main.py

# 带参数：直接提问
.\venv\Scripts\python.exe main.py "最近三天 AI agent 有什么技术资讯"
```

## 一次运行的输出

`tests/smoke_test.py` 的真实输出（用假 client，结果确定、可复现）：

```
👤 用户提问：测试问题
   📊 第 1 次调用：输入 100（缓存命中 0） + 输出 10 = 110 tokens
🤖 Agent 决定调用工具: search_ai_news (id=call_a)
   模型传过来的参数: {"query": "AI agent", "days": 3, "limit": 2}
🤖 Agent 决定调用工具: search_ai_news (id=call_b)
   模型传过来的参数: {"query": "LLM tool use", "days": 3, "limit": 2}
   📊 第 2 次调用：输入 200（缓存命中 0） + 输出 10 = 210 tokens
✨ Agent 最终回答：都查好了，适合学习！
[smoke_test] PASS：多工具调用 / 历史回填 / 用量记录 / 错误分类 全部正常
```

注意第 1 轮的 `输入 100` 与第 2 轮的 `输入 200`：历史会随轮数增长，这也是"为什么必须做上下文裁剪"的直接证据。

## 目录结构

```
Agent1/
├── main.py                 # 命令行入口：问题来自参数或交互输入
├── run.cmd                 # Windows 启动脚本（用项目 venv，绕开旧版 python）
├── run_web.cmd             # 一键启动网页版（uvicorn，端口 8000）
├── requirements.txt        # 依赖与版本
├── agent/
│   ├── __init__.py         # 包入口：统一 UTF-8 + 对外导出
│   ├── config.py           # .env 读取、system prompt、模型与价格、MAX_STEPS、创建 client
│   ├── tools.py            # 参数模型 + 实现 + 注册表 + 执行分发（含 HTTP 超时/重试）
│   ├── usage.py            # token 提取、日志、汇总、费用估算
│   ├── logging_setup.py    # 日志分流：CLI 打控制台，Web 只写 agent.log
│   ├── summarize.py        # 逐条中文摘要（JSON 输出，失败自动降级）
│   └── agent.py            # 主循环（唯一一份实现）
├── web/
│   ├── app.py              # FastAPI：GET / 页面，POST /api/search
│   └── index.html          # 原生 JS 单页，无构建步骤
├── usage_report.py         # 用量报表：按天汇总 + 逐条明细
├── tests/smoke_test.py     # 离线冒烟测试：主循环 / 协议 / 错误分类
├── tests/web_test.py       # Web 接口测试：正常 / 抓取失败 / 摘要降级 / 空结果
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
| HTTP 用 stdlib `urllib` 而不是 requests | 零新增依赖，clone 下来就能跑 | 重试、连接复用、超时细节要自己写 |
| 日志用 `logging` 而不是 `print` | CLI 打控制台、Web 只写 `agent.log`，两边互不污染 | 多 ~40 行初始化，且必须在入口调用 `configure()` |
| `client` 作为参数注入 | 测试可用假 client，零成本离线跑 | 略微增加调用方负担 |

## 已知限制

- **数据源单一**：只接 Hacker News（英文社区），未覆盖 arXiv、GitHub Trending、中文 RSS 等来源
- **单轮对话**：每次运行独立，无会话持久化、无历史裁剪
- **测试是脚本而不是 pytest**：两个 `*_test.py` 用 `assert` 写成，还没接入 CI
- **覆盖仍有缺口**：未覆盖跑满 `MAX_STEPS`、401、工具内部异常
- **摘要只看标题**：没有抓取正文，长文可能被概括得比较粗
- **没有流式输出**：摘要整体生成完才返回，5 条大约几秒
- **无并发限制**：本机自用没问题，公网部署前需要加频率限制

## Roadmap

1. 工具扩到 arXiv、GitHub Trending 等多源；加多轮会话
2. eval 脚本：固定用例集 + 工具选择准确率，作为改 prompt 的回归基线
3. 历史裁剪（token 预算）、多轮会话与记忆
4. 摘要改 SSE 流式输出；加并发限流与部署；工具接入 MCP

## 相关文档

- [`docs/代码导读.md`](docs/代码导读.md)：逐文件讲解、三个核心协议、面试题、一周练习计划

> 本仓库只放项目代码。求职材料（简历、投递记录、面经）在仓库外维护，不要提交进来。