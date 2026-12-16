"""
rag/B1_10/rag_api.py — Task B9 FastAPI 封装 RAG 接口
==================================================
功能：
    - POST /api/ask  — 接收 question，返回 RAG 结构化回答
    - GET  /health   — 健康检查
    - GET  /docs     — FastAPI 自动生成 Swagger UI（可调试 /api/ask）

依赖（B8 已交付）：
    - rag.B1_10.rag_core.RAGCore

设计说明：
    - RAGCore 采用 **模块级单例 + 惰性初始化**：
      首次请求 /api/ask 时才加载 demo.pdf → 切分 → Chroma 入库，
      避免 uvicorn 启动时阻塞太久
    - 请求/响应用 Pydantic BaseModel，FastAPI 自动做参数校验（返回 422）
    - 不暴露底层 Chroma / PDF 细节，只输出 answer / grounded / sources

运行：uv run uvicorn rag.B1_10.rag_api:app --host 0.0.0.0 --port 8001 --reload
打开：http://localhost:8001/docs  → Swagger UI 直接调试
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field


# ===========================================================================
# Pydantic 请求/响应模型
# ===========================================================================
class AskRequest(BaseModel):
    """POST /api/ask 请求体。"""
    question: str = Field(..., min_length=1, max_length=500,
                          description="用户问题（必填，1~500 字符）")
    top_k: int = Field(default=3, ge=1, le=10,
                       description="检索返回条数（1~10，默认 3）")


class SourceItem(BaseModel):
    """单条检索到的 chunk 预览。"""
    content: str
    distance: Optional[float] = None


class AskResponse(BaseModel):
    """POST /api/ask 响应体（结构化）。"""
    answer: str = Field(..., description="LLM 生成的回答（或拒答语）")
    grounded: bool = Field(..., description="是否基于检索到的 Context（True=文档内，False=文档外）")
    sources: List[str] = Field(default_factory=list,
                               description="检索到的 chunk 内容预览（前 80 字符）")
    top_k: int = Field(..., description="本次检索的 top_k 参数")


class HealthResponse(BaseModel):
    """GET /health 响应。"""
    status: str
    rag_ready: bool


# ===========================================================================
# FastAPI 应用实例
# ===========================================================================
app = FastAPI(
    title="Agent-8W-Study Week01 — RAG API",
    description=(
        "基于 FastAPI + Chroma + RAGCore 的 RAG 演示接口。\n\n"
        "- POST /api/ask — 对内置 demo.pdf 执行完整 RAG 链路\n"
        "- GET  /health  — 健康检查\n"
        "- GET  /docs    — Swagger UI（可直接在页面里调试）"
    ),
    version="0.1.0",
)


# ===========================================================================
# RAGCore 单例（惰性初始化）
# ===========================================================================
_rag_core = None
_RAG_INIT_ERROR: Optional[str] = None


def _get_rag_core(pdf_path: str | None = None):
    """获取（或首次创建）RAGCore 单例。

    首次调用时才加载 PDF + 切分 + Chroma 入库（耗时约 1~2 秒）。
    后续所有请求复用同一个 instance。

    Args:
        pdf_path: PDF 路径；None 则用 rag/B1_10/demo.pdf

    Returns:
        RAGCore 实例；初始化失败则抛 HTTPException(503)
    """
    global _rag_core, _RAG_INIT_ERROR

    if _rag_core is not None:
        return _rag_core

    if _RAG_INIT_ERROR:
        # 之前初始化失败过，直接返回 503
        raise HTTPException(
            status_code=503,
            detail=f"RAGCore 初始化失败: {_RAG_INIT_ERROR}",
        )

    try:
        from rag.B1_10.rag_core import RAGCore

        if pdf_path is None:
            # 默认 week01/demo.pdf
            pdf_path = str(Path(__file__).resolve().parent / "demo.pdf")

        _rag_core = RAGCore(pdf_path, top_k=3)
        return _rag_core

    except Exception as e:
        _RAG_INIT_ERROR = str(e)
        raise HTTPException(
            status_code=503,
            detail=f"RAGCore 初始化失败: {e}",
        )


# ===========================================================================
# 端点
# ===========================================================================
@app.post(
    "/api/ask",
    response_model=AskResponse,
    summary="RAG 问答接口",
    description="接收自然语言问题，执行完整 RAG 链路（检索 → prompt → LLM 回答）。",
)
def ask_api(req: AskRequest) -> AskResponse:
    """POST /api/ask 主端点。

    Args:
        req: AskRequest — question（必填）+ top_k（可选，默认 3）

    Returns:
        AskResponse — answer / grounded / sources / top_k
    """
    rag = _get_rag_core()
    result = rag.ask(req.question)

    return AskResponse(
        answer=result["answer"],
        grounded=result["grounded"],
        sources=result.get("sources", []),
        top_k=req.top_k,
    )


@app.get(
    "/health",
    response_model=HealthResponse,
    summary="健康检查",
)
def health_api() -> HealthResponse:
    """GET /health — 服务存活 + RAGCore 就绪状态。"""
    rag_ready = _rag_core is not None or _RAG_INIT_ERROR is None
    return HealthResponse(status="ok", rag_ready=rag_ready)


# ===========================================================================
# uvicorn 启动入口（方便 python -m week01.rag_api 直接跑）
# ===========================================================================
if __name__ == "__main__":
    import uvicorn

    uvicorn.run("week01.rag_api:app", host="0.0.0.0", port=8001, reload=True)
