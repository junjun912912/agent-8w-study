"""
week04/profile_demo.py — Task B23 py-spy 性能采样目标程序
==========================================================
故意写几个有明显热点的函数，让 py-spy 能抓到：
    - slow_fibonacci(n):  指数递归，CPU 密集型热点
    - slow_sort(data):    带 sleep 的模拟慢排序
    - slow_encode(texts): 模拟 embedding（纯 hash 循环，CPU 热点）

用法：
    # 方式 1: 直接运行（阻塞，等待 py-spy 采样）
    uv run python week04/profile_demo.py --duration 15

    # 方式 2: py-spy record 录制火焰图
    uv run py-spy record -o week04/flame.html -- \
        python week04/profile_demo.py --duration 15

验收：火焰图里能看到 slow_fibonacci / slow_sort 热点
"""

from __future__ import annotations

import argparse
import hashlib
import random
import time
from typing import List


# ===========================================================================
# 热点函数 1：指数复杂度递归 Fibonacci（最明显的 CPU 热点）
# ===========================================================================
def slow_fibonacci(n: int) -> int:
    """指数时间复杂度递归斐波那契。

    故意不做 memoize，让它慢，方便 py-spy 抓到热点。
    n=35 约 2.9 秒，n=38 约 11 秒。
    """
    if n <= 1:
        return n
    # 故意重复计算（不存中间结果）
    return slow_fibonacci(n - 1) + slow_fibonacci(n - 2)


# ===========================================================================
# 热点函数 2：带 sleep 的模拟慢排序
# ===========================================================================
def slow_sort(data: List[float]) -> List[float]:
    """模拟 CPU + IO 混合热点。O(n^2) bubble sort + 每次交换 sleep。"""
    arr = list(data)
    n = len(arr)
    for i in range(n):
        for j in range(n - i - 1):
            if arr[j] > arr[j + 1]:
                arr[j], arr[j + 1] = arr[j + 1], arr[j]
                # 故意加一点点 sleep，让采样更清晰
                time.sleep(0.0001)
    return arr


# ===========================================================================
# 热点函数 3：模拟 embedding（纯 hash 循环）
# ===========================================================================
def slow_encode(texts: List[str], dim: int = 128) -> List[List[float]]:
    """模拟 sentence-transformers embedding（纯 hash + 循环）。

    故意不向量化，让 Python 循环成为热点。
    """
    results = []
    for text in texts:
        vec = []
        for i in range(dim):
            # 用 md5 hash 模拟 embedding 的计算量
            h = hashlib.md5(f"{text}_{i}".encode()).hexdigest()
            vec.append(int(h[:8], 16) / 0xFFFFFFFF)
        results.append(vec)
    return results


# ===========================================================================
# 主 benchmark（循环调用热点函数）
# ===========================================================================
def run_benchmark(duration_sec: float) -> dict:
    """跑 benchmark，持续 duration_sec 秒。返回统计数据。"""
    print(f"  🚀 开始 benchmark（目标时长 {duration_sec:.0f}s）...")

    stats = {"fib_calls": 0, "sort_calls": 0, "encode_calls": 0}
    start = time.time()

    # 持续跑 3 个热点函数，直到超时
    while time.time() - start < duration_sec:
        # 1. fibonacci 热点
        slow_fibonacci(35)  # 约 2.9s
        stats["fib_calls"] += 1

        # 2. sort 热点
        data = [random.random() for _ in range(200)]
        slow_sort(data)  # 约 0.1s
        stats["sort_calls"] += 1

        # 3. encode 热点
        texts = ["hello world", "rag embedding", "fastapi", "python profiler"]
        slow_encode(texts, dim=128)  # 约 0.01s
        stats["encode_calls"] += 1

    elapsed = time.time() - start
    print(f"  ✅ 完成！耗时 {elapsed:.1f}s")
    print(f"     fibonacci 调用: {stats['fib_calls']}")
    print(f"     slow_sort 调用: {stats['sort_calls']}")
    print(f"     slow_encode 调用: {stats['encode_calls']}")
    return stats


# ===========================================================================
# CLI 入口
# ===========================================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Profiler Demo")
    parser.add_argument("--duration", type=float, default=15,
                        help="benchmark 目标时长（秒，给 py-spy 留采样窗口）")
    args = parser.parse_args()

    print("=" * 60)
    print("  🔥 Task B23 Profiler Demo — 等待 py-spy 采样...")
    print("=" * 60)
    print(f"  ⏱️  请在另一个终端运行:")
    print(f"     uv run py-spy record -o week04/flame.html -- "
          f"python week04/profile_demo.py --duration 15")
    print()

    run_benchmark(args.duration)
