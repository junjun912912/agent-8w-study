#!/usr/bin/env python3
"""
agent/B37/verify_tool_registry.py — B37 工具注册表分离验收
===========================================================
类别：unit_logic + e2e_business（02_spec.md §9.1）
"声明即实现"（AGENTS.md PostToolUse Q-H3）：
  - 声明了 dispatch 七字段 schema → verify 必有七字段断言
  - 声明了新增工具只改 registry 不改 loop → verify 必有开闭原则断言
  - 声明了 FORBIDDEN 直接 reject → verify 必有 FORBIDDEN 拦截断言

运行：uv run python agent/B37/verify_tool_registry.py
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
    print(f"  🔧 B37 工具注册表分离验收")
    print(f"{'='*60}\n")

    # =======================================================================
    # 0. import 连通性（红测 → 绿测：tools/ 还没写 → FAIL）
    # =======================================================================
    print("🔗 [0] import 连通性")
    try:
        from agent.B37.tools import register_all_tools  # noqa: F401
        check("agent.B37.tools import", True)
    except Exception as e:
        check("agent.B37.tools import", False, str(e)[:80])
        print("\n  ⚠️  tools/ 还没写，红测阶段到此结束")
        return 1

    # =======================================================================
    # 1. 4 个工具已注册 + 七字段 schema 完整（02_spec.md §10）
    # =======================================================================
    print("\n📋 [1] dispatch 七字段 schema 注册")
    from core.dispatch import dispatch
    register_all_tools()  # 注册所有工具

    tools = dispatch.list_tools()
    tool_names = {t["name"] for t in tools}
    expected_tools = {"product_info", "exact_faq", "keyword_faq", "rag_retrieve"}
    check("4 个工具已注册", expected_tools.issubset(tool_names),
          f"实际: {tool_names}")

    # 七字段 schema 每个都有
    required_fields = {
        "permission_tier", "timeout_sec", "idempotency_key",
        "circuit_breaker", "retry_policy", "cost_guard", "trace_fields",
    }
    for t in tools:
        missing = required_fields - set(t.keys())
        check(f"工具 {t['name']} 七字段完整", len(missing) == 0,
              f"缺失: {missing}")

    # 写类工具（DRY_RUN_CONFIRM）必须有 idempotency_key（读类允许 None）
    write_tools = [t for t in tools
                   if t["permission_tier"] in ("dry_run_confirm", "explicit_confirm")]
    for wt in write_tools:
        check(f"写类工具 {wt['name']} 有 idempotency_key",
              wt["idempotency_key"] is not None)

    # =======================================================================
    # 2. dispatch.dispatch() 正确路由 + SafeReturn 包装
    # =======================================================================
    print("\n🔗 [2] dispatch 执行 + SafeReturn")

    ret = dispatch.dispatch("product_info", {"query": "Pro 的价格"})
    check("product_info dispatch 返回 SafeReturn", hasattr(ret, "ok"))
    check("product_info ok=True", ret.ok is True)
    check("product_info.result 有 answer",
          ret.result and ret.result.get("answer") is not None)

    ret2 = dispatch.dispatch("exact_faq", {"query": "Pro 的保修"})
    check("exact_faq dispatch ok=True", ret2.ok is True)

    # 未注册工具 → FailureType.TOOL_MISSELECT
    ret3 = dispatch.dispatch("nonexistent_tool", {})
    check("未注册工具 ok=False", ret3.ok is False)
    check("未注册工具 failure_type=TOOL_MISSELECT",
          ret3.failure_type.value == "tool_misselect" if ret3.failure_type else False)

    # FORBIDDEN 工具在 dispatch 层直接 reject（不进 handler）
    from core.permission import PermissionTier
    from core.dispatch import dispatch as _dispatch
    _dispatch.register(
        name="delete_knowledge",
        handler=lambda **kw: {"ok": True},
        permission_tier=PermissionTier.FORBIDDEN,
        timeout_sec=5,
    )
    ret4 = dispatch.dispatch("delete_knowledge", {})
    check("FORBIDDEN 工具 dispatch 拦截 ok=False", ret4.ok is False)
    check("FORBIDDEN failure_type=RULE_CONFLICT",
          ret4.failure_type.value == "rule_conflict" if ret4.failure_type else False)

    # =======================================================================
    # 3. Agent Loop 通过 dispatch 调用工具（B36 → B37 升级验证）
    # =======================================================================
    print("\n🤖 [3] Agent Loop 通过 dispatch（不碰硬编码 handler）")
    from agent.B36.agent_loop import CustomerAgentLoop
    loop = CustomerAgentLoop()

    result = loop.invoke("Pro 的价格是多少？", verbose=False)
    check("Agent Loop invoke 正常返回", result.get("answer") is not None)
    check("Agent Loop converged=True", result.get("converged") is True)

    # 工具名在 dispatch 注册表中能找到
    tools_used = result.get("tools_used", [])
    registered_names = {t["name"] for t in dispatch.list_tools()}
    for tu in tools_used:
        check(f"tools_used 中的 {tu} 在 dispatch 已注册",
              tu in registered_names,
              f"已注册: {registered_names}")

    # =======================================================================
    # 4. 开闭原则：新增第 5 个工具只改 registry 不改 loop
    # =======================================================================
    print("\n🔓 [4] 开闭原则：新增工具只改 registry")
    # 这个断言的含义：dispatch.list_tools() 现在有 5 个工具了（4 原有 + 1 新增 delete_knowledge）
    # 但我们**没有改 agent_loop.py 的任何代码**
    # 所以 loop.invoke 应该仍然正常工作（不因为加了工具而崩）
    new_count = len(dispatch.list_tools())
    check("新增 delete_knowledge 后 dispatch 有 5 个工具",
          new_count >= 5, f"实际: {new_count}")

    # loop 仍正常跑（证明 loop 主循环不因为加了工具而改）
    result3 = loop.invoke("保修政策", verbose=False)
    check("新增工具后 loop 仍正常工作", result3.get("answer") is not None)

    # =======================================================================
    # 汇总
    # =======================================================================
    print(f"\n{'='*60}")
    total = PASS + FAIL
    print(f"  🎯 B37 验收: {PASS}/{total}")
    if FAIL_REASONS:
        print(f"  ❌ 失败: {FAIL}/{total}")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print(f"{'='*60}")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
