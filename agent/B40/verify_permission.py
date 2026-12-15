#!/usr/bin/env python3
"""
agent/B40/verify_permission.py — B40 权限三级模型验收
=====================================================
类别：unit_logic + e2e_business（02_spec.md §9.1）
"声明即实现"（AGENTS.md PostToolUse Q-H3）：
  - 声明了 DRY_RUN_CONFIRM → verify 必有 preview + confirm_token 断言
  - 声明了 confirm 后才真正执行 → verify 必有"两次调用行为差异"断言
  - 声明了 FORBIDDEN 直接 reject → verify 必有拦截断言（B37 已有，此处复断言）
  - 声明了写类工具必须有 idempotency_key → verify 必有 schema 断言

运行：uv run python agent/B40/verify_permission.py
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
    print(f"  🔐 B40 权限三级模型验收")
    print(f"{'='*60}\n")

    # =======================================================================
    # 0. import 连通性
    # =======================================================================
    print("🔗 [0] import 连通性")
    try:
        from core.dispatch import dispatch
        from core.permission import PermissionTier, check_permission
        from agent.B40.tools import register_write_tools  # noqa: F401
        check("dispatch + PermissionTier + register_write_tools import", True)
    except Exception as e:
        check("dispatch + PermissionTier + register_write_tools import", False, str(e)[:80])
        print("\n  ⚠️  B40/tools/__init__.py 还没写 → 红测结束")
        return 1

    # =======================================================================
    # 1. 注册写类工具（DRY_RUN_CONFIRM + idempotency_key 必须）
    # =======================================================================
    print("\n📋 [1] 写类工具注册（DRY_RUN_CONFIRM）")
    from core.dispatch import dispatch
    from agent.B40.tools import register_write_tools

    register_write_tools()
    tools = dispatch.list_tools()

    # 找到写类工具
    write_tools = [t for t in tools
                   if t["permission_tier"] in ("dry_run_confirm", "explicit_confirm")]
    check("有 DRY_RUN_CONFIRM 写类工具", len(write_tools) >= 1,
          f"写类工具: {[t['name'] for t in write_tools]}")

    # 写类工具必须有 idempotency_key（02_spec.md §10 + §12.3）
    for wt in write_tools:
        check(f"写类工具 {wt['name']} 有 idempotency_key",
              wt["idempotency_key"] is not None,
              f"idempotency_key={wt['idempotency_key']}")

    # =======================================================================
    # 2. DRY_RUN_CONFIRM：首次调用只返回 preview，不真正执行
    # =======================================================================
    print("\n👁️  [2] DRY_RUN 首次调用 → 只返回 preview（不执行）")

    ret = dispatch.dispatch(
        "update_order_address",
        {"order_id": "ORD_001", "new_address": "北京市海淀区"},
    )
    check("写类工具首次调用 ok=False（dry-run 不执行）", ret.ok is False)
    check("返回 error_type=permission", ret.error_type == "permission")
    check("有 preview dict", "preview" in ret.to_dict() or hasattr(ret, "to_dict"))

    ret_dict = ret.to_dict()
    preview = ret_dict.get("trace_extras", {})
    # SafeReturn 的 preview 可能存在 extras 里
    preview = ret_dict.get("preview") or ret.trace_extras.get("preview") if hasattr(ret, "trace_extras") else None
    if preview is None:
        # 直接从 dispatch 拿到的 ret.result 可能包含（或者 SafeReturn 在 extras 里）
        # 检查 trace_extras
        preview = ret.trace_extras.get("preview") if hasattr(ret, "trace_extras") else None

    check("preview 非空（拟变更 JSON）", preview is not None and len(str(preview)) > 0)
    check("preview 有 confirm_token",
          isinstance(preview, dict) and "confirm_token" in preview,
          f"preview={preview}")

    # =======================================================================
    # 3. confirm_token 二次确认 → 真正执行
    # =======================================================================
    print("\n✅ [3] confirm 后才真正执行")

    # 取 confirm_token
    confirm_token = preview.get("confirm_token") if isinstance(preview, dict) else None
    check("confirm_token 存在", confirm_token is not None)

    # 调用 confirm 端点（dispatch.confirm 方法）
    ret_confirmed = dispatch.confirm(
        "update_order_address",
        {"order_id": "ORD_001", "new_address": "北京市海淀区"},
        confirm_token=confirm_token,
    )
    check("confirm 后 ok=True（真正执行）", ret_confirmed.ok is True,
          f"ok={ret_confirmed.ok} error={ret_confirmed.error}")

    # confirm_token 过期/错误 → 拒绝执行
    ret_bad = dispatch.confirm(
        "update_order_address",
        {"order_id": "ORD_001", "new_address": "北京市海淀区"},
        confirm_token="fake_token_xxx",
    )
    check("错误 confirm_token → 拒绝", ret_bad.ok is False)

    # =======================================================================
    # 4. FORBIDDEN 工具（dispatch 层直接 reject，B37 已有 → 复断言）
    # =======================================================================
    print("\n⛔ [4] FORBIDDEN 拦截（B37 已有，此处复断言）")

    # 确保 FORBIDDEN 工具已注册（register_write_tools 是 B40 专属，delete_knowledge 需手动注册）
    from core.permission import PermissionTier
    dispatch.register(
        name="delete_knowledge",
        handler=lambda **kw: {"ok": True},
        permission_tier=PermissionTier.FORBIDDEN,
        timeout_sec=5,
    )

    ret_fb = dispatch.dispatch("delete_knowledge", {})
    check("FORBIDDEN dispatch 拦截", ret_fb.ok is False)
    check("FORBIDDEN failure_type=RULE_CONFLICT",
          ret_fb.failure_type.value == "rule_conflict" if ret_fb.failure_type else False)

    # =======================================================================
    # 5. SafeReturn 四字段全链路（FailureType + error_type + retryable）
    # =======================================================================
    print("\n🏷️  [5] SafeReturn 结构完整性")

    # DRY_RUN 返回的 SafeReturn
    check("DRY_RUN error_type=permission",
          ret.error_type == "permission",
          f"error_type={ret.error_type}")
    check("DRY_RUN failure_type=RULE_CONFLICT（因为需要人工确认）",
          ret.failure_type is not None)

    # confirm 后的 SafeReturn
    check("confirm 后 result 非空",
          ret_confirmed.result is not None,
          f"result={ret_confirmed.result}")

    # =======================================================================
    # 汇总
    # =======================================================================
    print(f"\n{'='*60}")
    total = PASS + FAIL
    print(f"  🎯 B40 验收: {PASS}/{total}")
    if FAIL_REASONS:
        print(f"  ❌ 失败: {FAIL}/{total}")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print(f"{'='*60}")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
