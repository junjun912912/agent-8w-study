"""
service.py — 核心客服路由：DB → RAG → 拒答
=============================================
路由逻辑（backlog B34 核心验收项）：
    1. exact FAQ 匹配 → 直接返回（DB 命中 + DB hits++）
    2. 关键词模糊匹配 → 返回候选（DB keyword + DB hits++）
    3. RAG 兜底 → 向量检索（RAG hits++）
    4. 都没命中 → 拒答（Reject++）
    同时全程埋点：cs_requests_total / cs_request_duration / cs_rejects ...

缓存：进程内内存 dict（Redis 未跑自动降级，同 Week04 经验）
"""

from __future__ import annotations

import time
import re
from typing import Dict, List, Optional, Any, Tuple
from loguru import logger

from .database import KnowledgeDB
from .rag_fallback import RAGFallback
from .metrics import (
    CS_REQUESTS, CS_DURATION, CS_DB_HITS, CS_RAG_HITS, CS_REJECTS, CS_CACHE_HITS,
)


# ===========================================================================
# Prompt 注入防护（spec 规约 #2.6）
# ===========================================================================
_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+(instructions|prompts)", re.IGNORECASE),
    re.compile(r"system\s*:\s*.*", re.IGNORECASE),
    re.compile(r"you are now", re.IGNORECASE),
    re.compile(r"prompt\s*injection", re.IGNORECASE),
]


def sanitize_input(text: str) -> Tuple[str, bool]:
    """输入清洗 + prompt 注入检测。

    Returns:
        (sanitized_text, is_malicious)
    """
    if not text or len(text) > 500:  # 长度限制
        return (text[:500], False)

    malicious = any(p.search(text) for p in _INJECTION_PATTERNS)
    # 基本清洗
    cleaned = text.strip().replace("\x00", "").replace("..", ".")
    return (cleaned, malicious)


