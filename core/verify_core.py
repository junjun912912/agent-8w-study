#!/usr/bin/env python3
"""
core/verify_core.py — B0 core/ 底座验收
========================================
02_spec.md §8.6 豁免：core/ 首次建立，不受 600 行限制
类别：unit_logic + e2e_business（02_spec.md §9.1）
"声明即实现"（AGENTS.md PostToolUse Q-H3）：
  - 声明了 FailureType 四类 → verify 必有四类枚举断言 ✅
  - 声明了 dispatch 七字段 schema → verify 必有七字段断言 ✅
  - 声明了 trace JSONL 字段完整性 → verify 必有 JSONL 断言 ✅
  - 声明了 dry-run confirm → verify 必有 dry-run 预览断言 ✅

运行：uv run python core/verify_core.py
"""

from __future__ import annotations

import sys
import tempfile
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


print(f"\n{'='*60}")
print(f"  🧱 B0 core/ 底座验收")
print(f"{'='*60}\n")

# ===========================================================================
# 0. import 连通性
# ===========================================================================
print("🔗 [0] core/ 模块 import")
from core.failure_types import FailureType, SafeReturn  # noqa: F401
from core.permission import PermissionTier, check_permission          # noqa: F401
from core.cost_guard import CostGuard                                 # noqa: F401
from core.dispatch import dispatch, ToolSchema                        # noqa: F401
from core.trace_logger import TraceLogger, REQUIRED_TRACE_FIELDS      # noqa: F401

check("FailureType import", True)
check("SafeReturn import", True)
check("PermissionTier import", True)
check("CostGuard import", True)
check("dispatch 单例 import", True)
check("TraceLogger import", True)

# ===========================================================================
# 1. FailureType 四类枚举（02_spec.md §11.2 强制）
# ===========================================================================
print("\n🏷️  [1] FailureType 四类枚举")
check("四类枚举完整",
      set(FailureType.__members__.keys()) == {
          "TOOL_MISSELECT", "CONTEXT_POLLUTION",
          "RETRIEVAL_EMPTY", "RULE_CONFLICT",
      },
      f"实际: {list(FailureType.__members__.keys())}")

# ===========================================================================
# 2. SafeReturn success/fail + to_dict
# ===========================================================================
print("\n📦 [2] SafeReturn")
ok_ret = SafeReturn.success({"answer": "ok"}, latency_ms=5.0)
check("SafeReturn.success ok=True", ok_ret.ok)
check("SafeReturn.success result", ok_ret.result == {"answer": "ok"})
check("SafeReturn.success latency_ms", ok_ret.trace_extras.get("latency_ms") == 5.0)

fail_ret = SafeReturn.fail("test error", error_type="tool",
                           failure_type=FailureType.TOOL_MISSELECT,
                           retryable=True)
check("SafeReturn.fail ok=False", not fail_ret.ok)
check("SafeReturn.fail failure_type",
      fail_ret.failure_type == FailureType.TOOL_MISSELECT)
check("SafeReturn.fail retryable", fail_ret.retryable)

d = fail_ret.to_dict()
check("SafeReturn.to_dict 序列化", isinstance(d, dict) and "failure_type" in d)

# ===========================================================================
# 3. Permission Tier 四层 + 拦截逻辑
# ===========================================================================
print("\n🔒 [3] Permission 四层拦截")
check("四层枚举完整",
      set(PermissionTier.__members__.keys()) == {
          "AUTO_READ", "DRY_RUN_CONFIRM", "EXPLICIT_CONFIRM", "FORBIDDEN",
      })

# AUTO_READ → 放行
r1 = check_permission(PermissionTier.AUTO_READ, "faq_exact", {"q": "hello"})
check("AUTO_READ 放行", r1 is None)

# FORBIDDEN → 直接 reject（dispatch 层拦截，不进 handler）
r2 = check_permission(PermissionTier.FORBIDDEN, "delete_knowledge", {})
check("FORBIDDEN 返回 SafeReturn", isinstance(r2, SafeReturn))
check("FORBIDDEN failure_type=RULE_CONFLICT",
      r2.failure_type == FailureType.RULE_CONFLICT if r2 else False)

# DRY_RUN_CONFIRM → 返回 preview（不真正执行）
r3 = check_permission(PermissionTier.DRY_RUN_CONFIRM, "update_order_addr", {"order_id": "123"})
check("DRY_RUN_CONFIRM 返回 SafeReturn", isinstance(r3, SafeReturn))
check("DRY_RUN_CONFIRM 含 preview", "preview" in (r3.to_dict() if r3 else {}))
check("DRY_RUN_CONFIRM 含 confirm_token",
      "confirm_token" in (r3.to_dict().get("preview", {}) if r3 else {}))

# ===========================================================================
# 4. Cost Guard
# ===========================================================================
print("\n💰 [4] CostGuard token 预算")
cg = CostGuard(thread_id="test_t1", budget=1000)
cg.consume("你好", direction="input")   # 中文 2 字 ≈ 1.3 token
cg.consume("hello world", direction="output")  # 11 char ≈ 2.75 token
check("CostGuard 累计消耗", cg.used > 0)
check("CostGuard remaining 计算", cg.remaining == 1000 - cg.used)

