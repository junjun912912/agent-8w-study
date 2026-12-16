"""
observability/B27_30/verify_metrics.py — Task B28 Prometheus 埋点 验收
==========================================================
验收项（来自 03_task_backlog.md B28）：
  - [ ] /metrics 端点输出对应指标，随请求变化
运行：uv run python observability/B27_30/verify_metrics.py
"""

from __future__ import annotations

import re
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WEEK05 = ROOT / "observability/B27_30"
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
# 工具
# ---------------------------------------------------------------------------
def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("localhost", port)) == 0


def _wait_ready(url: str, timeout_sec: int = 15) -> bool:
    import urllib.request
    for _ in range(timeout_sec * 2):
        try:
            resp = urllib.request.urlopen(url, timeout=1)
            if resp.status == 200:
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def _curl(url: str, post_json: dict = None) -> tuple[int, str]:
    """发 HTTP 请求，返回 (status, body)。"""
    import urllib.request
    import json as _json
    try:
        if post_json is not None:
            req = urllib.request.Request(
                url,
                data=_json.dumps(post_json).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
        else:
            req = urllib.request.Request(url, method="GET")
        resp = urllib.request.urlopen(req, timeout=5)
        return resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()
    except Exception as e:
        return 0, str(e)


def _parse_counter(body: str, metric: str, label_key: str = "endpoint",
                   label_val: str = "") -> float:
    """从 Prometheus 文本格式里解析 Counter 值。

    Counter 行格式：agent8w_rag_requests_total{endpoint="/api/ask"} 3.0
    """
    pattern = re.compile(
        rf'{metric}\{{[^{{]*{label_key}="{re.escape(label_val)}"[^{{]*\}}\s+([\d.eE+\-]+)'
    )
    m = pattern.search(body)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            pass
    return 0.0


# ---------------------------------------------------------------------------
# 1. 文件 & 结构
# ---------------------------------------------------------------------------
print("\n📄 [1] metrics_api.py 文件与结构")

ma_py = WEEK05 / "metrics_api.py"
check("observability/B27_30/metrics_api.py 存在", ma_py.is_file(), "文件缺失")

if not ma_py.exists():
    _summary_exit()

txt = ma_py.read_text()

check("有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")
check("有 prometheus_client import",
      "prometheus_client" in txt or "from prometheus" in txt,
      "未发现 prometheus_client")

# 必须埋点的 5 个指标
required_metrics = [
    "agent8w_rag_requests_total",
    "agent8w_rag_request_duration_seconds",
    "agent8w_rag_errors_total",
    "agent8w_rag_cache_hits_total",
    "agent8w_app_info",
]
for m in required_metrics:
    check(f"定义指标 {m}", m in txt, f"未发现 {m}")

check("有 /metrics 端点（Prometheus 抓取）",
      "/metrics" in txt and ("handle_metrics" in txt or "CONTENT_TYPE_LATEST" in txt),
      "未发现 /metrics")

check("有 web.Application",
      "web.Application" in txt or "aiohttp.web" in txt,
      "未发现 aiohttp web")

check("无硬编码密钥",
      not any(re.search(r'(?<!\w)(api_key\s*=\s*["\'][^"\']+["\']|sk-xxxxxxxx|password\s*=\s*["\'][^"\']+["\'])',
                        line, re.IGNORECASE)
              for line in txt.splitlines() if not line.strip().startswith("#")),
      "疑似硬编码密钥")


# ---------------------------------------------------------------------------
# 2. import + 基础验证
# ---------------------------------------------------------------------------
print("\n🔗 [2] import + 基础验证")

sys.path.insert(0, str(ROOT))
try:
    import observability.B27_30.metrics_api as ma  # noqa: F401
    check("import metrics_api 成功", True)
except Exception as e:
    check("import 成功", False, str(e))
    import traceback; traceback.print_exc()
    _summary_exit()

try:
    import prometheus_client
    check("prometheus_client 模块可 import", True)
except ImportError:
    check("prometheus_client 可 import", False, "未安装")


# ---------------------------------------------------------------------------
# 3. 启动 metrics_api 服务器
# ---------------------------------------------------------------------------
print("\n🚀  [3] 启动 metrics_api 服务器")

PORT = 8020

# 清端口
if _port_in_use(PORT):
    subprocess.run(["lsof", "-ti", f":{PORT}", "xargs", "kill", "-9"],
                   capture_output=True, shell=True)
    time.sleep(0.5)

# 启动
server_proc = subprocess.Popen(
    ["uv", "run", "python", str(ma_py), "--port", str(PORT)],
    cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
)

# 等就绪
url = f"http://localhost:{PORT}"
ready = _wait_ready(f"{url}/health", timeout_sec=20)
check(f"metrics_api 服务器启动（{url}/health 200）", ready,
      f"poll={server_proc.poll()}")

if not ready:
    server_proc.terminate()
    _summary_exit()

# 打印 /health
status, body = _curl(f"{url}/health")
print(f"     /health: {status} {body[:100]}")


# ---------------------------------------------------------------------------
# 4. 核心验收：指标输出 + 随请求变化
# ---------------------------------------------------------------------------
print("\n📊  [4] 核心验收：/metrics 输出指标 + 随请求变化")

# 4.1 初始 /metrics
_, metrics_before = _curl(f"{url}/metrics")

# 必须存在的 Prometheus 文本格式指标
for m in required_metrics:
    check(f"/metrics 包含 {m}", m in metrics_before,
          f"metric {m} 未出现于 /metrics 输出")

# 4.2 发几个 POST /api/ask（制造指标变化）
print("\n  🧪 发 3 次 POST /api/ask...")
for i in range(3):
    status, body = _curl(f"{url}/api/ask", post_json={
        "question": "retrieval augmented generation 是什么？"
    })
    print(f"     [{i+1}] status={status}")
    if status != 200:
        print(f"         body={body[:150]}")

# 发一个 GET /health
_curl(f"{url}/health")

# 4.3 再拉 /metrics
_, metrics_after = _curl(f"{url}/metrics")

# 解析 Counter 变化
ask_before = _parse_counter(metrics_before, "agent8w_rag_requests_total", "endpoint", "/api/ask")
ask_after = _parse_counter(metrics_after, "agent8w_rag_requests_total", "endpoint", "/api/ask")
health_before = _parse_counter(metrics_before, "agent8w_rag_requests_total", "endpoint", "/health")
health_after = _parse_counter(metrics_after, "agent8w_rag_requests_total", "endpoint", "/health")

print(f"\n  📈 /api/ask  requests: {ask_before:.0f} → {ask_after:.0f} (Δ={ask_after - ask_before:.0f})")
print(f"  📈 /health   requests: {health_before:.0f} → {health_after:.0f} (Δ={health_after - health_before:.0f})")

check(f"/api/ask Counter 从 {ask_before:.0f} 增长到 {ask_after:.0f}（随请求变化）",
      ask_after > ask_before,
      f"before={ask_before}, after={ask_after}")

check(f"/health Counter 从 {health_before:.0f} 增长到 {health_after:.0f}",
      health_after > health_before,
      f"before={health_before}, after={health_after}")

# App info
check("agent8w_app_info 存在且值=1（Gauge）",
      "agent8w_app_info" in metrics_after and "1" in metrics_after.split("agent8w_app_info")[-1].split("\n")[0],
      "app_info 未正常输出")

# 4.4 Error Counter — 故意发一个 bad 请求
print("\n  🧪 发 bad 请求（missing_question）触发 error 埋点...")
err_before = _parse_counter(metrics_after, "agent8w_rag_errors_total", "error_type", "missing_question")

_status, _ = _curl(f"{url}/api/ask", post_json={})  # 空 question → 422

# 等 Prometheus registry 更新（内部是 process-local，无需等）
_status2, metrics_after_err = _curl(f"{url}/metrics")
err_after = _parse_counter(metrics_after_err, "agent8w_rag_errors_total", "error_type", "missing_question")

print(f"  📈 errors (missing_question): {err_before:.0f} → {err_after:.0f}")
check(f"Error Counter 增长（{err_before:.0f} → {err_after:.0f}）",
      err_after > err_before,
      f"before={err_before}, after={err_after}")


# ---------------------------------------------------------------------------
# 5. Prometheus 文本格式合法
# ---------------------------------------------------------------------------
print("\n📋  [5] Prometheus 文本格式检查")

# 每一行要么是 # HELP / # TYPE / metric_name{labels} value / 空行
for line in metrics_after.splitlines()[:20]:
    line = line.strip()
    if not line or line.startswith("#"):
        continue
    # metric 行必须是 metric_name... value 格式
    if not re.match(r'^[a-z_][a-z_0-9]*(\{[^}]*\})?\s+[\d.eE+\-]+', line):
        print(f"  ⚠️ 可疑行: {line[:80]}")

# 检查 HISTOGRAM bucket 格式
check("Histogram bucket 存在（_bucket 后缀）",
      "_bucket" in metrics_after,
      "未发现 _bucket")


# ---------------------------------------------------------------------------
# 清理
# ---------------------------------------------------------------------------
print("\n🧹  [6] 停止服务器")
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
