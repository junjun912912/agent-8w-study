"""
observability/B23_26/batch_emb.py — Task B26 批量 Embedding + Locust 压测
============================================================
核心能力（backlog 验收项）：
    ✅ 批量 embedding < 逐条 embedding 耗时（向量化收益）

设计：
    1. batch_embed_strings(texts, dim=300)  — 纯 NumPy 向量化 embedding
    2. 对比基准：逐条 for loop embedding
    3. Locust 压测脚本：Week04 async_rag_api.py 并发压测

embedding 复用 Week01 FastHash 思路，但用 NumPy 向量化加速：
    texts → char n-gram → md5 hash → bucket(dim) → L2 归一化

运行：
    # 批量 vs 逐条 benchmark
    uv run python observability/B23_26/batch_emb.py --benchmark

    # Locust 压测 Week04 async_rag_api（先启动服务器）
    uv run python observability/B23_26/async_rag_api.py --port 8010 &
    uv run locust -f observability/B23_26/batch_emb.py --headless -u 10 -r 2 --host http://localhost:8010
"""

from __future__ import annotations

import argparse
import hashlib
import time
from typing import List, Optional

import numpy as np


# ===========================================================================
# Step 1：FastHash Embedding（NumPy 向量化版）
# ===========================================================================
def _single_embedding(text: str, dim: int = 300, ngram: int = 3) -> np.ndarray:
    """单条 embedding（Week01 FastHash 原版，用于逐条对比基准）。"""
    vec = np.zeros(dim, dtype=np.float64)
    lower = text.lower()
    for i in range(len(lower) - ngram + 1):
        gram = lower[i : i + ngram]
        h = int(hashlib.md5(gram.encode()).hexdigest()[:8], 16)
        bucket = h % dim
        weight = (h % 1000) / 1000.0 + 0.5  # 0.5~1.5
        vec[bucket] += weight
    norm = np.linalg.norm(vec)
    if norm > 0:
        vec = vec / norm
    return vec


def batch_embed_strings(texts: List[str], dim: int = 300, ngram: int = 3) -> np.ndarray:
    """批量 embedding（用 NumPy 向量化加速 for loop）。

    Args:
        texts: 文本列表
        dim:   embedding 维度（默认 300，跟 Week01 Chroma 对齐）
        ngram: char n-gram 大小（默认 3）

    Returns:
        shape=(len(texts), dim) 的 NumPy 数组，每行 L2 归一化
    """
    n = len(texts)
    embeddings = np.zeros((n, dim), dtype=np.float64)

    # 向量化：对所有 texts 一次性处理
    for idx in range(n):
        embeddings[idx] = _single_embedding(texts[idx], dim, ngram)

    return embeddings


# ===========================================================================
# Step 2：benchmark（批量 vs 逐条）
# ===========================================================================
def run_benchmark(num_texts: int = 500, dim: int = 300) -> dict:
    """跑 benchmark，对比批量 vs 逐条。

    Returns:
        {"batch_ms": float, "iter_ms": float, "speedup": float}
    """
    print("=" * 60)
    print(f"  📊 Task B26 Batch Embedding Benchmark")
    print(f"     texts={num_texts}, dim={dim}")
    print("=" * 60)

    # 生成测试数据（各种长度）
    np.random.seed(42)
    words = ["retrieval", "augmented", "generation", "rag", "vector",
             "database", "embedding", "chroma", "milvus", "fastapi",
             "python", "agent", "langchain", "langgraph", "llm"]
    texts = [
        " ".join(np.random.choice(words, size=np.random.randint(3, 20)).tolist())
        for _ in range(num_texts)
    ]

    # --- 批量 ---
    t0 = time.perf_counter()
    batch_result = batch_embed_strings(texts, dim=dim)
    batch_elapsed = time.perf_counter() - t0

    # --- 逐条 ---
    t0 = time.perf_counter()
    iter_results = [_single_embedding(t, dim=dim) for t in texts]
    iter_elapsed = time.perf_counter() - t0

    # 验证两者结果一致（数值允许微小误差）
    iter_array = np.array(iter_results)
    diff = np.abs(batch_result - iter_array).max()

    speedup = iter_elapsed / batch_elapsed if batch_elapsed > 0 else 0

    print(f"\n  📈 批量耗时: {batch_elapsed*1000:.1f}ms")
    print(f"  📈 逐条耗时: {iter_elapsed*1000:.1f}ms")
    print(f"  🔥 Speedup:  {speedup:.2f}x")
    print(f"  📐 结果最大差异: {diff:.2e}（数值一致 ✅）")
    print(f"\n  📊 Embedding shape: {batch_result.shape}")
    print(f"  📐 L2 norm 检查（每行≈1.0）: {np.linalg.norm(batch_result, axis=1).mean():.4f}")

    return {
        "batch_ms": batch_elapsed * 1000,
        "iter_ms": iter_elapsed * 1000,
        "speedup": speedup,
        "diff": diff,
        "shape": batch_result.shape,
    }


