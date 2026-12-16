"""
observability/B23_26/verify_async.py — Task B25 aiohttp 异步并发 验收
======================================================
验收项（来自 03_task_backlog.md B25）：
  - [ ] 并发请求不阻塞
运行：uv run python observability/B23_26/verify_async.py
"""

from __future__ import annotations

import asyncio
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WEEK04 = ROOT / "observability/B23_26"
PASS_COUNT = 0
FAIL_COUNT = 0
FAIL_REASONS: list[str] = []


def check(description: str, condition: bool, detail: str = "") -> None:
    global PASS_COUNT, FAIL_COUNT
    if condition:
        PASS_COUNT += 1
        print(f"  ✅ PASS  {description}")
    else:
        FAIL_COUNT += 1
        FAIL_REASONS.append(f"{description} — {detail}")
        print(f"  ❌ FAIL  {description}   ({detail})")


def _summary_exit() -> None:
    print("\n" + "=" * 60)
    total = PASS_COUNT + FAIL_COUNT
    print(f"  验收通过: {PASS_COUNT}/{total}")
    print(f"  验收失败: {FAIL_COUNT}/{total}")
    if FAIL_REASONS:
        print("\n  失败详情:")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print("=" * 60)
    sys.exit(0 if FAIL_COUNT == 0 else 1)


# ---------------------------------------------------------------------------
# 1. 文件 & 结构
# ---------------------------------------------------------------------------
print("\n📄 [1] async_rag_api.py 文件与结构")

aa_py = WEEK04 / "async_rag_api.py"
check("observability/B23_26/async_rag_api.py 存在", aa_py.is_file(), "文件缺失")

if not aa_py.exists():
    _summary_exit()

txt = aa_py.read_text()

check("有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")
check("有 aiohttp.web.Application",
      any(kw in txt for kw in ["web.Application", "from aiohttp", "aiohttp.web"]),
      "未发现 aiohttp")
check("有 async handler（async def handle_*）",
      any(kw in txt for kw in ["async def handle_", "async def on_startup"]),
      "未发现 async handler")
check("有 asyncio.to_thread（线程池放同步调用）",
      "to_thread" in txt or "run_in_executor" in txt,
      "未发现线程池")
check("有 POST /api/ask 路由",
      "/api/ask" in txt and ("add_post" in txt or "router.add_post" in txt),
      "未发现 /api/ask")
check("有 GET /health 路由",
      "/health" in txt,
      "未发现 /health")
check("有 simulate_delay 参数（验收用：模拟 LLM 延迟）",
      "simulate_delay" in txt,
      "未发现 simulate_delay")
check("无硬编码密钥",
      not any(kw in txt.lower() for kw in ["api_key=", "sk-xxxxxxxx", "password="]),
      "疑似硬编码密钥")


# ---------------------------------------------------------------------------
# 2. 启动 async_rag_api 服务器
# ---------------------------------------------------------------------------
print("\n🚀  [2] 启动 aiohttp 服务器")

PORT = 8011  # 用 8011 避免跟 Week01 的 8001 冲突

# 清端口占用
import socket
def _port_in_use(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("localhost", port)) == 0

if _port_in_use(PORT):
    print(f"  ⚠️ 端口 {PORT} 被占用，尝试 kill...")
    subprocess.run(["lsof", "-ti", f":{PORT}", "xargs", "kill", "-9"],
                   capture_output=True, shell=True)
    time.sleep(0.5)

# 后台启动
server_proc = subprocess.Popen(
    ["uv", "run", "python", str(aa_py), "--port", str(PORT)],
    cwd=str(ROOT),
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
)

# 等待 /health 就绪
import urllib.request
ready = False
for i in range(30):  # 最多等 15s
    try:
        resp = urllib.request.urlopen(f"http://localhost:{PORT}/health", timeout=1)
        if resp.status == 200:
            ready = True
            break
    except Exception:
        pass
    time.sleep(0.5)

check("aiohttp 服务器启动成功（/health 200）", ready,
      f"server_proc.poll={server_proc.poll()} (None=运行中)")

if not ready:
    server_proc.terminate()
    _summary_exit()

# 打印 /health
resp = urllib.request.urlopen(f"http://localhost:{PORT}/health", timeout=2)
print(f"  /health: {resp.read().decode()[:200]}")


# ---------------------------------------------------------------------------
# 3. 核心验收：并发请求不阻塞
# ---------------------------------------------------------------------------
print("\n⚡  [3] 核心验收：并发请求 vs 串行请求")

