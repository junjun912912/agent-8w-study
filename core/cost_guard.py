"""
core/cost_guard.py — Token 预算守卫
===================================
对应简历锚点 v2："Cost Guard：会话级 token 预算"
02_spec.md §10 cost_guard schema：单次 trajectory 上限（默认 20k）
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Optional


def _estimate_tokens(text: str) -> int:
    """粗略 token 估算（中文 1.5 char/token，英文 4 char/token）。"""
    if not text:
        return 0
    cjk_count = sum(1 for c in text if '\u4e00' <= c <= '\u9fff')
    other_count = len(text) - cjk_count
    return int(cjk_count / 1.5 + other_count / 4 + 0.99)


@dataclass
class CostGuard:
    """会话级 token 预算守卫（thread_id 隔离，checkpointer 同维度）。"""
    thread_id: str
    budget: int = 20000  # 默认 20k，对应简历锚点
    used_input: int = 0
    used_output: int = 0
    blocked: bool = False
    blocked_reason: Optional[str] = None

    @classmethod
    def for_thread(cls, thread_id: str) -> "CostGuard":
        """从 .env 读取预算上限创建实例。"""
        budget = int(os.environ.get("TRAJECTORY_TOKEN_BUDGET", "20000"))
        return cls(thread_id=thread_id, budget=budget)

    @property
    def used(self) -> int:
        return self.used_input + self.used_output

    @property
    def remaining(self) -> int:
        return max(self.budget - self.used, 0)

    def consume(self, text: str, direction: str = "input") -> int:
        """消费 token。direction: input | output。返回消费数量。"""
        n = _estimate_tokens(text)
        if direction == "input":
            self.used_input += n
        else:
            self.used_output += n
        return n

    def check_call(self, estimated_input: int, estimated_output: int = 0) -> tuple[bool, Optional[str]]:
        """调用前检查是否还够预算。

        Returns:
            (can_proceed: bool, reason: str | None)
        """
        total = self.used + estimated_input + estimated_output
        if total > self.budget:
            self.blocked = True
            self.blocked_reason = (
                f"token 预算耗尽：已用 {self.used}/{self.budget}，"
                f"本次预估 {estimated_input + estimated_output}，超支 {total - self.budget}"
            )
            return False, self.blocked_reason
        return True, None

    def to_dict(self) -> dict:
        return {
            "thread_id": self.thread_id,
            "budget": self.budget,
            "used": self.used,
            "remaining": self.remaining,
            "used_input": self.used_input,
            "used_output": self.used_output,
            "blocked": self.blocked,
            "blocked_reason": self.blocked_reason,
        }
