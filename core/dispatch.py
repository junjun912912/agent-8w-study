"""
core/dispatch.py — 工具注册表 + 七字段 schema 校验
=================================================
对应简历锚点 v2："dispatch 表按意图注册 4 个工具...新增工具只加注册项、不改主循环"
02_spec.md §10 七字段 schema（每个工具必须声明）

工具注册后，dispatch 负责：
  1. 七字段 schema 校验（启动时强制）
  2. 权限拦截（permission 层）
  3. Cost Guard 检查
  4. 调用 handler + SafeReturn 包装
  5. Trace 记录（由 trace_logger 配合）
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .failure_types import FailureType, SafeReturn
from .permission import PermissionTier, check_permission, tier_from_string
from .cost_guard import CostGuard


@dataclass
class ToolSchema:
    """02_spec.md §10 七字段 schema — 每个工具注册必须声明。"""
    idempotency_key: Optional[str] = None           # 写类必填；重放不重复写入
    timeout_sec: int = 15                            # 工具自声明上限（verify 断言 ≤ .env）
    circuit_breaker: Optional[dict] = None           # {fail_threshold, open_sec}
    retry_policy: Optional[dict] = None              # {max_retries, backoff, fallback_provider}
    cost_guard: Optional[dict] = None                # {token_budget_per_trajectory}
    permission_tier: PermissionTier = PermissionTier.AUTO_READ
    trace_fields: list = field(default_factory=lambda: [
        "tool_name", "args", "result", "latency_ms", "token_in", "token_out"
    ])

    def validate(self) -> list[str]:
        """启动时 schema 自检。返回问题列表，空列表 = OK。"""
        issues: list[str] = []
        # 读类 timeout ≤ env 上限，写类无泛化上限（02_spec.md §8 修法）
        max_timeout = int(os.environ.get("TOOL_MAX_TIMEOUT_SEC", "60"))
        if self.timeout_sec > max_timeout:
            issues.append(f"timeout_sec={self.timeout_sec} 超过 .env TOOL_MAX_TIMEOUT_SEC={max_timeout}")
        # 写类工具必须有 idempotency_key（permission 为 dry_run_confirm 或 explicit_confirm）
        if self.permission_tier in (PermissionTier.DRY_RUN_CONFIRM, PermissionTier.EXPLICIT_CONFIRM):
            if not self.idempotency_key:
                issues.append(f"写类工具必须声明 idempotency_key")
        return issues


class ToolRegistry:
    """全局工具注册表（dispatch 单例）。"""

    def __init__(self) -> None:
        self._tools: dict[str, dict] = {}  # name → {handler, schema, intent_match}
        self._intent_map: dict[str, list[str]] = {}  # intent → [tool_name]
        self._pending_confirmations: dict[str, tuple[str, dict]] = {}  # confirm_token → (tool_name, args)

    def register(
        self,
        name: str,
        handler: Callable[..., Any],
        *,
        intent_match: Optional[Callable[[str], bool]] = None,
        intent: Optional[str] = None,
        **schema_kwargs,
    ) -> None:
        """注册工具（02_spec.md §10 标准入口）。

        Args:
            name: 工具唯一名
            handler: 执行函数
            intent_match: 可选，根据用户 query 判断是否匹配
            intent: 可选，直接声明所属 intent 名
            **schema_kwargs: ToolSchema 七字段（idempotency_key / timeout_sec / ...）
        """
        schema = ToolSchema(**schema_kwargs)
        issues = schema.validate()
        if issues:
            raise ValueError(f"工具 {name} schema 校验失败: {issues}")

        self._tools[name] = {
            "handler": handler,
            "schema": schema,
            "intent_match": intent_match,
            "intent": intent,
        }
        if intent:
            self._intent_map.setdefault(intent, []).append(name)

    def dispatch(
        self,
        tool_name: str,
        args: dict,
        *,
        thread_id: str = "",
        cost_guard: Optional[CostGuard] = None,
    ) -> SafeReturn:
        """执行工具（含权限拦截 + cost guard + SafeReturn 包装）。"""
        tool = self._tools.get(tool_name)
        if not tool:
            return SafeReturn.fail(
                error=f"未注册工具: {tool_name}",
                failure_type=FailureType.TOOL_MISSELECT,
            )

        handler: Callable = tool["handler"]
        schema: ToolSchema = tool["schema"]

        # 1. 权限拦截
        perm_result = check_permission(schema.permission_tier, tool_name, args)
        if perm_result is not None:
            # DRY_RUN_CONFIRM / EXPLICIT_CONFIRM → 生成 confirm_token 并存储到 pending
            if schema.permission_tier in (PermissionTier.DRY_RUN_CONFIRM,
                                          PermissionTier.EXPLICIT_CONFIRM):
                # 生成 confirm_token = args 哈希（写类幂等）
                args_hash = hashlib.sha256(
                    (tool_name + json.dumps(args, sort_keys=True, default=str)).encode()
                ).hexdigest()[:12]
                confirm_token = f"cfm_{args_hash}"
                self._pending_confirmations[confirm_token] = (tool_name, args)
                # 覆盖 permission 返回：带 preview + confirm_token
                preview = {
                    "tool": tool_name,
                    "args_received": args,
                    "planned_action": f"执行 {tool_name}，预计影响 1 条记录",
                    "confirm_token": confirm_token,
                }
                return SafeReturn.fail(
                    error=f"工具 {tool_name} 需要确认",
                    error_type="permission",
                    failure_type=FailureType.RULE_CONFLICT,
                    user_message=f"📋 以下是拟执行的变更预览，请确认后再执行。confirm_token={confirm_token}",
                    preview=preview,
                )
            return perm_result

        # 2. Cost Guard 检查（B43）
        if cost_guard is not None:
            est_in = sum(len(str(v)) for v in args.values())
            est_out = schema.cost_guard.get("token_budget_per_trajectory", 0) if schema.cost_guard else 0
            ok, reason = cost_guard.check_call(est_in, est_out)
            if not ok:
                return SafeReturn.fail(
                    error=reason or "token 预算耗尽",
                    error_type="cost_guard",
                    failure_type=FailureType.CONTEXT_POLLUTION,  # 预算耗尽 → 上下文污染类
                    user_message="⚠️ token 预算耗尽，无法继续调用工具。",
                )

        # 3. 执行 handler + SafeReturn 包装
        import time
        t0 = time.perf_counter()
        try:
            raw_result = handler(**args)
            latency_ms = (time.perf_counter() - t0) * 1000
            return SafeReturn.success(raw_result, latency_ms=latency_ms, tool=tool_name)
        except Exception as e:
            latency_ms = (time.perf_counter() - t0) * 1000
            return SafeReturn.fail(
                error=str(e),
                error_type="tool",
                failure_type=FailureType.TOOL_MISSELECT,
                latency_ms=latency_ms,
                tool=tool_name,
            )

    def list_tools(self) -> list[dict]:
        """列出所有已注册工具（schema 七字段可断言）。"""
        return [
            {
                "name": name,
                "intent": info["intent"],
                "permission_tier": info["schema"].permission_tier.value,
                "timeout_sec": info["schema"].timeout_sec,
                "idempotency_key": info["schema"].idempotency_key,
                "circuit_breaker": info["schema"].circuit_breaker,
                "retry_policy": info["schema"].retry_policy,
                "cost_guard": info["schema"].cost_guard,
                "trace_fields": info["schema"].trace_fields,
            }
            for name, info in self._tools.items()
        ]

    def match_intent(self, query: str) -> Optional[str]:
        """根据 query 模糊匹配最可能的工具（ReAct loop 路由用）。"""
        best_tool = None
        best_score = 0
        for name, info in self._tools.items():
            match_fn = info["intent_match"]
            if match_fn and match_fn(query):
                score = 1
                # 简单的关键词长度加权
                best_tool = name
                break
        return best_tool

    def confirm(self, tool_name: str, args: dict, *, confirm_token: str) -> SafeReturn:
        """二次确认后真正执行写类工具（B40：DRY_RUN_CONFIRM → confirm 流程）。

        Args:
            tool_name: 工具名
            args: 调用参数
            confirm_token: 从 preview 返回的 confirm_token

        Returns:
            SafeReturn：ok=True 代表真正执行成功；ok=False 代表 token 无效 / 已过期
        """
        pending = self._pending_confirmations.pop(confirm_token, None)
        if pending is None:
            return SafeReturn.fail(
                error=f"confirm_token 无效或已过期: {confirm_token}",
                error_type="permission",
                failure_type=FailureType.RULE_CONFLICT,
                user_message="🔒 确认令牌无效，请重新发起变更请求。",
            )

        pending_tool, pending_args = pending
        if pending_tool != tool_name or pending_args != args:
            return SafeReturn.fail(
                error="confirm_token 与当前调用参数不匹配",
                error_type="permission",
                failure_type=FailureType.RULE_CONFLICT,
                user_message="🔒 参数不匹配，拒绝执行。",
            )

        tool = self._tools.get(tool_name)
        if not tool:
            return SafeReturn.fail(
                error=f"未注册工具: {tool_name}",
                failure_type=FailureType.TOOL_MISSELECT,
            )

        # 跳过权限拦截（已经 confirm 过了），直接执行 handler
        import time
        t0 = time.perf_counter()
        try:
            raw_result = tool["handler"](**args)
            latency_ms = (time.perf_counter() - t0) * 1000
            return SafeReturn.success(
                raw_result, latency_ms=latency_ms, tool=tool_name,
                confirmed=True, confirm_token=confirm_token,
            )
        except Exception as e:
            latency_ms = (time.perf_counter() - t0) * 1000
            return SafeReturn.fail(
                error=str(e),
                error_type="tool",
                failure_type=FailureType.TOOL_MISSELECT,
                latency_ms=latency_ms,
                tool=tool_name,
            )


# 全局单例
dispatch = ToolRegistry()
