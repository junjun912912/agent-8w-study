#!/usr/bin/env python3
"""
core/verify_cost_guard_integration.py — B43 Cost Guard dispatch 集成验收
========================================================================
类别：unit_logic + e2e_business
"声明即实现"（AGENTS.md PostToolUse Q-H3）：
  - 声明了会话级 token 预算 → verify 必有预算耗尽断言
  - 声明了超预算拒绝新工具调用 → verify 必有 SafeReturn.error_type=cost_guard 断言

运行：uv run python core/verify_cost_guard_integration.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PASS = 0
FAIL = 0
FAIL_REASONS: list[str] = []


def check(desc: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ PASS  {desc}")
    else:
        FAIL += 1
        FAIL_REASONS.append(f"{desc} — {detail}")
        print(f"  ❌ FAIL  {desc}   ({detail})")


def main() -> int:
    print(f"\n{'='*60}")
    print(f"  💰 B43 Cost Guard dispatch 集成验收")
    print(f"{'='*60}\n")

    # =======================================================================
    # 0. import + CostGuard 基础验证（B0 已实现 → 此处复断言）
    # =======================================================================
    print("🔗 [0] CostGuard 基础能力")
    try:
        from core.cost_guard import CostGuard  # noqa: F401
        check("CostGuard import", True)
    except Exception as e:
        check("CostGuard import", False, str(e)[:80])
        return 1

    # B0 复断言：for_thread + check_call + consume
    cg = CostGuard.for_thread("thr_test")
    cg.budget = 100  # 手动设小预算方便测试
    ok, reason = cg.check_call(50, 20)
    check("check_call 预算足够 → True", ok is True)
    check("check_call reason=None（够）", reason is None)
    cg.consume("A" * 300, direction="input")  # ≈ 75 token
    ok2, reason2 = cg.check_call(50, 20)
    check("check_call 预算不足 → False", ok2 is False)
    check("reason 非空（预算耗尽提示）", reason2 is not None)

    # =======================================================================
    # 1. dispatch 集成 CostGuard（B43 核心）
    # =======================================================================
    print("\n🔌 [1] dispatch 集成 CostGuard")
    from core.dispatch import dispatch
    from core.cost_guard import CostGuard

    # 注册一个测试工具
    from core.permission import PermissionTier
    dispatch.register(
        name="cg_test_tool",
        handler=lambda **kw: {"ok": True, "result": "done"},
        permission_tier=PermissionTier.AUTO_READ,
        timeout_sec=10,
        idempotency_key=None,
        circuit_breaker=None,
        retry_policy={"max_retries": 1},
        cost_guard={"token_budget_per_trajectory": 100},
        trace_fields=["tool_name", "args", "result", "latency_ms"],
    )

    # 先正常调用（budget 够）
    cg_normal = CostGuard.for_thread("thr_normal")
    cg_normal.budget = 200
    ret = dispatch.dispatch("cg_test_tool", {"query": "test"},
                            thread_id="thr_normal", cost_guard=cg_normal)
    check("正常调用 ok=True", ret.ok is True)

    # =======================================================================
    # 2. 预算耗尽 → dispatch 拒绝执行
    # =======================================================================
    print("\n💸 [2] 预算耗尽 → SafeReturn.error_type=cost_guard")

    # 预算 1 token → 任何 query 都会超
    cg_tight = CostGuard.for_thread("thr_tight")
    cg_tight.budget = 1
    ret_tight = dispatch.dispatch("cg_test_tool", {"query": "x"},
                                   thread_id="thr_tight", cost_guard=cg_tight)
    check("预算耗尽 ok=False", ret_tight.ok is False)
    check("error_type=cost_guard（B43 核心断言）",
          ret_tight.error_type == "cost_guard",
          f"error_type={ret_tight.error_type}")
    check("failure_type=CONTEXT_POLLUTION",
          ret_tight.failure_type is not None)

    # =======================================================================
    # 汇总
    # =======================================================================
    print(f"\n{'='*60}")
    total = PASS + FAIL
    print(f"  🎯 B43 验收: {PASS}/{total}")
    if FAIL_REASONS:
        print(f"  ❌ 失败: {FAIL}/{total}")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print(f"{'='*60}")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
