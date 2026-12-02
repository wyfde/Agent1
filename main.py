"""demo1 入口：配置好 .env 后运行。

⚠️ 本项目需要 Python 3.9+。
Windows 上如果 `python` 指向了旧版本（比如 Anaconda 3.6），会报
`SyntaxError: future feature annotations is not defined`。
推荐直接用项目自带的虚拟环境运行：

    .\\venv\\Scripts\\python.exe main.py

或者双击/执行 `run.cmd`。
"""

import sys

# 先做版本检查，避免旧解释器抛出一堆看不懂的 SyntaxError
if sys.version_info < (3, 9):
    raise SystemExit(
        f"需要 Python 3.9 及以上，当前是 {sys.version.split()[0]}。\n"
        "请改用虚拟环境运行：.\\venv\\Scripts\\python.exe main.py"
    )

from agent.agent import run_agent  # noqa: E402  (必须在版本检查之后导入)


if __name__ == "__main__":
    run_agent("帮我查一下今天适不适合学 AI")
