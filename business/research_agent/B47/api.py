"""
business/research_agent/B47/api.py — 投研系统 FastAPI 入口
========================================================
简历锚点 v2："FastAPI + LangSmith + Docker"
02_spec.md §8.3：双模降级（有真实 CrewAI → 执行；无 → dry-run mock）
02_spec.md §6：端口不写死，走 env 变量

端点：
  GET  /health              → {status: "ok"}
  POST /api/research        → {run_id, query, status}（异步 kickoff）
  GET  /api/report/{run_id} → 查询某次 run 的报告
"""

from __future__ import annotations

import os
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from fastapi import FastAPI
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from business.research_agent.B35.research_crew import run_research  # noqa: E402
from loguru import logger  # noqa: E402


# ===========================================================================
# FastAPI 实例
# ===========================================================================
app = FastAPI(title="投研多 Agent 报告系统", version="1.0.0")

# 内存 run 缓存（B47 最小化：不引入 DB，run_id → report dict）
_run_cache: Dict[str, Dict[str, Any]] = {}


# ===========================================================================
# Pydantic 模型
# ===========================================================================
class ResearchRequest(BaseModel):
    query: str
    dry_run: bool = True  # 默认 dry-run（无 LLM 也能跑）


# ===========================================================================
# 内部 handler（verify 直接调用，不启动服务器）
# ===========================================================================
def _handle_health() -> Dict[str, Any]:
    """GET /health — 健康检查。"""
    return {
        "status": "ok",
        "service": "research_agent",
        "ts": datetime.now().isoformat(),
    }


def _handle_research(query: str, *, dry_run: bool = True) -> Dict[str, Any]:
    """POST /api/research — 投研报告启动（B35 run_research 封装）。"""
    run_id = f"run_{uuid.uuid4().hex[:12]}"
    start = time.perf_counter()

    try:
        # 调 B35 run_research（存量保留原则：不改 B35 函数签名）
        result = run_research(query=query, dry_run=dry_run)
        latency_ms = round((time.perf_counter() - start) * 1000, 2)

        _run_cache[run_id] = {
            "run_id": run_id,
            "query": query,
            "status": "completed",
            "result": result,
            "dry_run": dry_run,
            "latency_ms": latency_ms,
            "created_at": datetime.now().isoformat(),
        }

        logger.info(f"✅ research done run_id={run_id} latency={latency_ms}ms")
        return {
            "run_id": run_id,
            "query": query,
            "status": "completed",
            "latency_ms": latency_ms,
            "dry_run": dry_run,
        }
    except Exception as e:
        logger.error(f"❌ research failed: {e}")
        _run_cache[run_id] = {
            "run_id": run_id, "query": query,
            "status": "failed", "error": str(e),
            "created_at": datetime.now().isoformat(),
        }
        return {
            "run_id": run_id, "query": query,
            "status": "failed", "error": str(e),
        }


def _handle_report(run_id: str) -> Dict[str, Any]:
    """GET /api/report/{run_id} — 查报告结果。"""
    cached = _run_cache.get(run_id)
    if cached is None:
        return {"run_id": run_id, "status": "not_found"}
    # 返回时不要把完整 result 塞回去（可能很大），只返回摘要
    result = cached.get("result", {})
    return {
        "run_id": run_id,
        "status": cached["status"],
        "query": cached.get("query"),
        "summary": str(result)[:500] if result else "",
        "created_at": cached.get("created_at"),
        "latency_ms": cached.get("latency_ms"),
    }


# ===========================================================================
# FastAPI 路由
# ===========================================================================
@app.get("/health")
async def health():
    return _handle_health()


@app.post("/api/research")
async def research(req: ResearchRequest):
    return _handle_research(req.query, dry_run=req.dry_run)


@app.get("/api/report/{run_id}")
async def report(run_id: str):
    return _handle_report(run_id)


# ===========================================================================
# 直接启动入口（uv run python -m business.research_agent.B47.api）
# ===========================================================================
if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("RESEARCH_PORT", "8001"))
    uvicorn.run(app, host="0.0.0.0", port=port)
