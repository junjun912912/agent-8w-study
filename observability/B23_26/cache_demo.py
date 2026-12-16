"""
observability/B23_26/cache_demo.py — Task B24 Redis 缓存装饰器 + 自动降级
==============================================================
核心能力（backlog 验收项）：
    ✅ 重复请求命中缓存（第二次不触发真实函数）

设计：
    @cache(ttl=300, prefix="agent8w") 装饰器

    执行路径（自动探测）：
        ├─ Redis daemon 运行 → 走真实 Redis SET/GET + EXPIRE（TTL）
        └─ Redis daemon 没跑 → 降级内存 dict + TTL 过期（纯 Python）

    统计：_CACHE_STATS = {"hits": 0, "misses": 0, "sets": 0}

    演示函数：
        fetch_data(key)  — 带 sleep 的"慢"函数，重复调用会命中缓存

运行：uv run python observability/B23_26/cache_demo.py
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import time
from typing import Any, Callable, Dict, Optional, Tuple


# ===========================================================================
# Step 0：全局缓存统计
# ===========================================================================
_CACHE_STATS: Dict[str, int] = {"hits": 0, "misses": 0, "sets": 0}


def get_cache_stats() -> Dict[str, int]:
    """返回当前缓存统计快照。"""
    return dict(_CACHE_STATS)


def reset_cache_stats() -> None:
    """重置统计（测试用）。"""
    _CACHE_STATS["hits"] = 0
    _CACHE_STATS["misses"] = 0
    _CACHE_STATS["sets"] = 0


# ===========================================================================
# Step 1：后端探测（Redis 可用？）
# ===========================================================================
_redis_client: Optional[Any] = None
_redis_available: Optional[bool] = None  # None = 未探测


def _probe_redis() -> bool:
    """探测 Redis daemon 是否可用（惰性 + 只探测一次）。"""
    global _redis_client, _redis_available
    if _redis_available is not None:
        return _redis_available

    try:
        import redis
        _redis_client = redis.Redis(
            host="localhost", port=6379,
            socket_connect_timeout=1, socket_timeout=1,
            decode_responses=True,  # 自动 bytes→str
        )
        _redis_client.ping()
        _redis_available = True
        return True
    except Exception as e:
        _redis_client = None
        _redis_available = False
        print(f"  🟡 Redis daemon 不可用（{type(e).__name__}），降级到内存缓存")
        return False


# ===========================================================================
# Step 2：内存缓存（降级 fallback）
# ===========================================================================
# (key, expire_at) → value
_MEM_CACHE: Dict[str, Tuple[float, Any]] = {}


def _mem_get(key: str) -> Optional[Any]:
    """从内存缓存取。过期则删除并返回 None。"""
    if key in _MEM_CACHE:
        expire_at, value = _MEM_CACHE[key]
        if time.time() < expire_at:
            return value
        else:
            del _MEM_CACHE[key]  # 过期清理
    return None


def _mem_set(key: str, value: Any, ttl: int) -> None:
    """写入内存缓存，带 TTL。"""
    expire_at = time.time() + ttl
    _MEM_CACHE[key] = (expire_at, value)


# ===========================================================================
# Step 3：@cache 装饰器（统一入口 + 双后端）
# ===========================================================================
def cache(ttl: int = 300, prefix: str = "agent8w"):
    """函数结果缓存装饰器（Redis 优先 + 内存降级）。

    Args:
        ttl:    缓存过期时间（秒，默认 300）
        prefix: Redis key 前缀（避免冲突）
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            # ---- 生成 cache key ----
            key_data = f"{func.__module__}.{func.__qualname__}:"
            key_data += str(args) + ":" + str(sorted(kwargs.items()))
            cache_key = f"{prefix}:{hashlib.md5(key_data.encode()).hexdigest()}"

            # ---- 探测后端 ----
            is_redis = _probe_redis()

            # ---- 尝试读缓存 ----
            cached_value: Optional[Any] = None

            if is_redis:
                try:
                    raw = _redis_client.get(cache_key)
                    if raw is not None:
                        cached_value = json.loads(raw)
                except Exception:
                    cached_value = None

            if cached_value is None and not is_redis:
                cached_value = _mem_get(cache_key)

            if cached_value is not None:
                _CACHE_STATS["hits"] += 1
                return cached_value

            # ---- cache miss → 执行真实函数 ----
            _CACHE_STATS["misses"] += 1
            result = func(*args, **kwargs)

            # ---- 写入缓存 ----
            _CACHE_STATS["sets"] += 1
            try:
                if is_redis:
                    _redis_client.setex(cache_key, ttl, json.dumps(result, default=str))
                else:
                    _mem_set(cache_key, result, ttl)
            except Exception as e:
                print(f"  ⚠️ 写缓存失败: {e}")

            return result

        return wrapper
    return decorator