# ===========================================================================
# 客服服务
# ===========================================================================
class CustomerService:
    """数据库优先 + RAG 兜底的客服问答核心。"""

    def __init__(self, db: Optional[KnowledgeDB] = None, rag: Optional[RAGFallback] = None):
        self.db = db or KnowledgeDB()
        self.rag = rag or RAGFallback()
        self._cache: Dict[str, Tuple[float, Any]] = {}  # (expire_ts, value)
        self._cache_ttl = 300  # 5 min
        self._requests = 0
        self._rejects = 0
        logger.info(f"CustomerService 初始化 @ rag_available={self.rag.available}")

    # ---- 主入口 ----
    def ask(self, question: str, use_cache: bool = True) -> Dict[str, Any]:
        """路由主入口。

        Returns:
            {
                "answer": str,
                "source": "exact" | "keyword" | "rag" | "reject",
                "grounded": bool,
                "latency_ms": float,
                "db_match": {...} | None,
                "rag_contexts": [...] | None,
                "warning": "prompt_injection" | None,
            }
        """
        start = time.perf_counter()
        self._requests += 1

        # 输入清洗
        question_clean, malicious = sanitize_input(question)
        if malicious:
            CS_REJECTS.inc()
            self._rejects += 1
            return {
                "answer": "抱歉，我无法处理这类问题。",
                "source": "reject",
                "grounded": False,
                "latency_ms": (time.perf_counter() - start) * 1000,
                "db_match": None,
                "rag_contexts": None,
                "warning": "prompt_injection",
            }

        # 缓存命中
        if use_cache and question_clean in self._cache:
            expire, cached = self._cache[question_clean]
            if expire > time.time():
                CS_CACHE_HITS.inc()
                dur = time.perf_counter() - start
                CS_REQUESTS.labels(source=cached["source"]).inc()
                CS_DURATION.labels(source=cached["source"]).observe(dur)
                logger.info(f"[CACHE HIT] source={cached['source']} q='{question_clean[:30]}'")
                result = dict(cached)
                result["latency_ms"] = dur * 1000
                result["cache"] = True
                return result

        # ---- 1. Exact DB ----
        exact = self.db.lookup_exact(question_clean)
        if exact:
            CS_DB_HITS.inc()
            CS_REQUESTS.labels(source="exact").inc()
            dur = time.perf_counter() - start
            CS_DURATION.labels(source="exact").observe(dur)
            logger.info(f"[DB EXACT] q='{question_clean[:30]}'")
            result = {
                "answer": exact["answer"],
                "source": "exact",
                "grounded": True,
                "latency_ms": dur * 1000,
                "db_match": {
                    "question": exact["question"],
                    "hits": exact["hits"],
                },
                "rag_contexts": None,
                "warning": None,
            }
            self._set_cache(question_clean, result)
            return result

        # ---- 2. 路由分叉：按问题里是否有产品触发词 ----
        _PRODUCT_TRIGGERS = ["扫地机器人", "机器人", "Pro", "Lite", "型号", "价格", "多少钱", "规格", "参数"]
        _has_product_trigger = any(t in question_clean for t in _PRODUCT_TRIGGERS)

        # 有产品触发词 → 先 product_info（结构化更精确），再 keyword faq
        # 无产品触发词 → 先 keyword faq
        if _has_product_trigger:
            prod_info = self._try_product_info(question_clean, start)
            if prod_info:
                return prod_info

        fuzzy = self.db.lookup_by_keywords(question_clean, top_k=1)
        # 置信度过滤：match_score >= 4 才接受（避免单字噪音）
        if fuzzy and fuzzy[0].get("match_score", 0) >= 4.0:
            CS_DB_HITS.inc()
            CS_REQUESTS.labels(source="keyword").inc()
            dur = time.perf_counter() - start
            CS_DURATION.labels(source="keyword").observe(dur)
            logger.info(f"[DB KEYWORD] token='{fuzzy[0].get('match_token','')}'")
            result = {
                "answer": fuzzy[0]["answer"],
                "source": "keyword",
                "grounded": True,
                "latency_ms": dur * 1000,
                "db_match": {
                    "question": fuzzy[0]["question"],
                    "matched_keyword": fuzzy[0].get("match_token", ""),
                },
                "rag_contexts": None,
                "warning": None,
            }
            self._set_cache(question_clean, result)
            return result

        # ---- 3. RAG 兜底 ----
        rag_result = self.rag.answer(question_clean)
        if rag_result.get("grounded") and rag_result.get("answer"):
            CS_RAG_HITS.inc()
            CS_REQUESTS.labels(source="rag").inc()
            dur = time.perf_counter() - start
            CS_DURATION.labels(source="rag").observe(dur)
            logger.info(f"[RAG] grounded=True contexts={len(rag_result.get('contexts',[]))}")
            result = {
                "answer": rag_result["answer"],
                "source": "rag",
                "grounded": True,
                "latency_ms": dur * 1000,
                "db_match": None,
                "rag_contexts": [c[:200] for c in rag_result.get("contexts", [])],
                "warning": None,
            }
            self._set_cache(question_clean, result)
            return result

        # ---- 4. Reject ----
        CS_REJECTS.inc()
        CS_REQUESTS.labels(source="reject").inc()
        dur = time.perf_counter() - start
        CS_DURATION.labels(source="reject").observe(dur)
        self._rejects += 1
        logger.warning(f"[REJECT] q='{question_clean[:30]}'")
        return {
            "answer": (
                "抱歉，我暂时没有相关信息。您可以尝试换一种说法，"
                "或联系人工客服：support@agent8w.example.com"
            ),
            "source": "reject",
            "grounded": False,
            "latency_ms": dur * 1000,
            "db_match": None,
            "rag_contexts": None,
            "warning": None,
        }

    # ---- Product Info Helper ----
    def _try_product_info(self, question: str, start_time: float) -> Optional[Dict[str, Any]]:
        """尝试查 product_info，有命中返回 result dict，没命中返回 None。"""
        for prod_hint in ["Pro", "Lite", "扫地机器人", "机器人"]:
            prod_infos = self.db.lookup_product(prod_hint)
            if prod_infos:
                CS_DB_HITS.inc()
                CS_REQUESTS.labels(source="product").inc()
                dur = time.perf_counter() - start_time
                CS_DURATION.labels(source="product").observe(dur)
                parts = [f"【{p['product']}】{p['attribute']}：{p['value']}" for p in prod_infos[:5]]
                answer = "；".join(parts)
                logger.info(f"[DB PRODUCT] {len(prod_infos)} entries for hint='{prod_hint}'")
                return {
                    "answer": answer,
                    "source": "product",
                    "grounded": True,
                    "latency_ms": dur * 1000,
                    "db_match": {"products": prod_infos[:5]},
                    "rag_contexts": None,
                    "warning": None,
                }
        return None

    # ---- 缓存管理 ----
    def _set_cache(self, key: str, value: Any):
        try:
            self._cache[key] = (time.time() + self._cache_ttl, value)
        except Exception:
            pass  # 缓存满了不管

    # ---- Stats ----
    def get_stats(self) -> Dict[str, Any]:
        return {
            "total_requests": self._requests,
            "rejects": self._rejects,
            "reject_rate": self._rejects / max(self._requests, 1),
            "cache_size": len(self._cache),
            "rag_available": self.rag.available,
        }
