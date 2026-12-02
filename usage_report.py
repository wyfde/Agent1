"""查看 usage.log 里记录的真实 token 消耗。

用法：
    python usage_report.py            # 按天汇总
    python usage_report.py --detail   # 再列出每一次请求
    python usage_report.py --today    # 只看今天

数据来源：main.py 每次调用 API 后写入的 usage.log（字段直接取自 response.usage）。
"""

import json
import os
import sys
from collections import defaultdict
from datetime import date

from agent.usage import USAGE_LOG as LOG  # noqa: E402  (import agent 时会统一设置控制台编码)


def main() -> None:
    if not os.path.exists(LOG):
        print(f"还没有 {LOG}，先运行一次 python main.py")
        return

    detail = "--detail" in sys.argv
    only_today = "--today" in sys.argv
    today = date.today().isoformat()

    rows = []
    with open(LOG, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if only_today and not str(r.get("time", "")).startswith(today):
                continue
            rows.append(r)

    if not rows:
        print("没有匹配的记录。")
        return

    totals = defaultdict(lambda: {"calls": 0, "prompt": 0, "cached": 0,
                                  "completion": 0, "total": 0, "models": set()})
    for r in rows:
        day = str(r.get("time", ""))[:10]
        t = totals[day]
        t["calls"] += 1
        t["prompt"] += r.get("prompt_tokens", 0)
        t["cached"] += r.get("cached_tokens", 0)
        t["completion"] += r.get("completion_tokens", 0)
        t["total"] += r.get("total_tokens", 0)
        t["models"].add(r.get("model_served") or r.get("model_requested") or "?")

    print(f"日志文件：{LOG}\n")
    print(f"{'日期':<12}{'调用':>4}{'输入':>10}{'缓存命中':>10}{'输出':>10}{'合计':>10}  模型")
    grand = {"calls": 0, "prompt": 0, "cached": 0, "completion": 0, "total": 0}
    for day in sorted(totals):
        t = totals[day]
        for k in grand:
            grand[k] += t[k]
        print(f"{day:<12}{t['calls']:>4}{t['prompt']:>10,}{t['cached']:>10,}"
              f"{t['completion']:>10,}{t['total']:>10,}  {', '.join(sorted(t['models']))}")
    print("-" * 72)
    print(f"{'合计':<12}{grand['calls']:>4}{grand['prompt']:>10,}{grand['cached']:>10,}"
          f"{grand['completion']:>10,}{grand['total']:>10,}")

    if detail:
        print("\n每次请求明细：")
        print(f"{'时间':<22}{'调用':>4}{'输入':>8}{'缓存':>8}{'输出':>8}{'合计':>8}  request_id")
        for r in rows:
            print(f"{str(r.get('time', '')):<22}{r.get('call', 0):>4}"
                  f"{r.get('prompt_tokens', 0):>8,}{r.get('cached_tokens', 0):>8,}"
                  f"{r.get('completion_tokens', 0):>8,}{r.get('total_tokens', 0):>8,}"
                  f"  {r.get('request_id', '')}")


if __name__ == "__main__":
    main()
