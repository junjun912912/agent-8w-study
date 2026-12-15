"""
observability/reliability/__init__.py — 可靠性六件套统一封装
=========================================================
简历锚点 v2："可靠性六件套全量集成 + Cross-Origin Resilience"
02_spec.md §10/§12：六件套 schema 注册 + FailureType 四类归因

统一暴露（业务代码一行 import 拿到所有六件套）：
  from observability.reliability import (
      FailureType, SafeReturn, PermissionTier,
      CircuitBreaker, get_circuit_breaker,
      IdempotencyStore, idempotency_key,
      CostGuard,
      dispatch,
  )
"""

from core.failure_types import FailureType, SafeReturn
from core.permission import PermissionTier, check_permission
from core.circuit_breaker import CircuitBreaker, get_circuit_breaker, CBState
from core.idempotency import IdempotencyStore, idempotency_key
from core.cost_guard import CostGuard
from core.dispatch import dispatch


__all__ = [
    # FailureType + SafeReturn（统一返回）
    "FailureType", "SafeReturn",
    # 权限三层模型
    "PermissionTier", "check_permission",
    # Circuit Breaker 熔断
    "CircuitBreaker", "get_circuit_breaker", "CBState",
    # Idempotency 幂等
    "IdempotencyStore", "idempotency_key",
    # Cost Guard Token 预算
    "CostGuard",
    # Dispatch 统一入口（七字段 schema）
    "dispatch",
]
