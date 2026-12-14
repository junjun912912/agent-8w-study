"""
core/trace_logger.py — JSONL Trace 落盘
========================================
对应简历锚点 v2："LangSmith 记录每步 prompt、工具入出参与耗时"
02_spec.md §12.4：trace 落盘为 JSONL `outputs/trace_{date}.jsonl`
                  verify 断言 **JSONL 字段完整性**，不是 LangSmith 云端数据
                  LangSmith 在线埋点为可选（无 Key 时降级为离线 JSONL）
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

# JSONL 必须包含的字段（02_spec.md §12.4）
REQUIRED_TRACE_FIELDS = [
    "trace_id",
    "thread_id",
    "step",
    "tool",
    "args",
    "result",
    "latency_ms",
    "tokens",
    "permission_tier",
    "error",
]


class TraceLogger:
    """JSONL trace 落盘（task 级，02_spec.md §17）。"""

    def __init__(self, thread_id: str = "", output_dir: str = "outputs") -> None:
        self.thread_id = thread_id or uuid.uuid4().hex[:8]
        self.trace_id = uuid.uuid4().hex
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        date_str = datetime.now().strftime("%Y%m%d")
        self.filepath = self.output_dir / f"trace_{date_str}.jsonl"

    def write(self, *,
              step: int,
              tool: str = "",
              args: Any = None,
              result: Any = None,
              latency_ms: float = 0,
              tokens: int = 0,
              permission_tier: str = "auto_read",
              error: Optional[str] = None,
              failure_type: Optional[str] = None,
              **extras) -> dict:
        """写一条 trace 记录。返回写入的 dict（verify 可断言字段完整性）。"""
        record = {
            "trace_id": self.trace_id,
            "thread_id": self.thread_id,
            "step": step,
            "tool": tool,
            "args": self._safe_json(args),
            "result": (str(self._safe_json(result))[:500]) if result else None,  # 截断避免日志爆炸
            "latency_ms": round(latency_ms, 2),
            "tokens": tokens,
            "permission_tier": permission_tier,
            "error": error,
            "failure_type": failure_type,
            "ts": datetime.now().isoformat(),
            **extras,
        }
        with open(self.filepath, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        return record

    def assert_field_complete(self, record: dict) -> list[str]:
        """02_spec.md §12.4：verify 断言 JSONL 字段完整性。

        Returns:
            缺失字段列表（空 = 完整）。
        """
        missing = [f for f in REQUIRED_TRACE_FIELDS if f not in record]
        return missing

    @staticmethod
    def _safe_json(obj: Any) -> Any:
        """确保能 JSON 序列化。"""
        try:
            return json.loads(json.dumps(obj, default=str))
        except Exception:
            return str(obj)


# ---------------------------------------------------------------------------
# LangSmith 在线埋点（可选，无 Key 时自动降级 JSONL）
# ---------------------------------------------------------------------------
def make_trace_logger(thread_id: str = "", output_dir: str = "outputs") -> TraceLogger:
    """工厂函数（双模降级入口，02_spec.md §8.3）。

    目前只实现离线 JSONL。B45 接入 LangSmith 时在此处加在线分支。
    """
    return TraceLogger(thread_id=thread_id, output_dir=output_dir)
