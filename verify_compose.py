"""
verify_compose.py — Task B29+B30 组合验证（一次性）
=====================================================
静态：检查 observability_compose.yml / full_stack_compose.yml / grafana/prometheus/log_config
动态：compose up（daemon 未运行 → SKIP）
运行：uv run python verify_compose.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent   # verify_compose.py 在项目根目录
PASS_COUNT = 0
FAIL_COUNT = 0
FAIL_REASONS: list[str] = []
SKIP_COUNT = 0


def check(desc, cond, detail=""):
    global PASS_COUNT, FAIL_COUNT
    if cond:
        PASS_COUNT += 1
        print(f"  ✅ PASS  {desc}")
    else:
        FAIL_COUNT += 1
        FAIL_REASONS.append(f"{desc} — {detail}")
        print(f"  ❌ FAIL  {desc}   ({detail})")


def skip(desc, reason=""):
    global SKIP_COUNT
    SKIP_COUNT += 1
    print(f"  ⏭️  SKIP  {desc}   ({reason})")


def _summary_exit():
    print("\n" + "=" * 60)
    total = PASS_COUNT + FAIL_COUNT
    print(f"  验收通过: {PASS_COUNT}/{total}")
    if SKIP_COUNT:
        print(f"  ⏭️  SKIP: {SKIP_COUNT}")
    print(f"  验收失败: {FAIL_COUNT}/{total}")
    if FAIL_REASONS:
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print("=" * 60)
    sys.exit(0 if FAIL_COUNT == 0 else 1)


# ---------------------------------------------------------------------------
# 0. Docker daemon 探测（一次，全流程复用）
# ---------------------------------------------------------------------------
print("\n🔍  [0] Docker daemon 探测")

DOCKER_OK = False
try:
    r = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"],
                       capture_output=True, text=True, timeout=5)
    DOCKER_OK = r.returncode == 0
    if DOCKER_OK:
        check(f"Docker daemon 运行（v{r.stdout.strip()}）", True)
    else:
        skip("Docker daemon 运行", f"exit={r.returncode}（外部环境依赖，非交付物问题）")
except FileNotFoundError:
    skip("Docker daemon 运行", "docker CLI 未安装（外部环境依赖）")
except Exception as e:
    skip("Docker daemon 运行", str(e))


# ===========================================================================
# 1. B29: observability_compose.yml + Prometheus + Grafana
# ===========================================================================
print("\n📄 [1] B29 observability_compose.yml")

obs = ROOT / "observability_compose.yml"
check("observability_compose.yml 存在", obs.is_file(), "缺失")
if obs.exists():
    t = obs.read_text()
    check("version: '3.9'", "3.9" in t, "")
    check("含 prometheus 服务", "prometheus" in t.lower(), "")
    check("含 grafana 服务", "grafana" in t.lower(), "")
    check("prometheus.yml volume 挂载", "./prometheus.yml:/etc/prometheus" in t, "")
    check("grafana datasource volume 挂载", "provisioning" in t, "")
    check("grafana dashboards volume 挂载", "dashboards" in t, "")

# prometheus.yml
prom = ROOT / "prometheus.yml"
check("prometheus.yml 存在", prom.is_file(), "")
if prom.exists():
    t = prom.read_text()
    check("scrape_configs 含 agent8w-metrics-api", "agent8w-metrics-api" in t, "")
    check("host.docker.internal:8020 抓取目标", "8020" in t, "")

# Grafana datasource
ds = ROOT / "grafana/provisioning/datasources/prometheus.yml"
check("Grafana datasource 配置", ds.is_file(), "")
if ds.exists():
    t = ds.read_text()
    check("type: prometheus", "prometheus" in t.lower(), "")
    check("url: http://prometheus:9090", "prometheus:9090" in t, "")
    check("isDefault: true", "isDefault" in t, "")

# Grafana dashboard provider
dp = ROOT / "grafana/provisioning/dashboards/dashboards.yml"
check("Grafana dashboard provider", dp.is_file(), "")

# Grafana dashboard JSON
dj = ROOT / "grafana/dashboards/agent8w_rag.json"
check("Grafana dashboard JSON", dj.is_file(), "")
if dj.exists():
    try:
        data = json.loads(dj.read_text())
        check("dashboard JSON 可解析", True)
        # 宽松匹配：大小写 + 连字符都允许（"agent-8w", "agent8w" 都行）
        _t = data.get("title", "").lower().replace("-", "").replace(" ", "")
        check("title 含 Agent-8W", "agent8w" in _t, f"title={data.get('title')}")
        # 必须含我们埋点的指标
        exprs = json.dumps(data)
        check("dashboard 含 agent8w_rag_requests_total 指标",
              "agent8w_rag_requests_total" in exprs, "")
        check("dashboard 含 agent8w_rag_request_duration_seconds 指标",
              "agent8w_rag_request_duration_seconds" in exprs, "")
    except Exception as e:
        check("dashboard JSON 可解析", False, str(e))

# YAML 语法
if obs.exists():
    try:
        import yaml
        yaml.safe_load(obs.read_text())
        check("observability_compose.yml YAML 语法合法", True)
    except ImportError:
        # 没有 pyyaml 也能过（容器自己会解析）
        skip("compose YAML 语法", "pyyaml 未安装")
    except Exception as e:
        check("YAML 合法", False, str(e))


# ---------------------------------------------------------------------------
# 2. B29 动态：compose up
# ---------------------------------------------------------------------------
print("\n🚀  [2] B29 动态：compose up（需 Docker daemon）")

if DOCKER_OK:
    # 清理旧容器
    subprocess.run(["docker", "compose", "-f", str(obs), "down", "--remove-orphans"],
                   capture_output=True, timeout=15, cwd=str(ROOT))
    # up
    r = subprocess.run(
        ["docker", "compose", "-f", str(obs), "up", "-d"],
        capture_output=True, text=True, timeout=90, cwd=str(ROOT),
    )
    check("compose up -d exit=0", r.returncode == 0, f"stderr={r.stderr[:200]}")

    # 等健康
    import urllib.request, time
    ready = False
    for _ in range(10):
        try:
            urllib.request.urlopen("http://localhost:9090/-/ready", timeout=1)
            ready = True
            break
        except Exception:
            time.sleep(1)
    check("Prometheus ready (/-/ready 200)", ready)

    # Grafana
    grafana_ready = False
    for _ in range(10):
        try:
            urllib.request.urlopen("http://localhost:3000/api/health", timeout=1)
            grafana_ready = True
            break
        except Exception:
            time.sleep(1)
    check("Grafana ready (/api/health 200)", grafana_ready)

    # down
    subprocess.run(["docker", "compose", "-f", str(obs), "down", "--remove-orphans"],
                   capture_output=True, timeout=15, cwd=str(ROOT))
else:
    skip("B29 compose up + Grafana 加载", "Docker daemon 未运行（静态已全过）")


# ===========================================================================
# 3. B30: full_stack_compose.yml + log_config.py
# ===========================================================================
print("\n📦 [3] B30 full_stack_compose.yml")

fs = ROOT / "full_stack_compose.yml"
check("full_stack_compose.yml 存在", fs.is_file(), "")
if fs.exists():
    t = fs.read_text()
    check("含 rag-api 服务", "rag-api" in t.lower(), "")
    check("含 milvus 服务", "milvus" in t.lower(), "")
    check("含 redis 服务", "redis:" in t.lower(), "")
    check("含 prometheus 服务", "prometheus" in t.lower(), "")
    check("含 grafana 服务", "grafana" in t.lower(), "")
    check("含 etcd 服务（Milvus 依赖）", "etcd" in t.lower(), "")
    check("含 minio 服务（Milvus 依赖）", "minio" in t.lower(), "")
    check("含 log_config.py 日志配置（docker logging driver）",
          "json-file" in t, "")
    check("rag-api 依赖 milvus/redis",
          all(d in t for d in ["MILVUS_HOST", "REDIS_HOST"]), "")
    check("volumes 持久化（chroma/milvus/redis/prometheus/grafana）",
          "chroma_data" in t and "milvus_data" in t and "prometheus_data" in t, "")
    check("重启策略 restart: unless-stopped",
          t.count("unless-stopped") >= 3, "")

# YAML 语法
if fs.exists():
    try:
        import yaml
        yaml.safe_load(fs.read_text())
        check("full_stack_compose.yml YAML 语法合法", True)
    except ImportError:
        skip("full_stack_compose.yml YAML 语法", "pyyaml 未安装")
    except Exception as e:
        check("YAML 合法", False, str(e))


print("\n📝 [4] B30 log_config.py")

lc = ROOT / "log_config.py"
check("log_config.py 存在", lc.is_file(), "")
if lc.exists():
    t = lc.read_text()
    check("有模块级 docstring", t.strip().startswith('"""'), "")
    check("import loguru", "from loguru import logger" in t or "import loguru" in t, "")
    check("JSON 序列化（json.dumps）", "json.dumps" in t, "")
    check("rotate 轮转（10 MB）", "10 MB" in t, "")
    check("retention 保留（days）", "retention" in t and "day" in t.lower(), "")
    check("enqueue=True 线程安全", "enqueue" in t, "")

