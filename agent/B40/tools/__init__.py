"""
agent/B40/tools/__init__.py — 写类工具注册（DRY_RUN_CONFIRM）
============================================================
简历锚点 v2："写类先 dry-run 输出变更预览再人工确认"
02_spec.md §12.3：写类必须有 idempotency_key；DRY_RUN_CONFIRM 首次返回 preview

写类工具：
  update_order_address — 修改订单地址（DRY_RUN_CONFIRM）
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict
import hashlib

ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.dispatch import dispatch  # noqa: E402
from core.permission import PermissionTier  # noqa: E402


# ===========================================================================
# 写类 handler（dry-run 预览 + 真正执行）
# ===========================================================================
def update_order_address_handler(order_id: str = "", new_address: str = "") -> Dict[str, Any]:
    """真正执行：修改订单地址（写类操作，必须 confirm 后才能到这里）。

    实际场景：更新 DB。此处 mock 返回。
    """
    return {
        "ok": True,
        "order_id": order_id,
        "new_address": new_address,
        "action": "order_address_updated",
    }


# ===========================================================================
# 注册入口（七字段 schema + DRY_RUN_CONFIRM）
# ===========================================================================
def register_write_tools() -> None:
    """注册写类工具（权限三层模型第二层：DRY_RUN_CONFIRM）。"""
    dispatch.register(
        name="update_order_address",
        handler=update_order_address_handler,
        intent_match=lambda q: any(t in q.lower()
                                   for t in ["改地址", "换地址", "修改地址", "更新地址", "地址错了"]),
        permission_tier=PermissionTier.DRY_RUN_CONFIRM,
        timeout_sec=30,           # 写类超时上限 30s（工具自声明）
        idempotency_key="update_addr_{order_id}_{new_address}",  # 写类必填（02_spec.md §10）
        circuit_breaker={"fail_threshold": 3, "open_sec": 60},
        retry_policy={"max_retries": 2, "backoff": 0.5},
        cost_guard={"token_budget_per_trajectory": 20000},
        trace_fields=["tool_name", "args", "result", "latency_ms", "permission_tier"],
    )
