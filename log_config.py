"""
log_config.py — Task B30 JSON 日志配置
========================================
交付物（backlog B30）：
    full_stack_compose.yml + log_config.py

设计：
    loguru 封装 Week01~Week05 所有模块的日志输出：
    1. 控制台：彩色人类可读格式
    2. JSON 文件：结构化日志（compose docker logs 直接看）
    3. 自动轮转（10MB × 5 份）
    4. 统一 trace_id（Correlation ID，LangSmith trace 也能关联）

用法：在 main.py / async_rag_api.py 顶部 import 一下即初始化：
    import log_config  # side-effect: 配置全局 loguru
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from loguru import logger


# ===========================================================================
# Step 1：JSON 序列化 formatter
# ===========================================================================
def _serialize(record: Dict[str, Any]) -> str:
    """把 loguru record 序列化成单行 JSON（Splunk / Loki / ELK 友好）。"""
    # 提取核心字段
    log_entry = {
        "timestamp": record["time"].isoformat(),
        "level": record["level"].name,
        "module": record["name"],
        "function": record["function"],
        "line": record["line"],
        "message": record["message"],
    }

    # 额外字段（extra / trace_id 等）
    extra = record.get("extra", {})
    if extra:
        log_entry.update({k: str(v) for k, v in extra.items()})

    # 异常
    if record.get("exception"):
        log_entry["exception"] = {
            "type": record["exception"].type.__name__,
            "value": record["exception"].value.args[0] if record["exception"].value else "",
        }

    return json.dumps(log_entry, ensure_ascii=False, default=str)


def json_serializer(record: "Record") -> str:  # type: ignore[name-defined]
    """loguru format 函数（返回 JSON 字符串 + 换行）。"""
    return _serialize(record) + "\n"


# ===========================================================================
# Step 2：初始化配置（import 即生效，side-effect）
# ===========================================================================
def setup_logging(json_file: Optional[str] = None, console_level: str = "INFO") -> None:
    """初始化 loguru。

    Args:
        json_file: JSON 日志文件路径（默认 project_root/logs/agent8w.jsonl）
        console_level: 控制台日志级别（DEBUG/INFO/WARNING/ERROR）
    """
    # 先清默认 handler（避免重复输出）
    logger.remove()

    # --- 控制台（人类可读）---
    logger.add(
        sys.stderr,
        level=console_level,
        colorize=True,
        format=(
            "<green>{time:HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
            "<level>{message}</level>"
        ),
        backtrace=True,
        diagnose=True,
    )

    # --- JSON 文件（结构化）---
    if json_file is None:
        root = Path(__file__).resolve().parent
        logs_dir = root / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        json_file = str(logs_dir / "agent8w.jsonl")

    logger.add(
        json_file,
        level="DEBUG",  # JSON 文件全量记录
        serialize=True,  # 用 loguru 内置 serialize=True
        rotation="10 MB",  # 单文件 10MB 轮转
        retention="5 days",
        compression="zip",
        enqueue=True,  # 线程安全
        backtrace=True,
        diagnose=True,
    )


# ===========================================================================
# Step 3：便捷 API
# ===========================================================================
def get_logger(module: str) -> "Logger":  # type: ignore[name-defined]
    """获取带 module 上下文的 logger（可选）。"""
    return logger.bind(module=module)


# ===========================================================================
# Step 4：默认初始化（import 即生效）
# ===========================================================================
# 只有当不是被 pytest / verify 脚本导入时才自动初始化
# （避免测试污染日志）
if not any(
    p in sys.argv[0] for p in ["pytest", "verify_", "-c", "inspect"]
):
    setup_logging()
    logger.info("log_config 初始化完成 (JSON + Console)")


# ===========================================================================
# 演示（直接运行本文件看效果）
# ===========================================================================
if __name__ == "__main__":
    print("=" * 60)
    print("  📋 log_config.py Demo")
    print("=" * 60)

    logger.info("这是一条 INFO 日志（人类可读格式）")
    logger.success("这是一条 SUCCESS 日志")
    logger.warning("这是一条 WARNING 日志")
    logger.bind(trace_id="abc-123", endpoint="/api/ask").info("带 trace_id 的结构化日志")

    try:
        raise ValueError("这是一个故意抛的异常")
    except Exception:
        logger.exception("捕获异常日志")

    print("\n  ✅ JSON 日志已写入 logs/agent8w.jsonl")
    print("=" * 60)