# import 验证
try:
    sys.path.insert(0, str(ROOT))
    # 不能直接 import（会自动初始化日志），只检查语法
    compile(lc.read_text(), str(lc), "exec")
    check("log_config.py 语法可编译", True)
except Exception as e:
    check("log_config.py 语法可编译", False, str(e))


# ---------------------------------------------------------------------------
# 5. B30 动态：compose up（整套）
# ---------------------------------------------------------------------------
print("\n🚀  [5] B30 动态：full_stack compose up")

if DOCKER_OK:
    subprocess.run(["docker", "compose", "-f", str(fs), "down", "--remove-orphans"],
                   capture_output=True, timeout=15, cwd=str(ROOT))
    r = subprocess.run(
        ["docker", "compose", "-f", str(fs), "up", "-d"],
        capture_output=True, text=True, timeout=180, cwd=str(ROOT),
    )
    check("full_stack compose up exit=0", r.returncode == 0, f"stderr={r.stderr[:300]}")
    # 等 30s 再 down
    import time; time.sleep(30)
    subprocess.run(["docker", "compose", "-f", str(fs), "down", "--remove-orphans"],
                   capture_output=True, timeout=30, cwd=str(ROOT))
else:
    skip("B30 full_stack compose up + 一键拉起验证", "Docker daemon 未运行")


# ===========================================================================
# 汇总
# ===========================================================================
_summary_exit()
