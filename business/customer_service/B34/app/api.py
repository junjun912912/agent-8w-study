"""
api.py — FastAPI 客服接口
==========================
端点：
    POST /api/ask         — 客服问答（核心）
    GET  /api/stats       — 服务状态
    GET  /health          — 健康检查
    GET  /metrics         — Prometheus 抓取（复用 Week05 去 charset trick）

特性：
    - on_startup 预初始化 Service（Week04 同款经验：避免首请求卡顿）
    - loguru JSON 日志
    - Prometheus 埋点自动随 request 变化
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from contextlib import asynccontextmanager

# 项目根
ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from loguru import logger
from prometheus_client import generate_latest, REGISTRY, CONTENT_TYPE_LATEST

from .service import CustomerService
from .database import KnowledgeDB
from .rag_fallback import RAGFallback
from .metrics import CS_APP_INFO

CS_APP_INFO.labels(version="0.1.0").inc()


# ===========================================================================
# Lifespan（on_startup + on_shutdown）
# ===========================================================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    # ---- 启动 ----
    logger.info("🚀 Customer Service API 启动中...")
    db = KnowledgeDB()
    rag = RAGFallback()
    service = CustomerService(db=db, rag=rag)
    app.state.service = service
    app.state.started_at = __import__("time").time()
    logger.info(f"✅ 启动完成 @ rag_available={rag.available}")

    yield

    # ---- 关闭 ----
    logger.info("👋 Customer Service API 关闭")


# ===========================================================================
# App 工厂
# ===========================================================================
def create_app() -> FastAPI:
    app = FastAPI(
        title="Agent-8W Customer Service",
        version="0.1.0",
        lifespan=lifespan,
    )

    @app.post("/api/ask")
    async def ask(request: Request) -> JSONResponse:
        body = await request.json()
        question = body.get("question", "")
        if not question or len(question.strip()) < 2:
            return JSONResponse({"error": "question is required"}, status=400)

        service: CustomerService = request.app.state.service
        result = service.ask(question)
        return JSONResponse(result)

    @app.get("/api/stats")
    async def stats(request: Request) -> JSONResponse:
        service: CustomerService = request.app.state.service
        return JSONResponse({
            **service.get_stats(),
            "uptime_seconds": __import__("time").time() - request.app.state.started_at,
        })

    @app.get("/health")
    async def health() -> JSONResponse:
        return JSONResponse({"status": "ok", "version": "0.1.0"})

    @app.get("/metrics")
    async def metrics() -> Response:
        # Week05 同款：去掉 charset（aiohttp/FastAPI 都有这问题）
        ct = CONTENT_TYPE_LATEST.split(";")[0].strip() or "text/plain"
        return Response(content=generate_latest(REGISTRY), media_type=ct)

    return app


app = create_app()


# ===========================================================================
# CLI：直接跑
# ===========================================================================
if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("CS_PORT", "8030"))
    uvicorn.run(app, host="0.0.0.0", port=port)
