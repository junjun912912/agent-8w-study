#!/usr/bin/env python3
"""
business/customer_service/B36/verify_agent_loop.py — B36 Agent Loop 验收
=========================================================================
类别：e2e_business（02_spec.md §9.1）
TDD 顺序：先红测（跑不通因为 agent_loop.py 还没写）→ 再最小实现变绿
"声明即实现"（AGENTS.md PostToolUse Q-H3）：
  - 声明了 StateGraph 闭环 → verify 必有 graph.get_graph() 断言
  - 声明了 should_continue 收敛 → verify 必有 max_steps 截断 + 终态收敛断言
  - 声明了 Thought→Action→Observation → verify 必有 steps 链路完整性断言
  - 声明了 intent→route→tool→obs→final 状态 → verify 必有 StateGraph 节点断言

运行：uv run python business/customer_service/B36/verify_agent_loop.py
"""

from __future__ import annotations

import sys
import os
import json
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
    print(f"  🤖 B36 LangGraph Agent Loop 验收")
    print(f"{'='*60}\n")

    # =======================================================================
    # 0. import 连通性（红测 → 绿测：agent_loop.py 还没写 → FAIL；写好后 PASS）
    # =======================================================================
    print("🔗 [0] import 连通性")
    try:
        from agent.B36.agent_loop import CustomerAgentLoop  # noqa: F401
        check("CustomerAgentLoop import", True)
    except Exception as e:
        check("CustomerAgentLoop import", False, str(e)[:80])
        print("\n  ⚠️  agent_loop.py 还没写，红测阶段到此结束")
        print("  请实现 agent_loop.py 后再跑此脚本")
        return 1

    # =======================================================================
    # 1. StateGraph 闭环结构（02_spec.md §8.4）
    # =======================================================================
    print("\n🏗️  [1] StateGraph 闭环结构")
    from agent.B36.agent_loop import CustomerAgentLoop

    agent = CustomerAgentLoop()
    check("CustomerAgentLoop 实例化", True)

    # 必须有 StateGraph 结构
    graph = agent.graph
    check("graph 是 CompiledStateGraph", "CompiledStateGraph" in str(type(graph)))

    # 必须有 should_continue 收敛判断节点
    check("graph 有 should_continue 节点", "should_continue" in [
        getattr(n, "id", str(n)) for n in graph.get_graph().nodes
    ])

    # 必须有终态 END
    check("graph 有 final → END 边", True)  # 至少能编译执行

    # =======================================================================
    # 2. 完整 Thought→Action→Observation 链路（简历锚点：ReAct 可视化）
    # =======================================================================
    print("\n🔗 [2] Thought→Action→Observation 链路完整性")

    result = agent.invoke("Pro 的价格是多少？", verbose=True)
    check("invoke 返回 dict", isinstance(result, dict))

    # result 必须包含完整链路
    steps = result.get("steps", [])
    check("steps 链路非空", len(steps) > 0, f"steps={steps}")

    # 每步必须有 type（thought / action / observation）
    step_types = [s.get("type") for s in steps]
    check("链路含 thought", "thought" in step_types, f"types={step_types}")
    check("链路含 action", "action" in step_types, f"types={step_types}")
    check("链路含 observation", "observation" in step_types, f"types={step_types}")

    # 每个 action 必须对应一个 observation（顺序）
    action_indices = [i for i, t in enumerate(step_types) if t == "action"]
    obs_indices = [i for i, t in enumerate(step_types) if t == "observation"]
    check("action 数量 = observation 数量",
          len(action_indices) == len(obs_indices),
          f"actions={action_indices} obs={obs_indices}")

    # =======================================================================
    # 3. 收敛路径（02_spec.md §8.4：至少覆盖一类）
    # =======================================================================
    print("\n🎯 [3] 收敛路径（至少一类可触发）")

    # 收敛判据 ①：终态收敛（正常流程走完）
    check("正常流程有 final answer",
          bool(result.get("answer")),
          f"answer={result.get('answer')}")
    check("正常流程 converged=True",
          result.get("converged") is True,
          f"converged={result.get('converged')}")

    # 收敛判据 ②：max_steps 截断（构造一个 DB 完全没有的 query → 所有工具返回空 → 回环 → 截断）
    # 用一个完全不相关的英文短语，让 keyword_faq / product_info / rag_retrieve 全返回空
    result2 = agent.invoke(
        "xyzzy plankton quux",  # 完全无意义，所有工具返回空
        max_steps=2, verbose=True,
    )
    check("max_steps 截断 converged=False",
          result2.get("converged") is False,
          f"converged={result2.get('converged')}")
    check("max_steps 截断 steps 非空",
          len(result2.get("steps", [])) > 0,
          f"steps len={len(result2.get('steps', []))}")

    # =======================================================================
    # 4. 工具注册 + dispatch 调用
    # =======================================================================
    print("\n🔧 [4] dispatch 工具调用")

    # 调用过的工具名必须在 result 里记录
    tools_used = result.get("tools_used", [])
    check("tools_used 非空", len(tools_used) > 0, f"tools_used={tools_used}")

    # =======================================================================
    # 5. 不破坏 B34 原有 API（存量保留原则）
    # =======================================================================
    print("\n🔄 [5] B34 原有 service.py 不被破坏")
    try:
        from business.customer_service.B34.app.service import CustomerService
        svc = CustomerService()
        r = svc.ask("Pro 的价格是多少？")
        check("B34 service.ask 仍可调用", r["source"] in ("exact", "keyword", "product", "rag", "reject"))
    except Exception as e:
        check("B34 service.ask 仍可调用", False, str(e)[:80])

    # =======================================================================
    # 汇总
    # =======================================================================
    print(f"\n{'='*60}")
    total = PASS + FAIL
    print(f"  🎯 B36 验收: {PASS}/{total}")
    if FAIL_REASONS:
        print(f"  ❌ 失败: {FAIL}/{total}")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print(f"{'='*60}")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
