"""
core/context_builder.py — 上下文四段组装 + Token 裁剪
=====================================================
简历锚点 v2："上下文组装：system 约束 + 会话记忆 + 检索片段 + 工具结果，四段固定顺序；
             工具结果按 token 上限截断后回灌"
02_spec.md §12.1：四段顺序强制；调整顺序必须重跑 context_pollution eval
02_spec.md §3：TOOL_RESULT_MAX_TOKENS 从 .env 读取

实现要点：
  - Token 估算：中文 1.5 char/token，英文 4 char/token
  - 每段独立 budget，超预算从尾部裁剪（简历锚点："尾部裁剪而非截断"）
  - 返回结构化 dict（含每段 token 统计，供 trace / cost_guard 使用）
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List, Optional


# ===========================================================================
# Token 估算器（B36 / B43 CostGuard 同源实现，共享逻辑）
# ===========================================================================
class TokenEstimator:
    """粗略 token 估算（与 core/cost_guard._estimate_tokens 算法一致）。"""

    @staticmethod
    def estimate(text: str) -> int:
        if not text:
            return 0
        cjk = sum(1 for c in text if '\u4e00' <= c <= '\u9fff')
        other = len(text) - cjk
        return int(cjk / 1.5 + other / 4 + 0.99)


# ===========================================================================
# Segment 数据类
# ===========================================================================
@dataclass
class ContextSegment:
    source: str        # system / memory / rag_context / tool_result / current_turn
    text: str
    tokens: int
    budget: int
    truncated: bool = False

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "text": self.text,
            "tokens": self.tokens,
            "budget": self.budget,
            "truncated": self.truncated,
        }


# ===========================================================================
# ContextBuilder
# ===========================================================================
class ContextBuilder:
    """上下文组装器（四段固定顺序 + 每段独立 token budget + 尾部裁剪）。

    默认 budget 从 .env 读取，也可构造时覆盖。
    """

    # .env 配置键
    ENV_KEYS = {
        "system": "SYSTEM_BUDGET_TOKENS",
        "memory": "MEMORY_BUDGET_TOKENS",
        "rag_context": "RAG_CONTEXT_BUDGET_TOKENS",
        "tool_result": "TOOL_RESULT_MAX_TOKENS",  # 简历锚点名
        "current_turn": "CURRENT_TURN_BUDGET_TOKENS",
    }
    DEFAULT_BUDGETS = {
        "system": 1000,
        "memory": 2000,
        "rag_context": 3000,
        "tool_result": 2000,
        "current_turn": 500,
    }

    def __init__(self, **budget_overrides: int) -> None:
        self.budgets: dict[str, int] = {}
        for key in ("system", "memory", "rag_context", "tool_result", "current_turn"):
            # 同时接受 "rag_context" 和 "rag_context_budget" 两种传参
            val = budget_overrides.get(key) or budget_overrides.get(f"{key}_budget")
            if val is not None:
                self.budgets[key] = val
            else:
                env_val = os.environ.get(self.ENV_KEYS.get(key, ""))
                self.budgets[key] = int(env_val) if env_val else self.DEFAULT_BUDGETS[key]
        self._te = TokenEstimator()

    # ---- 核心方法 ----
    def build(self, *,
              system: str = "",
              memory: Optional[List[str]] = None,
              rag_contexts: Optional[List[str]] = None,
              tool_results: Optional[List[str]] = None,
              current_turn: str = "") -> dict:
        """组装五段上下文（02_spec.md §12.1 强制顺序）。

        Returns:
            dict: {prompt: str, segments: list[dict], total_tokens: int}
        """
        memory = memory or []
        rag_contexts = rag_contexts or []
        tool_results = tool_results or []

        # 按固定顺序构建每段
        segments: List[ContextSegment] = []

        # 1. system
        segments.append(self._make_segment("system", system))

        # 2. memory（会话历史：每条独立裁剪）
        memory_text = self._join_and_trim(memory, self.budgets["memory"])
        segments.append(ContextSegment(
            source="memory", text=memory_text,
            tokens=self._te.estimate(memory_text),
            budget=self.budgets["memory"],
            truncated=self._was_truncated(memory, self.budgets["memory"]),
        ))

        # 3. rag_contexts（拼接后统一裁剪，因为 rag 片段是一串独立条目）
        rag_text = self._join_and_trim(rag_contexts, self.budgets["rag_context"])
        segments.append(ContextSegment(
            source="rag_context", text=rag_text,
            tokens=self._te.estimate(rag_text),
            budget=self.budgets["rag_context"],
            truncated=self._was_truncated(rag_contexts, self.budgets["rag_context"]),
        ))

        # 4. tool_results（简历锚点：尾部裁剪而非截断）
        tool_text = self._join_and_trim(tool_results, self.budgets["tool_result"])
        segments.append(ContextSegment(
            source="tool_result", text=tool_text,
            tokens=self._te.estimate(tool_text),
            budget=self.budgets["tool_result"],
            truncated=self._was_truncated(tool_results, self.budgets["tool_result"]),
        ))

        # 5. current_turn（当前用户 query，不裁剪或最小裁剪）
        segments.append(self._make_segment("current_turn", current_turn))

        # 拼接完整 prompt（每段之间用换行分隔）
        prompt_parts = [s.text for s in segments if s.text]
        prompt = "\n\n".join(prompt_parts)

        total_tokens = sum(s.tokens for s in segments)

        return {
            "prompt": prompt,
            "segments": [s.to_dict() for s in segments],
            "total_tokens": total_tokens,
        }

    # ---- 内部工具 ----
    def _make_segment(self, source: str, text: str) -> ContextSegment:
        """单个文本段 + 自动裁剪。"""
        budget = self.budgets[source]
        original_tokens = self._te.estimate(text)
        truncated_text = self._tail_trim(text, budget) if original_tokens > budget else text
        return ContextSegment(
            source=source, text=truncated_text,
            tokens=self._te.estimate(truncated_text),
            budget=budget,
            truncated=original_tokens > budget,
        )

    def _join_and_trim(self, items: List[str], budget: int) -> str:
        """拼接多个条目 → 尾部裁剪（简历锚点要求的"尾部裁剪"）。"""
        if not items:
            return ""
        combined = "\n".join(items)
        return self._tail_trim(combined, budget)

    def _tail_trim(self, text: str, budget: int) -> str:
        """从尾部裁剪到 budget 以内（逐字符二分，保证 token 不超）。"""
        if self._te.estimate(text) <= budget:
            return text
        lo, hi = 0, len(text)
        best = ""
        while lo <= hi:
            mid = (lo + hi) // 2
            substr = text[:mid]
            if self._te.estimate(substr) <= budget:
                best = substr
                lo = mid + 1
            else:
                hi = mid - 1
        # 尝试加 "..." 但不能让 token 超
        suffix = "..."
        if best and self._te.estimate(best + suffix) <= budget:
            return best + suffix
        return best

    def _was_truncated(self, items: List[str], budget: int) -> bool:
        """判断原 items 是否需要裁剪（供 truncated 标记用）。"""
        combined = "\n".join(items) if items else ""
        return self._te.estimate(combined) > budget


# ===========================================================================
# 便捷函数（一行调用，默认配置）
# ===========================================================================
def build_context(*, system: str = "",
                  memory: Optional[List[str]] = None,
                  rag_contexts: Optional[List[str]] = None,
                  tool_results: Optional[List[str]] = None,
                  current_turn: str = "") -> dict:
    """一行调用 ContextBuilder 默认配置。"""
    return ContextBuilder().build(
        system=system, memory=memory,
        rag_contexts=rag_contexts, tool_results=tool_results,
        current_turn=current_turn,
    )
