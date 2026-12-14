"""
core/failure_types.py — 统一 FailureType + SafeReturn
=====================================================
对应简历锚点 v2："逐条记 failure_type（工具选错 / 上下文污染 / 检索为空 / 规则冲突）"
02_spec.md §11.2 强制四类枚举（不允许自由文本）

FailureType 四类枚举（可机器分类 + 可 diff 对比）
SafeReturn 统一返回格式（所有工具、dispatch 调用必须返回此类型）
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class FailureType(str, Enum):
    """简历锚点：failure_type 四类归因，不允许自由文本。"""
    TOOL_MISSELECT = "tool_misselect"       # 工具选错：intent 匹配失败、dispatch 路由到错工具
    CONTEXT_POLLUTION = "context_pollution" # 上下文污染：长文档撑爆窗口、历史 turn 脏数据
    RETRIEVAL_EMPTY = "retrieval_empty"     # 检索为空：向量库无命中、SQL 空结果
    RULE_CONFLICT = "rule_conflict"         # 规则冲突：业务规则不满足、权限被拒


@dataclass
class SafeReturn:
    """所有工具调用的统一返回格式（02_spec.md §10 强制）。

    失败必须返回结构化错误，禁止裸抛异常。
    """
    ok: bool
    result: Any = None
    error: Optional[str] = None
    error_type: Optional[str] = None       # "tool" / "permission" / "retryable" / "fatal"
    retryable: bool = False
    user_message: Optional[str] = None     # 友好展示给用户的消息
    retries: int = 0
    failure_type: Optional[FailureType] = None
    trace_extras: dict = field(default_factory=dict)  # trace 附带字段（latency_ms / tokens 等）

    @classmethod
    def success(cls, result: Any, **extras) -> "SafeReturn":
        return cls(ok=True, result=result, trace_extras=extras)

    @classmethod
    def fail(cls, error: str, *,
             error_type: str = "tool",
             retryable: bool = False,
             failure_type: Optional[FailureType] = None,
             user_message: Optional[str] = None,
             **extras) -> "SafeReturn":
        return cls(
            ok=False, error=error, error_type=error_type,
            retryable=retryable, failure_type=failure_type,
            user_message=user_message or error, trace_extras=extras,
        )

    def to_dict(self) -> dict:
        """序列化为 JSONL 可写入的 dict（trace logger 用）。"""
        return {
            "ok": self.ok,
            "error": self.error,
            "error_type": self.error_type,
            "retryable": self.retryable,
            "failure_type": self.failure_type.value if self.failure_type else None,
            "user_message": self.user_message,
            "retries": self.retries,
            **self.trace_extras,
        }
