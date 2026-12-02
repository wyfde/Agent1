"""Web 层测试：不启动服务器、不联网、不花钱。

做法是直接调用 /api/search 的处理函数，并把两个外部依赖换掉：
    fetch_news     → 假数据
    get_client     → 假的 client（摘要函数也一起替换）

用法：.\\venv\\Scripts\\python.exe tests\\web_test.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pydantic import ValidationError  # noqa: E402

import web.app as web_app  # noqa: E402
from web.app import SearchRequest  # noqa: E402

FAKE_ITEMS = [
    {"title": "Show HN: 开源 Agent 框架", "url": "https://example.com/a",
     "points": 12, "comments": 3, "date": "2026-12-01"},
    {"title": "The state of AI agents", "url": "https://example.com/b",
     "points": 8, "comments": 1, "date": "2026-12-01"},
]


def main() -> None:
    request = SearchRequest(query="AI agent", days=3, limit=2)

    # 1) 正常路径：抓取成功 + 摘要成功
    web_app.fetch_news = lambda q, d, l: [dict(item) for item in FAKE_ITEMS]
    web_app.get_client = lambda: object()
    web_app.summarize_items = lambda client, items, tracker=None: ["摘要一", "摘要二"]

    data = web_app.search(request)
    assert len(data["items"]) == 2, "应返回 2 条"
    assert data["items"][0].summary == "摘要一", "摘要应按顺序对应"
    assert data["items"][1].url == "https://example.com/b", "链接不能丢"
    assert not data["warning"], "正常路径不应有警告"

    # 2) 抓取失败：返回 502，且带错误文案
    def boom(q, d, l):
        raise RuntimeError("连接超时")

    web_app.fetch_news = boom
    response = web_app.search(request)
    assert response.status_code == 502, "抓取失败应返回 502"

    # 3) 摘要失败（没配 Key）：卡片仍返回，只是摘要为空 + 一条警告
    web_app.fetch_news = lambda q, d, l: [dict(item) for item in FAKE_ITEMS]

    def no_key():
        raise SystemExit("未配置 API Key")

    web_app.get_client = no_key
    data = web_app.search(request)
    assert len(data["items"]) == 2, "摘要失败不能影响资讯展示"
    assert data["items"][0].summary == "", "摘要应为空字符串而不是报错"
    assert "API Key" in data["warning"], "应提示摘要失败原因"

    # 4) 空结果：给出可操作的提示
    web_app.fetch_news = lambda q, d, l: []
    data = web_app.search(request)
    assert data["items"] == [], "空结果应返回空列表"
    assert "没有找到" in data["warning"], "空结果要给出提示"

    # 5) 参数校验：超出范围的 days 在进函数前就被拦下（FastAPI 会返回 422）
    try:
        SearchRequest(query="x", days=999, limit=5)
    except ValidationError:
        pass
    else:
        raise AssertionError("days=999 应触发校验错误")

    print("[web_test] PASS：正常路径 / 抓取失败 / 摘要降级 / 空结果 / 参数校验 全部正常")


if __name__ == "__main__":
    main()