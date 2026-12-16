"""
rag/B11_16/query_transform.py — Task B11 HyDE + MultiQuery 查询改写
=================================================================
功能：
    - hyde_transform(query)         → HyDE 假设文档（str）
    - multi_query_transform(query)  → MultiQuery 多条改写（list[str]，含原始）

背景：
    HyDE（Hypothetical Document Embeddings）：让 LLM 幻想一份可能回答 query 的"假设文档"，
    用这份幻想文档做向量检索 — 比直接用短 query 检索效果更好（因为假设文档更接近真实
    文档 embedding 分布）。

    MultiQuery：让 LLM 从不同角度/不同表述生成多条改写 query，分别检索后融合去重。

设计说明：
    - 本模块用 FakeQueryLLM（无真实 API Key）预设响应；week02 后半段会接入真实 LLM
    - 两个函数都接受 query 字符串 → 返回适合后续检索的变换结果
    - multi_query_transform 返回的 list **包含原始 query**（backlog 验收项）

运行：uv run python rag/B11_16/query_transform.py --query "what is RAG"
"""

from __future__ import annotations

import argparse
import re
from typing import List


# ===========================================================================
# Step 1：FakeQueryLLM（无真实 API Key）
# ===========================================================================
class FakeQueryLLM:
    """为 HyDE + MultiQuery 预设响应的极简 Fake LLM。

    给定 query，根据关键词匹配返回预设的：
      - HyDE 假设文档（一段像文档的长文本）
      - MultiQuery 改写列表（≥ 3 条，不同角度）

    匹配不到关键词时返回 fallback 模板（包含 query 本身 + 通用改写）。
    """

    # ---------- 预设 HyDE 假设文档 ----------
    _HYDE_TEMPLATES = {
        "rag": (
            "Retrieval-Augmented Generation (RAG) is a technique that combines "
            "information retrieval with large language model text generation. "
            "When a user asks a question, the system first queries a vector database "
            "to retrieve relevant document chunks using semantic similarity search. "
            "The retrieved chunks are then passed to the LLM as context, along with "
            "the original user question. This grounded approach reduces hallucination "
            "because the model's answer is anchored in actual retrieved content rather "
            "than purely parametric memory. A typical RAG pipeline has five stages: "
            "Document Loading, Text Splitting, Embedding & Vector Store Indexing, "
            "Retrieval, and Generation."
        ),
        "pizza": (
            "Pizza is a savory dish of Italian origin consisting of a usually round, "
            "flat base of leavened wheat-based dough topped with tomatoes, cheese, "
            "and often various other ingredients. Raffaele Esposito from Naples is "
            "often credited with creating the first Margherita pizza in 1889."
        ),
    }

    # ---------- 预设 MultiQuery 改写 ----------
    _MULTI_TEMPLATES = {
        "rag": [
            "what is retrieval augmented generation RAG",
            "explain retrieval augmented generation in simple terms",
            "how does RAG work step by step",
            "RAG retrieval augmented generation benefits advantages",
            "difference between RAG and pure LLM generation",
        ],
        "pizza": [
            "who invented pizza",
            "history of pizza origin country",
            "first pizza creator",
            "where was pizza originally from",
        ],
    }

    def hyde(self, query: str) -> str:
        """给定 query，返回 HyDE 假设文档。"""
        q = query.lower()
        # 尝试匹配预设模板（关键词 in key）
        for key, text in self._HYDE_TEMPLATES.items():
            if key in q:
                return text

        # fallback：通用假设文档模板（包含 query）
        return (
            f"Hypothetical document answering: {query}. "
            f"This document provides a comprehensive overview of the topic, "
            f"covering key definitions, mechanisms, and practical applications. "
            f"Retrieved from a knowledge base using semantic similarity search."
        )

    def multi_query(self, query: str) -> List[str]:
        """给定 query，返回 MultiQuery 改写列表（包含原始 query）。"""
        q = query.lower()
        # 尝试匹配预设模板
        for key, rewrites in self._MULTI_TEMPLATES.items():
            if key in q:
                # 把原始 query 放在第一条，后面接改写
                return [query] + rewrites

        # fallback：通用改写策略（3 条角度 + 原始）
        question_variants = [
            query,
            f"explain {query}",
            f"what is the meaning of {query}",
            f"how does {query} work",
        ]
        return question_variants


# 模块级单例
_fake_llm = FakeQueryLLM()


# ===========================================================================
# Step 2：HyDE 变换
# ===========================================================================
def hyde_transform(query: str) -> str:
    """HyDE（Hypothetical Document Embeddings）查询改写。

    让 LLM "幻想" 一份可能回答 query 的假设文档，
    用这份假设文档的 embedding 做向量检索。

    Args:
        query: 用户原始自然语言问题

    Returns:
        str — 幻想文档文本（长度 ≥ 50 字符，像真实文档）
    """
    return _fake_llm.hyde(query)


# ===========================================================================
# Step 3：MultiQuery 变换
# ===========================================================================
def multi_query_transform(query: str) -> List[str]:
    """MultiQuery 查询改写。

    从不同角度/不同表述生成多条改写 query，
    **返回列表包含原始 query 作为第一条**。

    Args:
        query: 用户原始自然语言问题

    Returns:
        list[str] — 原始 query + 改写 query（≥ 3 条）
    """
    return _fake_llm.multi_query(query)


# 别名：与 verify 脚本兼容
multi_query = multi_query_transform


# ===========================================================================
# Step 4：CLI 入口
# ===========================================================================
def run_demo(query: str) -> None:
    """完整演示：HyDE + MultiQuery 输出。"""
    print("=" * 60)
    print("  Task B11 Query Transform Demo (HyDE + MultiQuery)")
    print("=" * 60)

    print(f"\n  🧑 原始 query: {query}")

    # HyDE
    print(f"\n  📐 HyDE 假设文档:")
    hyde_doc = hyde_transform(query)
    for line in hyde_doc.split(". "):
        if line.strip():
            print(f"    {line.strip()[:120]}.")

    # MultiQuery
    print(f"\n  🔢 MultiQuery 改写列表:")
    rewrites = multi_query_transform(query)
    for i, r in enumerate(rewrites):
        tag = "原始" if i == 0 else "改写"
        print(f"    [{i}] ({tag}) {r}")

    print("\n" + "=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Query Transform Demo (HyDE + MultiQuery)")
    parser.add_argument("--query", default="what is retrieval augmented generation",
                        help="用户原始 query（默认 'what is retrieval augmented generation'）")
    args = parser.parse_args()

    run_demo(args.query)
