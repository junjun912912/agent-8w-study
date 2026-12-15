"""
agent/B37/tools/__init__.py — 工具注册表（七字段 schema）
=======================================================
简历锚点 v2："dispatch 表按意图注册 4 个工具...新增工具只加注册项、不改主循环"
02_spec.md §10：每个工具注册必须声明七字段

注册入口：register_all_tools() — Agent Loop 初始化时调用
handler：复用 B34 KnowledgeDB + RAGFallback（存量保留，不改 B34）
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.dispatch import dispatch  # noqa: E402
from core.permission import PermissionTier  # noqa: E402


# ===========================================================================
# 共享 handler 实现（从 B36 _ToolHandlers 抽过来，底层复用 B34）
# ===========================================================================
_DB = None
_RAG = None


def _get_db():
    global _DB
    if _DB is None:
        from business.customer_service.B34.app.database import KnowledgeDB
        _DB = KnowledgeDB()
    return _DB


def _get_rag():
    global _RAG
    if _RAG is None:
        from business.customer_service.B34.app.rag_fallback import RAGFallback
        _RAG = RAGFallback()
    return _RAG


def _strip_none(val: Dict[str, Any]) -> Dict[str, Any]:
    """把 handler 返回里的 None source 统一成 empty。"""
    return val


# ===========================================================================
# 4 个工具 handler（产品信息 / FAQ 精确 / FAQ 关键词 / RAG 检索）
# ===========================================================================
def product_info(query: str = "") -> Dict[str, Any]:
    """查产品规格/价格（读类工具，permission=AUTO_READ）。"""
    db = _get_db()
    for hint in ["Pro", "Lite", "扫地机器人", "机器人"]:
        infos = db.lookup_product(hint)
        if infos:
            parts = [f"【{p['product']}】{p['attribute']}：{p['value']}"
                     for p in infos[:5]]
            return {"answer": "；".join(parts), "source": "product",
                    "grounded": True, "raw": infos}
    return {"answer": None, "source": "empty", "grounded": False}


def exact_faq(query: str = "") -> Dict[str, Any]:
    """FAQ 精确匹配（读类工具，permission=AUTO_READ）。"""
    db = _get_db()
    exact = db.lookup_exact(query)
    if exact:
        return {"answer": exact["answer"], "source": "exact",
                "grounded": True, "raw": exact}
    return {"answer": None, "source": "empty", "grounded": False}


def keyword_faq(query: str = "") -> Dict[str, Any]:
    """FAQ 关键词模糊匹配（读类工具，置信度 ≥4 才接受）。"""
    db = _get_db()
    fuzzy = db.lookup_by_keywords(query, top_k=1)
    if fuzzy and fuzzy[0].get("match_score", 0) >= 4.0:
        return {"answer": fuzzy[0]["answer"], "source": "keyword",
                "grounded": True, "raw": fuzzy[0]}
    return {"answer": None, "source": "empty", "grounded": False}


def rag_retrieve(query: str = "") -> Dict[str, Any]:
    """RAG 兜底（读类工具，permission=AUTO_READ）。"""
    rag = _get_rag()
    r = rag.answer(query)
    if r.get("grounded") and r.get("answer"):
        return {"answer": r["answer"], "source": "rag",
                "grounded": True, "contexts": r.get("contexts", [])}
    return {"answer": None, "source": "empty", "grounded": False}


# ===========================================================================
# 注册入口（七字段 schema — 02_spec.md §10 强制）
# ===========================================================================
def register_all_tools() -> None:
    """注册 4 个工具 + 七字段 schema。只调一次（Agent Loop 初始化时）。"""

    # 1. product_info — 产品规格查询
    dispatch.register(
        name="product_info",
        handler=product_info,
        intent_match=lambda q: any(t in q.lower()
                                   for t in ["pro", "lite", "价格", "多少钱",
                                             "规格", "参数", "机器人"]),
        permission_tier=PermissionTier.AUTO_READ,
        timeout_sec=15,           # 工具自声明（verify 断言 ≤ .env）
        idempotency_key=None,     # 读类不需要
        circuit_breaker={"fail_threshold": 3, "open_sec": 60},
        retry_policy={"max_retries": 2, "backoff": 0.5},
        cost_guard={"token_budget_per_trajectory": 20000},
        trace_fields=["tool_name", "args", "result", "latency_ms",
                      "token_in", "token_out"],
    )

    # 2. exact_faq — FAQ 精确匹配
    dispatch.register(
        name="exact_faq",
        handler=exact_faq,
        intent_match=lambda q: any(t in q.lower()
                                   for t in ["保修", "退换", "售后",
                                             "客服电话", "退货", "退款"]),
        permission_tier=PermissionTier.AUTO_READ,
        timeout_sec=10,
        idempotency_key=None,
        circuit_breaker=None,
        retry_policy={"max_retries": 1, "backoff": 0.3},
        cost_guard={"token_budget_per_trajectory": 20000},
    )

    # 3. keyword_faq — FAQ 关键词模糊匹配
    dispatch.register(
        name="keyword_faq",
        handler=keyword_faq,
        intent_match=lambda q: any(t in q.lower()
                                   for t in ["怎么用", "如何", "使用", "操作"]),
        permission_tier=PermissionTier.AUTO_READ,
        timeout_sec=12,
        idempotency_key=None,
        circuit_breaker=None,
        retry_policy={"max_retries": 1, "backoff": 0.3},
        cost_guard={"token_budget_per_trajectory": 20000},
    )

    # 4. rag_retrieve — RAG 兜底
    dispatch.register(
        name="rag_retrieve",
        handler=rag_retrieve,
        intent_match=lambda q: True,  # 兜底：任何 query 都能匹配
        permission_tier=PermissionTier.AUTO_READ,
        timeout_sec=30,
        idempotency_key=None,
        circuit_breaker={"fail_threshold": 3, "open_sec": 60},
        retry_policy={"max_retries": 2, "backoff": 1.0},
        cost_guard={"token_budget_per_trajectory": 20000},
    )

    # 验证注册结果
    from loguru import logger
    tools = dispatch.list_tools()
    logger.info(f"🔧 B37 tools 注册完成：{len(tools)} 个工具 → "
                f"{[t['name'] for t in tools]}")