# ===========================================================================
# Step 4：演示用函数
# ===========================================================================
@cache(ttl=10, prefix="demo")  # 10s TTL，快过期便于演示
def fetch_data(key: str) -> Dict[str, Any]:
    """模拟慢 API：第一次调 sleep 0.5s，后续缓存命中几乎 0s。

    Args:
        key: 查询 key（不同 key 返回不同模拟数据）
    """
    # 模拟慢函数（真实 API 延迟）
    time.sleep(0.5)

    # 返回模拟数据（基于 key 的确定值）
    return {
        "key": key,
        "timestamp": time.strftime("%H:%M:%S"),
        "data": f"mock_data_for_{key}",
        "value": sum(ord(c) for c in key) % 1000,
    }


@cache(ttl=300, prefix="demo")
def get_user(user_id: int) -> Dict[str, str]:
    """另一个演示：按 user_id 缓存用户信息。"""
    time.sleep(0.3)
    names = ["张三", "李四", "王五", "赵六", "孙七"]
    return {
        "user_id": str(user_id),
        "name": names[user_id % len(names)],
        "role": "admin" if user_id % 3 == 0 else "user",
    }


# ===========================================================================
# Step 5：CLI 入口
# ===========================================================================
def run_demo(quick: bool = False) -> None:
    """完整演示：第一次 miss → 第二次 hit → 第三次 hit → TTL 过期。

    Args:
        quick: True 时跳过 11s 的 TTL 过期验证（用于快速验收）
    """
    print("=" * 60)
    print("  💾 Task B24 Redis Cache Decorator Demo")
    print("=" * 60)

    # 探测后端
    is_redis = _probe_redis()
    backend = "Redis" if is_redis else "内存降级"
    print(f"\n  🗄️  缓存后端: {backend}")
    print(f"  ⏱️  TTL: 10s（fetch_data） / 300s（get_user）")

    reset_cache_stats()

    # ---- 演示 1：fetch_data 重复调用 ----
    print(f"\n{'─' * 60}")
    print("  📌 演示 1：fetch_data('order_001') 重复 3 次")
    print(f"{'─' * 60}")

    for i in range(3):
        t0 = time.perf_counter()
        r = fetch_data("order_001")
        elapsed = time.perf_counter() - t0
        stats = get_cache_stats()
        hit_or_miss = "HIT ✅" if stats["hits"] > i else "MISS"
        print(f"  [{i+1}] elapsed={elapsed:.4f}s  hits={stats['hits']} misses={stats['misses']} → {hit_or_miss}")

    # ---- 演示 2：不同 key 不命中 ----
    print(f"\n{'─' * 60}")
    print("  📌 演示 2：不同 key 不互相命中")
    print(f"{'─' * 60}")

    stats_before = get_cache_stats()
    fetch_data("order_002")  # 新 key → miss
    fetch_data("order_003")  # 新 key → miss
    stats_after = get_cache_stats()
    print(f"  新增 misses: {stats_after['misses'] - stats_before['misses']}")

    # ---- 演示 3：TTL 过期 ----
    if not quick:
        print(f"\n{'─' * 60}")
        print("  📌 演示 3：TTL 过期（fetch_data TTL=10s）")
        print(f"{'─' * 60}")
        print("  ⏳ 等待 11 秒让缓存过期...")
        time.sleep(11)

        stats_before2 = get_cache_stats()
        fetch_data("order_001")  # 已经过期 → 应该 miss
        stats_after2 = get_cache_stats()
        new_miss = stats_after2['misses'] - stats_before2['misses']
        print(f"  过期后调 order_001: 新增 misses={new_miss}  {'✅ TTL 生效' if new_miss >= 1 else '❌ TTL 未生效'}")
    else:
        print(f"\n{'─' * 60}")
        print("  📌 演示 3：跳过（--quick 模式）")
        print(f"{'─' * 60}")

    # ---- 最终统计 ----
    print(f"\n{'─' * 60}")
    print("  📊 最终缓存统计")
    print(f"{'─' * 60}")
    final = get_cache_stats()
    total = final["hits"] + final["misses"]
    hit_rate = final["hits"] / total * 100 if total > 0 else 0
    print(f"  hits:   {final['hits']}")
    print(f"  misses: {final['misses']}")
    print(f"  sets:   {final['sets']}")
    print(f"  hit rate: {hit_rate:.1f}%")

    print("\n" + "=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Cache Decorator Demo")
    parser.add_argument("--quick", action="store_true",
                        help="跳过 11s TTL 过期验证（快速验收用）")
    args = parser.parse_args()
    run_demo(quick=args.quick)