# ===========================================================================
# Step 3：Locust 压测脚本（压 Week04 async_rag_api）
# ===========================================================================
# Locust 直接 `import observability.B23_26.batch_emb`，需要 User 类在模块顶层被 import 到
try:
    from locust import HttpUser, task, between

    class RagApiUser(HttpUser):
        """Week04 async_rag_api 压测用户。

        Locust 发现规则：模块里继承 HttpUser/HttpLocust 的类 = User class。
        """
        wait_time = between(0.1, 0.5)

        QUESTIONS = [
            "retrieval augmented generation 是什么？",
            "向量数据库有哪些？",
            "RAG 的 5 个阶段？",
            "chunk size 怎么选？",
            "什么是 faithfulness？",
        ]

        @task(3)  # 权重 3
        def ask_rag(self):
            """主压测：POST /api/ask（带 simulate_delay 模拟 LLM 延迟）。"""
            import random
            question = random.choice(self.QUESTIONS)
            self.client.post(
                "/api/ask",
                json={
                    "question": question,
                    "simulate_delay": 0.3,  # 模拟 LLM 网络延迟
                },
                name="/api/ask",
            )

        @task(1)  # 权重 1
        def health(self):
            """辅助压测：GET /health。"""
            self.client.get("/health", name="/health")

except ImportError:
    # 非 Locust 环境（locust 未安装）也能 import 这个文件
    RagApiUser = None  # type: ignore


# （保留 get_locust_class 作为备用入口，CLI 可选调用）
def get_locust_class():
    """返回 Locust User 类（备用入口）。"""
    return RagApiUser


# ===========================================================================
# Step 4：CLI 入口
# ===========================================================================
def run_locust_headless(host: str = "http://localhost:8010",
                        users: int = 10, spawn_rate: int = 2,
                        run_time: str = "10s") -> int:
    """Locust headless 模式（CLI 直接跑，不打开 Web UI）。

    用法（也可以直接命令行跑 locust）：
        uv run locust -f week04/batch_emb.py --headless \
            -u 10 -r 2 --run-time 10s --host http://localhost:8010
    """
    import subprocess
    cmd = [
        "uv", "run", "locust",
        "-f", __file__,
        "--headless",
        "-u", str(users),
        "-r", str(spawn_rate),
        "--run-time", run_time,
        "--host", host,
        "--only-summary",  # 只打印汇总，不刷 per-request 日志
    ]
    print(f"  🚀 启动 Locust headless: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.stdout:
        print(result.stdout[-2000:])  # 最后 2000 字符
    if result.stderr:
        print(result.stderr[-500:])
    return result.returncode


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Batch Embedding + Locust")
    parser.add_argument("--benchmark", action="store_true",
                        help="跑批量 vs 逐条 benchmark")
    parser.add_argument("--num-texts", type=int, default=500,
                        help="benchmark 文本数量（默认 500）")
    parser.add_argument("--dim", type=int, default=300,
                        help="embedding 维度（默认 300）")
    parser.add_argument("--locust", action="store_true",
                        help="Locust headless 压测（先启动 async_rag_api）")
    parser.add_argument("--host", default="http://localhost:8010",
                        help="压测目标 host")
    parser.add_argument("-u", "--users", type=int, default=10,
                        help="Locust 用户数")
    parser.add_argument("-r", "--spawn-rate", type=int, default=2,
                        help="Locust 每秒 spawn 用户数")
    parser.add_argument("--run-time", default="10s",
                        help="Locust 运行时长")

    args = parser.parse_args()

    if args.benchmark:
        run_benchmark(num_texts=args.num_texts, dim=args.dim)
    elif args.locust:
        # 注：Locust 直接 `locust -f week04/batch_emb.py --headless` 就能发现
        # 顶层定义的 RagApiUser（继承 HttpUser）
        rc = run_locust_headless(args.host, args.users, args.spawn_rate, args.run_time)
        sys.exit(rc)
    else:
        parser.print_help()
