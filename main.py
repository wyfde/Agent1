"""demo1 命令行入口。日常使用请走网页版：run_web.cmd → http://127.0.0.1:8000

用法：
    .\\venv\\Scripts\\python.exe main.py                     # 交互式输入问题
    .\\venv\\Scripts\\python.exe main.py "最近三天 AI agent 有什么资讯"   # 直接带问题
"""

import sys

# 先做版本检查，避免旧解释器抛出一堆看不懂的 SyntaxError
if sys.version_info < (3, 9):
    raise SystemExit(
        f"需要 Python 3.9 及以上，当前是 {sys.version.split()[0]}。\n"
        "请改用虚拟环境运行：.\\venv\\Scripts\\python.exe main.py"
    )

from agent.agent import run_agent  # noqa: E402  (必须在版本检查之后导入)
from agent.logging_setup import configure  # noqa: E402


if __name__ == "__main__":
    # 命令行模式：日志打到控制台，保持原来的阅读体验
    configure(verbose=True)

    # 有参数就用参数，没有就等用户输入 —— 不再写死问题
    question = " ".join(sys.argv[1:]).strip() or input("请输入你的问题：").strip()
    if not question:
        raise SystemExit("没有输入问题，已退出。")
    run_agent(question)
