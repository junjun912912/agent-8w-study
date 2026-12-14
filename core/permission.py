"""
core/permission.py — 权限四层分层
================================
对应简历锚点 v2："权限边界：读类自动执行；写类先 dry-run 输出变更预览再人工确认；系统级与不可逆操作直接拒绝"
02_spec.md §12.3 四层枚举：auto_read / dry_run_confirm / explicit_confirm / forbidden
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from .failure_types import FailureType, SafeReturn


class PermissionTier(str, Enum):
    """权限四层（02_spec.md §12.3，禁止自由扩展）。"""
    AUTO_READ = "auto_read"           # 自动执行：读类工具
    DRY_RUN_CONFIRM = "dry_run_confirm"  # dry-run 预览 + confirm：写类工具
    EXPLICIT_CONFIRM = "explicit_confirm" # 显式确认：敏感写操作
    FORBIDDEN = "forbidden"          # 直接拒绝：系统级 / 不可逆


def check_permission(tier: PermissionTier, tool_name: str, args: dict) -> Optional[SafeReturn]:
    """dispatch 层权限拦截器（02_spec.md §12.3：forbidden 在 dispatch 层直接 reject）。

    Returns:
        - None：放行（继续执行 handler）
        - SafeReturn：拦截（dispatch 直接返回此结果，不进入 handler）
    """
    if tier == PermissionTier.FORBIDDEN:
        return SafeReturn.fail(
            error=f"工具 {tool_name} 权限 forbidden",
            error_type="permission",
            failure_type=FailureType.RULE_CONFLICT,
            user_message=f"⚠️ 操作被禁止：{tool_name} 属于系统级不可逆操作，无法执行。",
        )

    if tier == PermissionTier.DRY_RUN_CONFIRM:
        # dry-run 预览：返回拟变更 JSON，由上层决定是否 confirm
        preview = _make_dry_run_preview(tool_name, args)
        return SafeReturn.fail(
            error=f"工具 {tool_name} 需要 dry-run confirm",
            error_type="permission",
            failure_type=FailureType.RULE_CONFLICT,
            user_message="📋 以下是拟执行的变更预览，请确认后再执行：",
            preview=preview,
            needs_confirm=True,
        )

    if tier == PermissionTier.EXPLICIT_CONFIRM:
        # 显式确认：更严格，必须显式传 confirm_token
        return SafeReturn.fail(
            error=f"工具 {tool_name} 需要 explicit confirm",
            error_type="permission",
            failure_type=FailureType.RULE_CONFLICT,
            user_message="🔒 此操作需要显式确认，请提供 confirm_token。",
            needs_confirm=True,
        )

    # AUTO_READ：放行
    return None


def _make_dry_run_preview(tool_name: str, args: dict) -> dict:
    """根据工具类型生成 dry-run 预览（mock 实现，B36-B40 再细化）。"""
    return {
        "tool": tool_name,
        "args_received": args,
        "planned_action": f"执行 {tool_name}，预计影响 1 条记录",
        "confirm_token": f"confirm_{tool_name}_{abs(hash(str(args))) % 1000000:06d}",
    }


def tier_from_string(s: str) -> PermissionTier:
    """把注册 schema 的字符串转成 PermissionTier 枚举。"""
    try:
        return PermissionTier(s)
    except ValueError:
        return PermissionTier.FORBIDDEN
