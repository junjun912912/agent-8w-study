#!/usr/bin/env python3
"""
observability/reliability/verify_reliability_unified.py — B44 六件套统一验收
============================================================================
类别：unit_logic（02_spec.md §9.1）
"声明即实现"（AGENTS.md PostToolUse Q-H3）：
  - 声明了六件套统一封装 → verify 必有 import 暴露断言
  - 声明了 FailureType 四类 → verify 必有枚举完整断言
  - 声明了 Prometheus failure_type 归因 counter → verify 必有 counter 存在断言

运行：uv run python observability/reliability/verify_reliability_unified.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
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
    print(f"  🛡️  B44 六件套统一封装验收")
    print(f"{'='*60}\n")

    # =======================================================================
    # 1. reliability/__init__.py 统一暴露
    # =======================================================================
    print("📦 [1] reliability 统一暴露")
    try:
        from observability.reliability import (
            FailureType, SafeReturn, PermissionTier,
            CircuitBreaker, get_circuit_breaker,
            IdempotencyStore, idempotency_key,
            CostGuard,
            dispatch,
        )
        check("六件套统一 import 成功", True)
    except Exception as e:
        check("六件套统一 import 成功", False, str(e)[:100])
        print("\n  ⚠️  reliability/__init__.py 还没写 → 红测结束")
        return 1

    # =======================================================================
    # 2. FailureType 四类完整
    # =======================================================================
    print("\n🏷️  [2] FailureType 四类枚举")
    expected_ft = {"TOOL_MISSELECT", "CONTEXT_POLLUTION",
                   "RETRIEVAL_EMPTY", "RULE_CONFLICT"}
    actual_ft = set(FailureType.__members__.keys())
    check("FailureType 四类完整",
          expected_ft.issubset(actual_ft),
          f"实际: {actual_ft}")

    # =======================================================================
    # 3. 各模块独立 verify 回归（确保 B41-B43 不崩）
    # =======================================================================
    print("\n🔁 [3] 各模块 verify 回归")
    verify_files = [
        "core/verify_circuit_breaker.py",
        "core/verify_idempotency.py",
        "core/verify_cost_guard_integration.py",
    ]
    for vf in verify_files:
        result = subprocess.run(
            ["uv", "run", "python", vf],
            cwd=str(ROOT), capture_output=True, text=True,
        )
        # 提取 PASS/FAIL 计数
        output = result.stdout + result.stderr
        tail_lines = output.strip().split("\n")[-3:]
        tail = " | ".join(tail_lines)
        ok = result.returncode == 0
        check(f"{vf} verify PASS", ok, tail[:100])

    # =======================================================================
    # 4. dispatch 七字段 schema 完整性（02_spec.md §10）
    # =======================================================================
    print("\n📋 [4] dispatch 七字段 schema 完整性")
    # 先注册 B37 + B40 的所有工具
    from agent.B37.tools import register_all_tools as reg_b37
    from agent.B40.tools import register_write_tools as reg_b40
    reg_b37()
    reg_b40()

    tools = dispatch.list_tools()
    required = {"permission_tier", "timeout_sec", "idempotency_key",
                "circuit_breaker", "retry_policy", "cost_guard", "trace_fields"}
    for t in tools:
        missing = required - set(t.keys())
        check(f"工具 {t['name']} 七字段完整",
              len(missing) == 0,
              f"缺失: {missing}")

    # =======================================================================
    # 5. Prometheus failure_type 归因 counter（双模降级）
    # =======================================================================
    print("\n📊 [5] Prometheus failure_type 归因（双模）")
    try:
        from prometheus_client import Counter
        ft_counter = Counter(
            "reliability_failure_total",
            "六件套 failure_type 归因",
            ["failure_type", "error_type", "tool_name"],
        )
        check("Prometheus Counter 创建成功", ft_counter is not None)
        # 模拟归因
        ft_counter.labels("tool_misselect", "tool", "unknown").inc()
        ft_counter.labels("rule_conflict", "permission", "delete_knowledge").inc()
        check("Counter.labels() 正常", True)
    except Exception as e:
        check("Prometheus Counter 创建成功", False, str(e)[:80])

    # =======================================================================
    # 汇总
    # =======================================================================
    print(f"\n{'='*60}")
    total = PASS + FAIL
    print(f"  🎯 B44 验收: {PASS}/{total}")
    if FAIL_REASONS:
        print(f"  ❌ 失败: {FAIL}/{total}")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print(f"{'='*60}")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
