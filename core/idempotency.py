"""
core/idempotency.py — 幂等键存储（SQLite + TTL 过期）
====================================================
简历锚点 v2："Idempotency：工具调用带幂等键，重放不重复写入"
02_spec.md §10：写类工具 schema 必须声明 idempotency_key

幂等键 = sha256(thread_id + intent + sorted_args_json)[:16]
  → 相同调用参数 = 相同 key → 重放直接返回上次结果
  → 不同 thread_id / 不同 args → 不同 key → 新执行

存储：SQLite 表 idem(key TEXT PRIMARY KEY, result TEXT, created_at REAL)
TTL：默认 3600s（1h），过期清理
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Callable, Optional


def idempotency_key(thread_id: str, intent: str, args: dict) -> str:
    """生成幂等键（thread_id + intent + args → sha256）。

    保证相同调用参数生成相同 key，不同参数生成不同 key。
    """
    raw = f"{thread_id}::{intent}::{json.dumps(args, sort_keys=True, default=str)}"
    return hashlib.sha256(raw.encode()).hexdigest()[:24]  # 24 字符 ≈ 96 bit 熵


class IdempotencyStore:
    """SQLite 幂等存储（thread 级隔离）。"""

    def __init__(self, db_path: str = ":memory:", ttl_sec: int = 3600) -> None:
        self.db_path = db_path
        self.ttl_sec = ttl_sec
        # 确保目录存在
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        # created_at 用 Python time.time() 存 epoch（统一时区判断）
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS idem (
                key TEXT PRIMARY KEY,
                result TEXT NOT NULL,
                created_at REAL NOT NULL
            )
        """)
        self._conn.commit()

    def has(self, key: str) -> bool:
        """检查 key 是否存在且未过期。"""
        self._gc()
        row = self._conn.execute(
            "SELECT 1 FROM idem WHERE key = ?",
            (key,),
        ).fetchone()
        if row is None:
            return False
        # 二次检查：直接读 created_at
        ca_row = self._conn.execute(
            "SELECT created_at FROM idem WHERE key = ?", (key,),
        ).fetchone()
        if ca_row is None:
            return False
        return (time.time() - ca_row[0]) < self.ttl_sec

    def get(self, key: str) -> Optional[Any]:
        """取上次执行的结果（JSON 反序列化）。"""
        self._gc()
        row = self._conn.execute(
            "SELECT result, created_at FROM idem WHERE key = ?", (key,),
        ).fetchone()
        if row is None:
            return None
        if (time.time() - row[1]) > self.ttl_sec:
            return None  # 过期
        return json.loads(row[0])

    def _put(self, key: str, result: Any) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO idem (key, result, created_at) VALUES (?, ?, ?)",
            (key, json.dumps(result, default=str), time.time()),
        )
        self._conn.commit()

    def _gc(self) -> None:
        """清理过期 key。每次操作前自动执行。"""
        now = time.time()
        self._conn.execute(
            "DELETE FROM idem WHERE ? - created_at > ?",
            (now, self.ttl_sec),
        )
        self._conn.commit()

    def execute_once(self, key: str, handler: Callable[..., Any], **kwargs) -> Any:
        """首次执行 handler 并缓存结果；后续重放直接返回缓存。

        Args:
            key: 幂等键（idempotency_key() 生成）
            handler: 真正的写操作（只会被执行一次）
            **kwargs: handler 参数

        Returns:
            handler 结果（首次）或缓存结果（重放）
        """
        # 先查缓存
        cached = self.get(key)
        if cached is not None:
            return cached

        # 首次执行
        result = handler(**kwargs)
        self._put(key, result)
        return result

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass
