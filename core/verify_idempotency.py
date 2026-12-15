#!/usr/bin/env python3
"""
core/verify_idempotency.py — B42 幂等键验收
============================================
类别：unit_logic + e2e_business（02_spec.md §9.1）
"声明即实现"（AGENTS.md PostToolUse Q-H3）：
  - 声明了幂等键哈希 → verify 必有相同 key 重放断言
  - 声明了重放不重复写入 → verify 必有"只执行 1 次"断言

运行：uv run python core/verify_idempotency.py
"""

from __future__ import annotations

import sys
import tempfile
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
    print(f"  🔑 B42 幂等键验收")
    print(f"{'='*60}\n")

    # =======================================================================
    # 0. import 连通性
    # =======================================================================
    print("🔗 [0] import 连通性")
    try:
        from core.idempotency import IdempotencyStore, idempotency_key  # noqa: F401
        check("IdempotencyStore import", True)
    except Exception as e:
        check("IdempotencyStore import", False, str(e)[:80])
        print("\n  ⚠️  idempotency.py 还没写 → 红测结束")
        return 1

    # =======================================================================
    # 1. 幂等键生成（thread_id + intent + args → sha256）
    # =======================================================================
    print("\n🔐 [1] 幂等键生成")
    from core.idempotency import idempotency_key

    key1 = idempotency_key("thread_001", "update_order", {"order_id": "ORD_001", "addr": "A"})
    key2 = idempotency_key("thread_001", "update_order", {"order_id": "ORD_001", "addr": "A"})
    key3 = idempotency_key("thread_002", "update_order", {"order_id": "ORD_001", "addr": "A"})
    key4 = idempotency_key("thread_001", "update_order", {"order_id": "ORD_999", "addr": "A"})

    check("相同 thread+intent+args → 相同 key", key1 == key2)
    check("不同 thread → 不同 key", key1 != key3)
    check("不同 args → 不同 key", key1 != key4)
    check("key 非空且长度合理 (>20)", len(key1) > 20, f"key1={key1}")

    # =======================================================================
    # 2. IdempotencyStore：首次执行 + 重放返回上次结果
    # =======================================================================
    print("\n💾 [2] Store 重放不重复执行")
    from core.idempotency import IdempotencyStore

    tmpdir = tempfile.mkdtemp()
    store = IdempotencyStore(db_path=f"{tmpdir}/idem.sqlite", ttl_sec=3600)

    call_count = [0]

    def write_handler(**kwargs):
        call_count[0] += 1
        return {"written": True, "kwargs": kwargs}

    # 第 1 次：真正执行
    k = idempotency_key("thr_1", "update_order", {"order_id": "ORD_001"})
    r1 = store.execute_once(k, write_handler, order_id="ORD_001")
    check("第 1 次返回 handler 结果", r1["written"] is True)
    check("第 1 次 call_count = 1", call_count[0] == 1)

    # 第 2 次（相同 key + args）：重放，不重复写入
    r2 = store.execute_once(k, write_handler, order_id="ORD_001")
    check("第 2 次返回相同结果（重放）", r2["written"] is True)
    check("重放不重复执行：call_count 仍 = 1", call_count[0] == 1)

    # 第 3 次（相同 key + args）：还是重放
    r3 = store.execute_once(k, write_handler, order_id="ORD_001")
    check("第 3 次重放", call_count[0] == 1)

    # =======================================================================
    # 3. 不同 key → 不同执行
    # =======================================================================
    print("\n🆕 [3] 不同 key → 独立执行")
    k2 = idempotency_key("thr_1", "update_order", {"order_id": "ORD_002"})
    r4 = store.execute_once(k2, write_handler, order_id="ORD_002")
    check("不同 key 触发新执行", call_count[0] == 2)
    check("新执行 kwargs 正确", r4["kwargs"] == {"order_id": "ORD_002"})

    # =======================================================================
    # 4. SQLite 文件落盘 + TTL 过期清理
    # =======================================================================
    print("\n🗄️  [4] SQLite 持久化")
    db_file = Path(f"{tmpdir}/idem.sqlite")
    check("sqlite 文件创建", db_file.exists())

    # TTL 过期（TTL=0.01s → 10ms）
    store_short = IdempotencyStore(db_path=f"{tmpdir}/short.sqlite", ttl_sec=0.01)
    k3 = idempotency_key("thr_1", "x", {"a": 1})
    store_short.execute_once(k3, lambda **kw: {"v": 1})
    check("TTL 内 has() = True", store_short.has(k3))
    time.sleep(0.02)
    check("TTL 过期 has() = False", not store_short.has(k3))

    # =======================================================================
    # 汇总
    # =======================================================================
    print(f"\n{'='*60}")
    total = PASS + FAIL
    print(f"  🎯 B42 验收: {PASS}/{total}")
    if FAIL_REASONS:
        print(f"  ❌ 失败: {FAIL}/{total}")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print(f"{'='*60}")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
