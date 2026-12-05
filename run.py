"""
青盾 QingShield —— 一键启动脚本

    python run.py            # 默认 http://127.0.0.1:8000
    python run.py 8080       # 指定端口

首次启动若 data/qingshield.db 不存在，会自动生成演示数据（约 20-40 秒）。
"""
from __future__ import annotations

import sys
import threading
import webbrowser

import uvicorn


def _open_browser(url: str, delay: float = 1.5) -> None:
    timer = threading.Timer(delay, lambda: webbrowser.open(url))
    timer.daemon = True
    timer.start()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    url = f"http://127.0.0.1:{port}"
    print(f"青盾 QingShield 正在启动：{url}    （Ctrl+C 停止）")
    _open_browser(url)
    uvicorn.run("app.main:app", host="127.0.0.1", port=port, log_level="info")
