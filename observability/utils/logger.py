"""
observability/utils/logger.py — 统一日志封装（loguru）
========================================
功能：
    - 统一日志格式，携带 trace_id / module / level / time
    - 支持 INFO / DEBUG / WARNING / ERROR / CRITICAL
    - 自动写入 console + 可选文件
遵循：02_spec.md 第 2 节 — 日志统一使用 loguru，携带 trace_id
"""

from __future__ import annotations

import sys
from typing import Optional

from loguru import logger as _loguru_logger


# ---------------------------------------------------------------------------
# 全局默认日志格式
# ---------------------------------------------------------------------------
_DEFAULT_FORMAT = (
    "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
    "<level>{level: <8}</level> | "
    "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
    "<level>[trace_id={extra[trace_id]}]</level> | "
    "<level>{message}</level>"
)


def _configure_default_handler() -> None:
    """初始化 loguru：清空默认 handler，添加带 trace_id 的 console handler。"""
    _loguru_logger.remove()
    _loguru_logger.add(
        sys.stderr,
        level="INFO",
        format=_DEFAULT_FORMAT,
        colorize=True,
        backtrace=True,
        diagnose=True,
    )
    # 默认 trace_id = "-"，调用方可通过 logger.bind(trace_id="xxx") 覆盖
    _loguru_logger.configure(extra={"trace_id": "-"})


# 模块加载时一次性初始化
_configure_default_handler()


def get_logger(module_name: str = "root", trace_id: Optional[str] = None):
    """获取绑定 trace_id 的 logger 实例。

    Args:
        module_name: 调用模块名称，用于日志里快速定位
        trace_id:   请求级 trace_id，跨模块串联同一次请求的日志

    Returns:
        绑定了 trace_id 的 loguru logger 实例
    """
    if trace_id:
        return _loguru_logger.bind(module=module_name, trace_id=trace_id)
    return _loguru_logger.bind(module=module_name, trace_id="-")


def add_file_handler(file_path: str, level: str = "INFO") -> None:
    """额外添加文件输出 handler（可选）。

    Args:
        file_path: 日志文件路径
        level:     写入文件的最低级别
    """
    _loguru_logger.add(
        file_path,
        level=level,
        format=_DEFAULT_FORMAT,
        rotation="10 MB",
        retention="7 days",
        encoding="utf-8",
    )