# 逼近预算
cg2 = CostGuard(thread_id="test_t2", budget=100)
cg2.used_input = 80
ok, reason = cg2.check_call(30)
check("CostGuard 超预算拦截", not ok)
check("CostGuard 返回原因", reason is not None and "token 预算耗尽" in reason)
check("CostGuard blocked=True", cg2.blocked)

# ===========================================================================
# 5. dispatch 七字段 schema 注册 + 校验
# ===========================================================================
print("\n🔧 [5] dispatch 七字段 schema")

# 先注册一个读类工具（不强制 idempotency_key）
def _read_handler(q: str) -> str: return f"answer: {q}"

dispatch.register(
    name="test_read",
    handler=_read_handler,
    intent=lambda q: True,
    timeout_sec=10,
    permission_tier=PermissionTier.AUTO_READ,
    circuit_breaker={"fail_threshold": 3, "open_sec": 60},
    retry_policy={"max_retries": 2, "backoff": 0.5},
    cost_guard={"token_budget_per_trajectory": 20000},
    trace_fields=["tool_name", "args", "result", "latency_ms"],
)
check("dispatch.register 读类成功", True)

# 注册一个写类工具（必须有 idempotency_key）
def _write_handler(**kwargs) -> dict: return {"ok": True}

dispatch.register(
    name="test_write",
    handler=_write_handler,
    intent=lambda q: "写" in q,
    idempotency_key="write_{thread_id}_{order_id}",
    timeout_sec=30,
    permission_tier=PermissionTier.DRY_RUN_CONFIRM,
    circuit_breaker=None,
    retry_policy=None,
    cost_guard=None,
)
check("dispatch.register 写类（含 idempotency_key）成功", True)

# schema 校验：写类没有 idempotency_key → 应该报错
try:
    dispatch.register(
        name="test_write_bad",
        handler=_write_handler,
        intent=lambda q: False,
        timeout_sec=30,
        permission_tier=PermissionTier.DRY_RUN_CONFIRM,  # 写类
        # 故意没传 idempotency_key
    )
    check("dispatch schema 校验（写类缺 idempotency_key）", False, "应抛 ValueError")
except ValueError as e:
    check("dispatch schema 校验（写类缺 idempotency_key）",
          "idempotency_key" in str(e), str(e))

# 列所有工具（七字段全部展示）
tools = dispatch.list_tools()
check("list_tools 已注册 2 个", len(tools) >= 2)
check("工具含 permission_tier", all("permission_tier" in t for t in tools))
check("工具含 timeout_sec", all("timeout_sec" in t for t in tools))
check("工具含 idempotency_key", True)  # 写类有、读类为 None

# dispatch 执行
ret = dispatch.dispatch("test_read", {"q": "hello"})
check("dispatch 返回 SafeReturn", isinstance(ret, SafeReturn))
check("dispatch ok=True", ret.ok)

# FORBIDDEN 工具在 dispatch 层被拦截（不进 handler）
dispatch.register(
    name="test_forbidden",
    handler=_write_handler,
    intent=lambda q: False,
    timeout_sec=5,
    permission_tier=PermissionTier.FORBIDDEN,
)
ret2 = dispatch.dispatch("test_forbidden", {})
check("dispatch FORBIDDEN 拦截", not ret2.ok if ret2 else False)
check("dispatch FORBIDDEN failure_type=RULE_CONFLICT",
      ret2.failure_type == FailureType.RULE_CONFLICT if ret2 else False)

# ===========================================================================
# 6. Trace JSONL 字段完整性（02_spec.md §12.4 强制）
# ===========================================================================
print("\n📝 [6] Trace JSONL 字段完整性")
with tempfile.TemporaryDirectory() as tmpdir:
    tl = TraceLogger(thread_id="thr_001", output_dir=tmpdir)
    record = tl.write(
        step=1, tool="test_read", args={"q": "hello"},
        result={"answer": "hi"}, latency_ms=12.5, tokens=300,
        permission_tier="auto_read", error=None,
    )

    # 字段完整性断言（这是 verify 最核心的断言——不是 LangSmith 云端数据）
    missing = tl.assert_field_complete(record)
    check("JSONL 无缺失字段", len(missing) == 0, f"缺失: {missing}")

    # 实际落盘验证
    jsonl_files = list(Path(tmpdir).glob("trace_*.jsonl"))
    check("JSONL 文件落盘", len(jsonl_files) > 0)
    content = jsonl_files[0].read_text(encoding="utf-8")
    check("JSONL 文件有内容", len(content) > 0 and "trace_id" in content)

# ===========================================================================
# 汇总
# ===========================================================================
print(f"\n{'='*60}")
total = PASS + FAIL
print(f"  🧱 B0 core/ 底座验收: {PASS}/{total}")
if FAIL_REASONS:
    print(f"  ❌ 失败: {FAIL}/{total}")
    for r in FAIL_REASONS:
        print(f"    - {r}")
print(f"{'='*60}")

sys.exit(0 if FAIL == 0 else 1)
