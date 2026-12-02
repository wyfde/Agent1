"""Web 层：把「抓资讯 + 生成摘要」包成一个接口和一个页面。

数据流：
    GET  /            → 返回页面
    POST /api/search  → fetch_news() 抓真实数据 → summarize_items() 逐条生成中文摘要

设计取舍：抓取和摘要分成两步而不是让 Agent 走完整循环。
因为页面需要"每条资讯"的结构化数据，而 Agent 只返回一段自然语言；
摘要失败时页面仍能显示资讯本身（优雅降级）。
"""

from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from agent.config import BASE_DIR, get_client
from agent.logging_setup import configure
from agent.summarize import summarize_items
from agent.tools import fetch_news
from agent.usage import UsageTracker

WEB_DIR = os.path.dirname(os.path.abspath(__file__))
INDEX_FILE = os.path.join(WEB_DIR, "index.html")
AGENT_LOG = os.path.join(BASE_DIR, "agent.log")

# Web 模式下日志只写文件：控制台留给 uvicorn 自己的访问日志
configure(verbose=False, log_file=AGENT_LOG)

app = FastAPI(title="Agent1 资讯", description="查最近的 AI Agent 技术资讯并生成中文摘要")


class SearchRequest(BaseModel):
    query: str = Field(default="AI agent", min_length=1, max_length=100)
    days: int = Field(default=3, ge=1, le=30, description="最近几天")
    limit: int = Field(default=5, ge=1, le=10, description="返回几条")


class NewsItem(BaseModel):
    title: str
    url: str
    points: int
    comments: int
    date: str
    summary: str = ""


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    with open(INDEX_FILE, encoding="utf-8") as f:
        return f.read()


@app.post("/api/search", response_model=None)
def search(req: SearchRequest):
    """先抓数据（不花 token），再尝试生成摘要（失败只降级，不报错）。"""
    try:
        items = fetch_news(req.query, req.days, req.limit)
    except RuntimeError as e:
        return JSONResponse(
            {"error": f"抓取失败：{e}", "items": [], "warning": ""}, status_code=502
        )

    if not items:
        return {
            "items": [],
            "warning": f"最近 {req.days} 天没有找到与「{req.query}」相关的资讯，试试放宽天数或换关键词。",
        }

    warnings: list[str] = []
    summaries: list[str] = [""] * len(items)
    try:
        # get_client() 是进程内单例：复用连接池，避免每个请求都重新握手
        client = get_client()
        summaries = summarize_items(client, items, tracker=UsageTracker())
    except SystemExit as e:
        warnings.append(f"未生成摘要：{e}")
    except Exception as e:  # 摘要属于增强能力，任何失败都不该让页面整体失败
        warnings.append(f"摘要生成失败：{e}")

    return {
        "query": req.query,
        "days": req.days,
        "items": [NewsItem(**item, summary=summary) for item, summary in zip(items, summaries)],
        "warning": "；".join(warnings),
    }