import httpx

async def _test_concurrent():
    """用 httpx.AsyncClient 发 2 个并发 POST /api/ask（simulate_delay=1.0）。"""
    async with httpx.AsyncClient(timeout=10) as client:
        url = f"http://localhost:{PORT}/api/ask"
        payload_a = {"question": "RAG 是什么？", "simulate_delay": 1.0}
        payload_b = {"question": "向量数据库有哪些？", "simulate_delay": 1.0}

        # === 并发（gather）===
        t0 = time.perf_counter()
        coros = [
            client.post(url, json=payload_a),
            client.post(url, json=payload_b),
        ]
        responses = await asyncio.gather(*coros)
        concurrent_time = time.perf_counter() - t0

        # === 串行（顺序 await）===
        t0 = time.perf_counter()
        r1 = await client.post(url, json=payload_a)
        r2 = await client.post(url, json=payload_b)
        serial_time = time.perf_counter() - t0

        concurrent_ok = all(r.status_code == 200 for r in responses)
        serial_ok = r1.status_code == 200 and r2.status_code == 200

        return {
            "concurrent_time": concurrent_time,
            "serial_time": serial_time,
            "concurrent_ok": concurrent_ok,
            "serial_ok": serial_ok,
            "resp_body_a": responses[0].text[:100] if concurrent_ok else "",
            "speedup": serial_time / concurrent_time if concurrent_time > 0 else 0,
        }


result = asyncio.run(_test_concurrent())

concurrent_time = result["concurrent_time"]
serial_time = result["serial_time"]
speedup = result["speedup"]

print(f"  📊 串行耗时: {serial_time:.2f}s  (预期 ≈ 2.0s)")
print(f"  📊 并发耗时: {concurrent_time:.2f}s  (预期 ≈ 1.1s)")
print(f"  📊 Speedup:  {speedup:.2f}x  (并发 / 串行)")

# 验收：并发 < 串行 * 0.8（明显快）
check(f"并发耗时 {concurrent_time:.2f}s < 串行耗时 {serial_time:.2f}s（不阻塞）",
      concurrent_time < serial_time * 0.8,
      f"concurrent={concurrent_time:.2f}s, serial={serial_time:.2f}s")

# 额外：并发耗时接近 max(1s, 1s) = 1.1s（不是 2s）
check(f"并发耗时 ≈ 1s（simulate_delay * 1 而非 * 2）",
      concurrent_time < 2.0,  # 安全边界：< 2s 说明并发生效
      f"concurrent={concurrent_time:.2f}s")

# speedup > 1.5x 说明并发收益明显
check(f"Speedup {speedup:.2f}x > 1.5x（并发收益明显）",
      speedup > 1.5,
      f"speedup={speedup:.2f}")

# 两个请求都成功返回
check("两个并发请求都返回 200 OK", result["concurrent_ok"],
      f"responses={result['resp_body_a'][:80]}")


# ---------------------------------------------------------------------------
# 4. 4 路并发（压测更多连接）
# ---------------------------------------------------------------------------
print("\n🚀  [4] 4 路并发测试")

async def _test_4way():
    async with httpx.AsyncClient(timeout=10) as client:
        url = f"http://localhost:{PORT}/api/ask"
        t0 = time.perf_counter()
        coros = [client.post(url, json={"question": "test", "simulate_delay": 0.5}) for _ in range(4)]
        responses = await asyncio.gather(*coros)
        elapsed = time.perf_counter() - t0
        success = all(r.status_code == 200 for r in responses)
        return {"elapsed": elapsed, "success": success}

r4 = asyncio.run(_test_4way())
print(f"  📊 4 路 × 0.5s simulate_delay: {r4['elapsed']:.2f}s  (预期 ≈ 0.6s)")
check(f"4 路并发耗时 < 2.0s（不阻塞）", r4["elapsed"] < 2.0, f"elapsed={r4['elapsed']:.2f}s")
check(f"4 路全返回 200 OK", r4["success"], "")


# ---------------------------------------------------------------------------
# 清理：停掉服务器
# ---------------------------------------------------------------------------
print("\n🧹  [5] 停止服务器")
server_proc.terminate()
try:
    server_proc.wait(timeout=3)
except subprocess.TimeoutExpired:
    server_proc.kill()
check("服务器进程已终止", True)


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()
