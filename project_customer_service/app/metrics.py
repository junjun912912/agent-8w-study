"""
metrics.py — B34 Prometheus 埋点
==================================
复用 Week05 的 5 指标，但适配客服语义：
    cs_requests_total    Counter   (question_type: exact|keyword|rag|reject)
    cs_request_duration  Histogram (桶 0.01→10s)
    cs_db_hits           Counter
    cs_rag_hits          Counter
    cs_rejects           Counter
    cs_cache_hits        Counter
"""

from __future__ import annotations

import time
from prometheus_client import Counter, Histogram, REGISTRY


# ===========================================================================
# 指标定义
# ===========================================================================
CS_REQUESTS = Counter(
    "cs_requests_total",
    "Customer Service total requests",
    labelnames=["source"],  # exact | keyword | rag | reject
)

CS_DURATION = Histogram(
    "cs_request_duration_seconds",
    "Customer Service request latency",
    labelnames=["source"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

CS_DB_HITS = Counter(
    "cs_db_hits_total",
    "FAQ database hits",
)

CS_RAG_HITS = Counter(
    "cs_rag_hits_total",
    "RAG fallback hits",
)

CS_REJECTS = Counter(
    "cs_rejects_total",
    "Rejected (no answer)",
)

CS_CACHE_HITS = Counter(
    "cs_cache_hits_total",
    "In-memory cache hits",
)

CS_APP_INFO = Counter(
    "cs_app_info",
    "App info label",
    labelnames=["version"],
)


# ===========================================================================
# 便捷 decorator（可选）
# ===========================================================================
def observe(source: str):
    """给函数加 duration + counter 的 decorator。"""
    def wrapper(func):
        def inner(*args, **kwargs):
            start = time.perf_counter()
            try:
                result = func(*args, **kwargs)
                return result
            finally:
                dur = time.perf_counter() - start
                CS_REQUESTS.labels(source=source).inc()
                CS_DURATION.labels(source=source).observe(dur)
        return inner
    return wrapper


CS_APP_INFO.labels(version="0.1.0").inc()
