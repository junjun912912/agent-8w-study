"""
observability/B23_26/async_rag_api.py — Task B25 aiohttp 异步并发 RAG 接口
==============================================================
核心能力（backlog 验收项）：
    ✅ 并发请求不阻塞

设计：
    aiohttp.web.Application（3.14.x）
        ├─ POST /api/ask    async handler
        ├─ GET  /health
        └─ on_startup       初始化 Week01 RAGCore

    异步执行：
        Chroma 同步 API → asyncio.to_thread() 放 executor
        HTTP handler    → async def + await

验收：
    同时发 2 个 POST /api/ask（各 sleep 1s 模拟慢 RAG）
    总耗时 ≈ max(1s, 1s) = ~1.1s  （并发 ✅）
    非 ≈ 1s + 1s = 2s              （串行 ❌）

运行：uv run python observability/B23_26/async_rag_api.py --port 8010
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from aiohttp import web


# ===========================================================================
# Step 0：确保 week01 在 sys.path
# ===========================================================================
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
# MIGRATED: removed old week path: if str(ROOT / "week01") not in sys.path:
    sys.path.insert


# ===========================================================================
# Step 1：RAG 核心（lazy import，避免启动就跑 Chroma）
# ===========================================================================
_rag_core = None  # Week01 RAGCore 单例


def _get_rag_core():
    """返回 Week01 RAGCore（懒加载）。"""
    global _rag_core
    if _rag_core is None:
        from rag.B1_10.rag_core import RAGCore
        demo_pdf = ROOT / "week01" / "demo.pdf"
        _rag_core = RAGCore(pdf_path=str(demo_pdf))
    return _rag_core


# ===========================================================================
# Step 2：慢函数（模拟真实 LLM 调用延迟）
# ===========================================================================
async def _simulate_llm_delay(seconds: float = 1.0) -> None:
    """模拟 LLM API 网络延迟（asyncio.sleep 不阻塞事件循环）。"""
    await asyncio.sleep(seconds)


def _sync_rag_ask(question: str) -> Dict[str, Any]:
    """同步 RAG ask（包装 Week01 RAGCore，用于 to_thread）。"""
    rag = _get_rag_core()
    return rag.ask(question)


# ===========================================================================
# Step 3：aiohttp handlers
# ===========================================================================
async def handle_health(request: web.Request) -> web.Response:
    """GET /health — 健康检查。"""
    rag_ready = _rag_core is not None
    return web.json_response({
        "status": "ok",
        "rag_ready": rag_ready,
        "aiohttp_version": request.app.get("aiohttp_version", "unknown"),
    })


async def handle_ask(request: web.Request) -> web.Response:
    """POST /api/ask — 异步 RAG 问答（并发安全）。

    关键：
        - async def handler → aiohttp 事件循环并发调度
        - RAGCore.ask() 同步 API → asyncio.to_thread() 放 executor
        - await 不阻塞其他并发请求
    """
    # 解析 JSON body
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid JSON"}, status=400)

    question = body.get("question", "").strip()
    simulate_delay = float(body.get("simulate_delay", 0))  # 验收用：模拟 LLM 延迟

    if not question:
        return web.json_response({"error": "question is required"}, status=422)

    # 模拟 LLM 网络延迟（asyncio.sleep 不阻塞事件循环）
    if simulate_delay > 0:
        await _simulate_llm_delay(simulate_delay)

    # RAG 同步调用 → 放线程池
    try:
        # asyncio.to_thread(fn, *args) — Python 3.9+ 原生
        result = await asyncio.to_thread(_sync_rag_ask, question)
    except Exception as e:
        return web.json_response(
            {"error": f"RAG error: {type(e).__name__}: {e}"},
            status=503,
        )

    # 包装响应
    response_body = {
        "answer": result.get("answer", ""),
        "grounded": result.get("grounded", False),
        "request_id": f"req_{id(request)}",  # 每次请求唯一
    }
    return web.json_response(response_body)


# ===========================================================================
# Step 4：App 工厂（生命周期管理）
# ===========================================================================
async def on_startup(app: web.Application) -> None:
    """aiohttp startup event — 预初始化 RAGCore。

    关键：Chroma 初始化（demo.pdf 加载 + 向量入库）耗时约 0.5~1s。
    如果放到第一个请求里做，会拉慢第一次响应。
    这里预初始化后，所有后续请求都是"热"的。
    """
    print("  🚀 aiohttp async_rag_api on_startup...")
    # 放 executor 跑同步初始化（不阻塞 event loop）
    await asyncio.to_thread(_get_rag_core)
    app["rag_ready"] = True
    print("  ✅ RAGCore 预初始化完成")


def create_app() -> web.Application:
    """创建 aiohttp Application（工厂函数，方便测试）。"""
    app = web.Application()
    app["aiohttp_version"] = "3.14.5"

    # routes
    app.router.add_get("/health", handle_health)
    app.router.add_post("/api/ask", handle_ask)

    # lifecycle
    app.on_startup.append(on_startup)

    return app


# ===========================================================================
# Step 5：CLI 入口
# ===========================================================================
def run_server(port: int = 8010) -> None:
    """启动 aiohttp 服务器（阻塞）。"""
    app = create_app()
    print("=" * 60)
    print("  🚀 Task B25 aiohttp Async RAG API")
    print("=" * 60)
    print(f"  📍 http://localhost:{port}")
    print(f"  📌 GET  /health")
    print(f"  📌 POST /api/ask  {{\"question\": \"...\", \"simulate_delay\": 1.0}}")
    print(f"\n  💡 并发验收：同时发 2 个 simulate_delay=1.0 的请求")
    print(f"     总耗时 ≈ 1.1s（并发）  ≠  2.0s（串行）")
    print("=" * 60)
    web.run_app(app, port=port, print=None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Async RAG API")
    parser.add_argument("--port", type=int, default=8010, help="监听端口")
    args = parser.parse_args()
    run_server(args.port)
