"""
青盾 QingShield —— 应用入口

启动：
    python run.py            # 或 uvicorn app.main:app --reload
访问：
    http://127.0.0.1:8000
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .api import router
from .config import APP_NAME, APP_SUBTITLE, DB_PATH, VERSION, WEB_DIR

API_DOC = """
## 青盾 QingShield · 青年账户安全守护平台

| 模块 | 接口 |
| --- | --- |
| 驾驶舱 | `GET /api/overview` |
| 交易列表与详情 | `GET /api/transactions`、`GET /api/transactions/{id}` |
| 实时评分 | `POST /api/score`（`{"scenario":"shuadan"}`） |
| 资金图谱 | `GET /api/graph` |
| 案例智库 | `GET /api/cases?q=刷单` |
| 模型治理 | `GET /api/model/metrics`、`POST /api/model/settings` |
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not DB_PATH.exists():
        print("[青盾] 未检测到演示数据，正在自动生成……")
        from .seed import build

        build(verbose=True)
    else:
        db.init_db()
    # 预热图谱缓存，保证首笔评分也保持在毫秒级
    try:
        from .engine import graph

        graph.analyze()
    except Exception as exc:  # 预热失败不影响主流程
        print(f"[青盾] 图谱预热跳过：{exc}")
    yield


app = FastAPI(
    title=f"{APP_NAME} · {APP_SUBTITLE}",
    version=VERSION,
    description=API_DOC,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)

WEB_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/assets", StaticFiles(directory=str(WEB_DIR / "assets")), name="assets")


@app.get("/", include_in_schema=False)
def index():
    page = WEB_DIR / "index.html"
    if not page.exists():
        return JSONResponse({"message": "前端页面缺失", "path": str(page)}, status_code=500)
    return FileResponse(page)


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    icon = WEB_DIR / "assets" / "favicon.svg"
    if icon.exists():
        return FileResponse(icon, media_type="image/svg+xml")
    return JSONResponse({}, status_code=204)


@app.get("/api/health", include_in_schema=False)
def health():
    return {"status": "ok", "version": VERSION, "db": Path(DB_PATH).name}
