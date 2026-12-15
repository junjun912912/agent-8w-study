#!/usr/bin/env python3
"""
core/verify_circuit_breaker.py — B41 熔断验收
================================================
类别：unit_logic（02_spec.md §9.1）
"声明即实现"（AGENTS.md PostToolUse Q-H3）：
  - 声明了 CLOSED→OPEN→HALF_OPEN 三态 → verify 必有状态转换断言
  - 声明了连续 N 次失败熔断 → verify 必有触发断言
  - 声明了冷却后半放 → verify 必有冷却 + 半放断言

运行：uv run python core/verify_circuit_breaker.py
"""

from __future__ import annotations

import sys
import time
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
    print(f"  ⚡ B41 Circuit Breaker 熔断验收")
    print(f"{'='*60}\n")

    # =======================================================================
    # 0. import 连通性（红测 → 绿测）
    # =======================================================================
    print("🔗 [0] import 连通性")
    try:
        from core.circuit_breaker import CircuitBreaker, CBState  # noqa: F401
        check("CircuitBreaker + CBState import", True)
    except Exception as e:
        check("CircuitBreaker + CBState import", False, str(e)[:80])
        print("\n  ⚠️  circuit_breaker.py 还没写 → 红测结束")
        return 1

    # =======================================================================
    # 1. 三态枚举（CLOSED / OPEN / HALF_OPEN）
    # =======================================================================
    print("\n🏷️  [1] CBState 三态")
    from core.circuit_breaker import CircuitBreaker, CBState
    check("三态枚举完整", set(CBState.__members__.keys()) == {"CLOSED", "OPEN", "HALF_OPEN"})

    # =======================================================================
    # 2. 初始状态 CLOSED + 正常放行
    # =======================================================================
    print("\n🟢 [2] CLOSED 正常放行")
    cb = CircuitBreaker(name="test_cb", fail_threshold=3, open_sec=0.1)
    check("初始状态 = CLOSED", cb.state == CBState.CLOSED)
    check("连续成功不放熔断", cb.allow_call() is True)
    check("连续成功不放熔断", cb.allow_call() is True)

    # =======================================================================
    # 3. 连续 fail_threshold 次失败 → OPEN
    # =======================================================================
    print("\n🔴 [3] 连续 N 次失败 → OPEN")
    cb2 = CircuitBreaker(name="cb2", fail_threshold=3, open_sec=0.5)
    for i in range(3):
        cb2.record_failure()
    check("3 次失败后状态 = OPEN", cb2.state == CBState.OPEN, f"实际={cb2.state}")
    check("OPEN 状态 allow_call() = False（快速失败）", cb2.allow_call() is False)
    check("OPEN 状态调用不进 handler（快速返回 CircuitOpen 错误）",
          cb2.call(lambda: "ok") is None)  # cb.call 在 OPEN 时返回 None

    # =======================================================================
    # 4. 冷却后 → HALF_OPEN → 成功 → CLOSED
    # =======================================================================
    print("\n🟡 [4] 冷却 → HALF_OPEN → 成功 → CLOSED")
    time.sleep(0.6)  # open_sec=0.5 → 冷却完成
    # 惰性状态转换：调 allow_call() 触发 OPEN→HALF_OPEN
    _ = cb2.allow_call()
    check("冷却后状态 = HALF_OPEN（惰性触发）", cb2.state == CBState.HALF_OPEN,
          f"实际={cb2.state}")
    check("HALF_OPEN allow_call() = True（允许 1 次试探）", cb2.allow_call() is True)

    # HALF_OPEN 成功 → 回到 CLOSED
    cb2.record_success()
    check("HALF_OPEN 成功 → CLOSED", cb2.state == CBState.CLOSED)
    check("回到 CLOSED 后恢复放行", cb2.allow_call() is True)

    # =======================================================================
    # 5. HALF_OPEN 失败 → 回到 OPEN
    # =======================================================================
    print("\n↩️  [5] HALF_OPEN 失败 → 回到 OPEN")
    cb3 = CircuitBreaker(name="cb3", fail_threshold=2, open_sec=0.5)
    cb3.record_failure()
    cb3.record_failure()  # 2 次 → OPEN
    time.sleep(0.6)        # → HALF_OPEN（惰性触发）
    _ = cb3.allow_call()
    check("进入 HALF_OPEN（惰性触发）", cb3.state == CBState.HALF_OPEN)
    cb3.record_failure()    # HALF_OPEN 失败 → 回 OPEN
    check("HALF_OPEN 失败 → 回到 OPEN", cb3.state == CBState.OPEN)

    # =======================================================================
    # 6. cb.call() 便捷方法（包装 try/except + 自动 record_success/failure）
    # =======================================================================
    print("\n🔧 [6] cb.call() 便捷方法")
    cb4 = CircuitBreaker(name="cb4", fail_threshold=2, open_sec=0.5)

    # 正常成功
    result = cb4.call(lambda: "hello")
    check("cb.call 成功返回结果", result == "hello")

    # 失败 → record_failure
    def raise_err():
        raise ValueError("test error")
    err_result = cb4.call(raise_err)
    check("cb.call 失败返回 None", err_result is None)
    check("失败后 record_failure 被调用", cb4.fail_count == 1)

    # 连续失败触发熔断
    cb4.call(raise_err)  # 第 2 次
    check("2 次失败后 OPEN", cb4.state == CBState.OPEN)
    check("OPEN 时 cb.call 直接返回 None（不执行 handler）",
          cb4.call(lambda: "never called") is None)

    # =======================================================================
    # 汇总
    # =======================================================================
    print(f"\n{'='*60}")
    total = PASS + FAIL
    print(f"  🎯 B41 验收: {PASS}/{total}")
    if FAIL_REASONS:
        print(f"  ❌ 失败: {FAIL}/{total}")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print(f"{'='*60}")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
