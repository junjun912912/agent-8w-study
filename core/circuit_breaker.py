"""
core/circuit_breaker.py — Circuit Breaker 熔断状态机
====================================================
简历锚点 v2："Timeout+CB：工具级超时 + 连续失败熔断"
02_spec.md §10 circuit_breaker schema：{fail_threshold, open_sec}

三态状态机：
  CLOSED → (连续 fail_threshold 次失败) → OPEN
  OPEN → (冷却 open_sec 秒) → HALF_OPEN
  HALF_OPEN → (成功) → CLOSED
  HALF_OPEN → (失败) → OPEN
"""

from __future__ import annotations

import time
from enum import Enum
from typing import Any, Callable, Optional


class CBState(str, Enum):
    """熔断三态（禁止自由扩展）。"""
    CLOSED = "closed"        # 正常：放行 + 累计失败
    OPEN = "open"            # 熔断：快速失败，等冷却
    HALF_OPEN = "half_open"  # 半放：冷却后允许 1 次试探


class CircuitBreaker:
    """工具级熔断保护。

    独立实例按工具名隔离；dispatch 按 name 为每个工具创建一个 CB。
    """

    def __init__(self, name: str = "default",
                 fail_threshold: int = 3,
                 open_sec: float = 60.0) -> None:
        self.name = name
        self.fail_threshold = fail_threshold
        self.open_sec = open_sec

        self.state = CBState.CLOSED
        self.fail_count = 0
        self._opened_at: Optional[float] = None  # OPEN 开始时间戳

    # ---- 状态转换 ----
    def allow_call(self) -> bool:
        """判断是否允许本次调用（不执行任何逻辑，纯状态检查）。"""
        if self.state == CBState.OPEN:
            # 冷却完成 → HALF_OPEN
            if self._opened_at is not None and (time.monotonic() - self._opened_at) >= self.open_sec:
                self.state = CBState.HALF_OPEN
                return True  # HALF_OPEN 放行 1 次
            return False  # 冷却未完成 → 快速失败

        if self.state == CBState.HALF_OPEN:
            # HALF_OPEN 每次 call 都是 1 次试探（放行）
            return True

        # CLOSED → 放行
        return True

    def record_success(self) -> None:
        """本次调用成功 → CLOSED + 清零计数。"""
        self.state = CBState.CLOSED
        self.fail_count = 0
        self._opened_at = None

    def record_failure(self) -> None:
        """本次调用失败 → 累计计数，达阈值 → OPEN。"""
        if self.state == CBState.HALF_OPEN:
            # HALF_OPEN 失败 → 回 OPEN
            self.state = CBState.OPEN
            self._opened_at = time.monotonic()
            return

        self.fail_count += 1
        if self.fail_count >= self.fail_threshold:
            self.state = CBState.OPEN
            self._opened_at = time.monotonic()

    # ---- 便捷方法 ----
    def call(self, handler: Callable[..., Any], *args, **kwargs) -> Optional[Any]:
        """包装 try/except + 自动 record_success/failure。

        Returns:
            handler 返回值（成功）或 None（熔断 / handler 抛异常）。
        """
        if not self.allow_call():
            # OPEN 快速失败
            return None
        try:
            result = handler(*args, **kwargs)
            self.record_success()
            return result
        except Exception:
            self.record_failure()
            return None

    # ---- 调试 ----
    def status(self) -> dict:
        return {
            "name": self.name,
            "state": self.state.value,
            "fail_count": self.fail_count,
            "fail_threshold": self.fail_threshold,
            "open_sec": self.open_sec,
        }


# ===========================================================================
# 全局注册表（按工具名隔离的 CB 单例）
# ===========================================================================
_CB_REGISTRY: dict[str, CircuitBreaker] = {}


def get_circuit_breaker(name: str, *,
                        fail_threshold: int = 3,
                        open_sec: float = 60.0) -> CircuitBreaker:
    """按工具名取（或创建）CB 实例。dispatch 集成点。"""
    if name not in _CB_REGISTRY:
        _CB_REGISTRY[name] = CircuitBreaker(
            name=name, fail_threshold=fail_threshold, open_sec=open_sec,
        )
    return _CB_REGISTRY[name]


def reset_all() -> None:
    """测试用：清空注册表。"""
    _CB_REGISTRY.clear()
