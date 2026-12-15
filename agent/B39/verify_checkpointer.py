#!/usr/bin/env python3
"""
agent/B39/verify_checkpointer.py — B39 Checkpointer 会话持久化验收
====================================================================
类别：unit_logic + e2e_business（02_spec.md §9.1）
02_spec.md §12.2：thread_id 隔离会话；verify 断言同 thread_id 跨轮次有连续记忆 + 跨 thread 不污染
02_spec.md §9.4：跨进程验证允许分两步（verify 内部做同进程多轮 + 打印重启操作指引）
"声明即实现"（AGENTS.md PostToolUse Q-H3）：
  - 声明了 thread_id 隔离 → verify 必有跨 thread_id 污染断言
  - 声明了重启可恢复 → verify 必有 sqlite 文件落盘 + 重启指引
  - 声明了 context_builder 集成 → verify 必有 segments 字段

运行：uv run python agent/B39/verify_checkpointer.py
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
    print(f"  💾 B39 Checkpointer 会话持久化验收")
    print(f"{'='*60}\n")

    # =======================================================================
    # 0. import 连通性
    # =======================================================================
    print("🔗 [0] import 连通性")
    try:
        from agent.B36.agent_loop import CustomerAgentLoop  # noqa: F401
        from langgraph.checkpoint.sqlite import SqliteSaver  # noqa: F401
        check("CustomerAgentLoop + SqliteSaver import", True)
    except Exception as e:
        check("CustomerAgentLoop + SqliteSaver import", False, str(e)[:80])
        print("\n  ⚠️  agent_loop.py 还没改 → 红测结束")
        return 1

    # =======================================================================
    # 1. thread_id 隔离（同 thread_id 多轮 → memory 累计）
    # =======================================================================
    print("\n🧠 [1] thread_id 同会话多轮记忆")
    from agent.B36.agent_loop import CustomerAgentLoop

    import tempfile, os
    tmpdir = Path(tempfile.mkdtemp())
    db_path = tmpdir / "sessions.sqlite"

    # CustomerAgentLoop 接受 thread_id + db_path（B39 新增参数）
    loop = CustomerAgentLoop(checkpointer_db=str(db_path))

    # 第一轮：产品询价
    r1 = loop.invoke("Pro 的价格是多少？", thread_id="thr_001", verbose=False)
    check("第 1 轮 invoke 返回 dict", isinstance(r1, dict))
    check("第 1 轮有 answer", bool(r1.get("answer")))

    # 第二轮：追问（必须带 thread_id="thr_001"）
    r2 = loop.invoke("那 Lite 呢？", thread_id="thr_001", verbose=False)
    check("第 2 轮 invoke 正常", isinstance(r2, dict))
    check("第 2 轮有 answer", bool(r2.get("answer")))

    # 第三轮：再追问
    r3 = loop.invoke("两个对比一下", thread_id="thr_001", verbose=False)
    check("第 3 轮 invoke 正常", isinstance(r3, dict))

    # history 必须累计了 3 轮（B39 新增 history 字段）
    h = r3.get("history", [])
    check("history 有 3 轮", len(h) >= 3, f"实际 history 长度: {len(h)}")

    # =======================================================================
    # 2. 跨 thread_id 隔离（互不污染）
    # =======================================================================
    print("\n🔒 [2] 跨 thread_id 隔离")

    # 不同 thread_id = 独立会话
    r_other = loop.invoke("Lite 多少钱？", thread_id="thr_002", verbose=False)
    h_other = r_other.get("history", [])
    # thr_002 只有 1 轮（user + ai = 2 条），不能 ≥ 6（thr_001 有 3 轮 = 6 条）
    check("thr_002 history 不被 thr_001 污染",
          len(h_other) <= 2,
          f"thr_002 history 长度: {len(h_other)} (应该 ≤2，一轮 user+ai)")

    # =======================================================================
    # 3. SqliteSaver 持久化 → 有 .sqlite 文件
    # =======================================================================
    print("\n💿 [3] SqliteSaver 持久化落盘")
    check("sqlite 文件创建", db_path.exists(), f"路径: {db_path}")
    check("sqlite 文件大小 > 0", db_path.stat().st_size > 0,
          f"size={db_path.stat().st_size if db_path.exists() else 0}")

    # =======================================================================
    # 4. 重启后恢复（02_spec.md §9.4：跨进程分步验证）
    # =======================================================================
    print("\n🔄 [4] 重启可恢复（同进程重建 loop 模拟重启）")

    # 模拟重启：新建 CustomerAgentLoop（用同一个 sqlite 文件）
    loop2 = CustomerAgentLoop(checkpointer_db=str(db_path))
    r_restart = loop2.invoke("那保修政策呢？", thread_id="thr_001", verbose=False)
    h_restart = r_restart.get("history", [])
    # 重启后 history 应该是 3（之前的）+ 1（本次）= 4
    check("重启后 history 连续（≥4 轮）",
          len(h_restart) >= 4,
          f"重启后 history 长度: {len(h_restart)} (应该 ≥4)")

    # =======================================================================
    # 5. B38 context_builder 集成（每轮 segments 记录）
    # =======================================================================
    print("\n✂️  [5] context_builder 集成（每轮有 segments）")
    segments = r1.get("context_segments", [])
    if segments:
        sources = [s.get("source") for s in segments]
        expected = ["system", "memory", "rag_context", "tool_result", "current_turn"]
        check("segments 五段顺序正确", sources == expected,
              f"实际: {sources}")
    else:
        check("每轮返回 context_segments", False, "segments 为空 → context_builder 未集成")

    # =======================================================================
    # 6. MemorySaver 降级（无 SQLite 依赖时用内存）
    # =======================================================================
    print("\n📦 [6] MemorySaver 降级（双模）")
    loop_mem = CustomerAgentLoop(checkpointer_db=":memory:")
    r_mem = loop_mem.invoke("你好", thread_id="thr_mem", verbose=False)
    check(":memory: 降级正常工作", isinstance(r_mem, dict) and r_mem.get("answer"))

    # =======================================================================
    # 7. 跨进程操作指引（02_spec.md §9.4）
    # =======================================================================
    print("\n📝 [7] 跨进程重启指引（给 CI / 手动验证用）")
    print("  操作步骤：")
    print(f"    1. uv run python agent/B39/verify_checkpointer.py")
    print(f"       → 会创建 sqlite 文件: {db_path}")
    print(f"    2. 杀掉进程 → 重新跑（同 sqlite 路径）")
    print(f"       → 验证 thread_id='thr_001' 的 history 仍连续")
    check("跨进程指引已打印", True)

    # =======================================================================
    # 汇总
    # =======================================================================
    print(f"\n{'='*60}")
    total = PASS + FAIL
    print(f"  🎯 B39 验收: {PASS}/{total}")
    if FAIL_REASONS:
        print(f"  ❌ 失败: {FAIL}/{total}")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print(f"{'='*60}")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
