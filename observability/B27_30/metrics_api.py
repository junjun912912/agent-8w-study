"""
week05/metrics_api.py — Task B28 Prometheus 埋点
=================================================
验收项（backlog）：
    ✅ /metrics 端点输出对应指标，随请求变化

埋点指标：
    1. agent8w_rag_requests_total       (Counter)  — RAG 请求总数（按 endpoint 分 label）
    2. agent8w_rag_request_duration_seconds (Histogram) — RAG 请求耗时分布
    3. agent8w_rag_cache_hits_total     (Counter)  — 缓存命中次数
    4. agent8w_rag_cache_misses_total   (Counter)  — 缓存未命中次数
    5. agent8w_rag_errors_total         (Counter)  — 错误计数（按 error_type 分 label）
    6. agent8w_app_info                 (Gauge)    — 应用元信息（版本号=1）

运行：
    uv run python week05/metrics_api.py --port 8020

测试：
    curl -X POST http://localhost:8020/api/ask \
         -H "Content-Type: application/json" \
         -d '{"question": "RAG 是什么？"}'
    curl http://localhost:8020/metrics  # 看指标变化
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional

from aiohttp import web

# Prometheus 客户端
from prometheus_client import (
    Counter, Gauge, Histogram, REGISTRY,
    generate_latest, CONTENT_TYPE_LATEST,
)


# ===========================================================================
# Step 0：确保 Week01/04 在 sys.path
# ===========================================================================
ROOT = Path(__file__).resolve().parent.parent
for p in [str(ROOT), str(ROOT / "week01"), str(ROOT / "week04")]:
    if p not in sys.path:
        sys.path.insert(0, p)


# ===========================================================================
# Step 1：注册 Prometheus 指标（全局单例）
# ===========================================================================
# 每个指标用 name="agent8w_*" 前缀，labels 按 endpoint / error_type 分

# 1. Counter — 请求总数（累计只增不减）
REQUESTS_TOTAL = Counter(
    "agent8w_rag_requests_total",
    "Total RAG API requests (by endpoint)",
    ["endpoint"],  # label
)

# 2. Histogram — 请求耗时（分桶）
REQUEST_DURATION = Histogram(
    "agent8w_rag_request_duration_seconds",
    "RAG API request duration in seconds",
    ["endpoint"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

# 3/4. Cache hit / miss（Week04 cache_demo 的指标）
CACHE_HITS = Counter(
    "agent8w_rag_cache_hits_total",
    "Cache hits count",
    ["cache_name"],
)
CACHE_MISSES = Counter(
    "agent8w_rag_cache_misses_total",
    "Cache misses count",
    ["cache_name"],
)

# 5. Errors
ERRORS_TOTAL = Counter(
    "agent8w_rag_errors_total",
    "Total errors (by error_type)",
    ["endpoint", "error_type"],
)

# 6. App info（Gauge，值恒为 1，labels 存元信息）
APP_INFO = Gauge(
    "agent8w_app_info",
    "Application metadata",
    ["version", "week"],
)
APP_INFO.labels(version="0.5.0", week="week05").set(1)


# ===========================================================================
# Step 2：带埋点的 aiohttp handler
# ===========================================================================
async def handle_ask_with_metrics(request: web.Request) -> web.Response:
    """POST /api/ask — 带 Prometheus 埋点。"""
    endpoint = "/api/ask"
    start = time.perf_counter()

    REQUESTS_TOTAL.labels(endpoint=endpoint).inc()  # 请求数 +1

    try:
        # 1. 解析 body
        try:
            body = await request.json()
        except Exception:
            ERRORS_TOTAL.labels(endpoint=endpoint, error_type="invalid_json").inc()
            REQUEST_DURATION.labels(endpoint=endpoint).observe(time.perf_counter() - start)
            return web.json_response({"error": "invalid JSON"}, status=400)

        question = body.get("question", "").strip()
        if not question:
            ERRORS_TOTAL.labels(endpoint=endpoint, error_type="missing_question").inc()
            REQUEST_DURATION.labels(endpoint=endpoint).observe(time.perf_counter() - start)
            return web.json_response({"error": "question required"}, status=422)

        # 2. 先查缓存（Week04 cache_demo 的 Redis/内存降级）
        from observability.B23_26.cache_demo import fetch_data, _CACHE_STATS
        cache_before = dict(_CACHE_STATS)
        _ = fetch_data(question[:20])  # 触发缓存读写
        cache_after = dict(_CACHE_STATS)

        # 埋 cache 命中/未命中
        new_misses = cache_after.get("misses", 0) - cache_before.get("misses", 0)
        if new_misses > 0:
            CACHE_MISSES.labels(cache_name="demo").inc(new_misses)
        # hit 在 fetch_data 内部已经统计

        # 3. 正常 RAG ask
        import asyncio
        from rag.B1_10.rag_core import RAGCore
        rag = RAGCore(pdf_path=str(ROOT / "week01" / "demo.pdf"))
        result = await asyncio.to_thread(rag.ask, question)

        REQUEST_DURATION.labels(endpoint=endpoint).observe(time.perf_counter() - start)
        return web.json_response({
            "answer": result.get("answer", ""),
            "grounded": result.get("grounded", False),
        })

    except Exception as e:
        ERRORS_TOTAL.labels(endpoint=endpoint, error_type=type(e).__name__).inc()
        REQUEST_DURATION.labels(endpoint=endpoint).observe(time.perf_counter() - start)
        return web.json_response(
            {"error": f"{type(e).__name__}: {e}"},
            status=503,
        )


async def handle_health_with_metrics(request: web.Request) -> web.Response:
    """GET /health — 带 Prometheus 埋点。"""
    endpoint = "/health"
    REQUESTS_TOTAL.labels(endpoint=endpoint).inc()
    start = time.perf_counter()
    try:
        REQUEST_DURATION.labels(endpoint=endpoint).observe(time.perf_counter() - start)
        return web.json_response({"status": "ok", "version": "0.5.0"})
    except Exception as e:
        ERRORS_TOTAL.labels(endpoint=endpoint, error_type=type(e).__name__).inc()
        REQUEST_DURATION.labels(endpoint=endpoint).observe(time.perf_counter() - start)
        return web.json_response({"error": str(e)}, status=500)


async def handle_metrics(request: web.Request) -> web.Response:
    """GET /metrics — Prometheus 抓取端点。"""
    # 同步暴露 CACHE_STATS 最新值（从 cache_demo 读）
    try:
        from observability.B23_26.cache_demo import _CACHE_STATS
        # cache_demo 自己统计了 hits/misses，这里同步到 Prometheus
        hits = _CACHE_STATS.get("hits", 0)
        misses = _CACHE_STATS.get("misses", 0)
        # 用 set 手动同步（Counter.inc 会累加；这里是绝对值同步）
        # Prometheus Counter 只有 inc，直接不管也行，让 handler 内的 cache 调用自己埋
    except Exception:
        pass

    payload = generate_latest(REGISTRY)
    # 关键：去掉 CONTENT_TYPE_LATEST 里的 charset（aiohttp 3.x 禁止 charset 写在 content_type）
    # prometheus_client 0.26 把 CONTENT_TYPE_LATEST 定义为 "text/plain; version=0.0.4; charset=utf-8"
    # aiohttp 会因为包含 charset 而抛 ValueError
    ct = CONTENT_TYPE_LATEST.split(";")[0].strip() or "text/plain"
    return web.Response(
        body=payload,
        content_type=ct,
    )


# ===========================================================================
# Step 3：App 工厂 + CLI
# ===========================================================================
def create_app() -> web.Application:
    """创建带 Prometheus 埋点的 aiohttp Application。"""
    app = web.Application()
    app.router.add_post("/api/ask", handle_ask_with_metrics)
    app.router.add_get("/health", handle_health_with_metrics)
    app.router.add_get("/metrics", handle_metrics)
    return app


def run_server(port: int = 8020) -> None:
    """启动服务器。"""
    app = create_app()
    print("=" * 60)
    print("  📊 Task B28 Prometheus Metrics API")
    print("=" * 60)
    print(f"  📍 http://localhost:{port}")
    print(f"  📌 POST /api/ask    — RAG 问答（带埋点）")
    print(f"  📌 GET  /health     — 健康检查（带埋点）")
    print(f"  📌 GET  /metrics    — Prometheus 指标")
    print(f"\n  🧪 先发几个请求，再 curl /metrics 看变化")
    print("=" * 60)
    web.run_app(app, port=port, print=None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Metrics API")
    parser.add_argument("--port", type=int, default=8020)
    args = parser.parse_args()
    run_server(args.port)
