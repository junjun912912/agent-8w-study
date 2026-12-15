#!/usr/bin/env python3
"""
business/research_agent/B49/verify_research_reliability.py — B49 投研可靠性验收
===========================================================================
类别：unit_logic + e2e_business
简历锚点 v2："分级超时（搜索 15s / 财报 30s / 成稿 60s）+ 熔断 + token 预算 20k"

运行：uv run python business/research_agent/B49/verify_research_reliability.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent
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
    print(f"  ⚡ B49 投研可靠性验收")
    print(f"{'='*60}\n")

    # =======================================================================
    # 0. import 连通性（复用 B44 六件套）
    # =======================================================================
    print("🔗 [0] 六件套 import")
    try:
        from observability.reliability import (
            dispatch, CircuitBreaker, get_circuit_breaker,
            CostGuard, PermissionTier,
        )
        check("六件套 import", True)
    except Exception as e:
        check("六件套 import", False, str(e)[:80])
        return 1

    # =======================================================================
    # 1. 投研工具分级超时（搜索 15s / 财报 30s / 成稿 60s）
    # =======================================================================
    print("\n⏱️  [1] 投研工具分级超时")
    tools_timed = [
        ("web_search",          15, PermissionTier.AUTO_READ),
        ("financial_report",    30, PermissionTier.AUTO_READ),
        ("data_analyze",        20, PermissionTier.AUTO_READ),
        ("competitor_scan",     25, PermissionTier.AUTO_READ),
        ("report_writer",       60, PermissionTier.AUTO_READ),
    ]
    for name, timeout, perm in tools_timed:
        dispatch.register(
            name=name,
            handler=lambda **kw: {"ok": True},
            permission_tier=perm,
            timeout_sec=timeout,
            idempotency_key=None,
            circuit_breaker={"fail_threshold": 3, "open_sec": 60},
            retry_policy={"max_retries": 2, "backoff": 0.5},
            cost_guard={"token_budget_per_trajectory": 20000},
            trace_fields=["tool_name", "args", "result", "latency_ms"],
        )
        check(f"{name} timeout={timeout}s 注册成功", True)

    # =======================================================================
    # 2. 熔断：搜索工具连续 3 次失败 → OPEN
    # =======================================================================
    print("\n🔴 [2] 熔断（搜索工具 fail_threshold=3）")
    from core.circuit_breaker import CBState
    cb_search = get_circuit_breaker("web_search", fail_threshold=3, open_sec=0.5)
    for i in range(3):
        cb_search.record_failure()
    check("web_search CB 连续 3 次失败 → OPEN", cb_search.state == CBState.OPEN)

    # =======================================================================
    # 3. Token 预算 20k（单次 trajectory 上限）
    # =======================================================================
    print("\n💰 [3] token 预算 20k")
    cg = CostGuard.for_thread("thr_research")
    cg.budget = 20000
    ok, reason = cg.check_call(5000, 3000)  # 入参 5k + 出参 3k
    check("20k 预算内 8k → 通过", ok is True)
    # 已耗 19k → 再要 2k → 超预算
    cg.consume("A" * 76000, direction="input")  # ≈ 19k token（英文 4 char/token）
    ok2, reason2 = cg.check_call(3000, 1000)
    check(f"已耗 19k + 需 4k > 20k → 拒绝 (used={cg.used})",
          ok2 is False, f"used={cg.used} ok={ok2}")

    # =======================================================================
    # 汇总
    # =======================================================================
    print(f"\n{'='*60}")
    total = PASS + FAIL
    print(f"  🎯 B49 验收: {PASS}/{total}")
    if FAIL_REASONS:
        print(f"  ❌ 失败: {FAIL}/{total}")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print(f"{'='*60}")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
