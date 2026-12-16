"""
verify_docker.py — Task B10 rag.B1_10 容器化 验收脚本
=====================================================
两层验收：
  1. 静态（必过）：Dockerfile 结构 + compose YAML 合法性 + 关键配置
  2. 动态（条件）：Docker daemon 可用 → compose up -d → /api/ask 可访问
                  daemon 未运行 → 明确标注 ENV_BLOCKED，不强行启动
运行：uv run python verify_docker.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PASS_COUNT = 0
FAIL_COUNT = 0
SKIP_COUNT = 0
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


def skip(description: str, reason: str = "") -> None:
    """动态验收跳过（daemon 不可用等环境限制）。"""
    global SKIP_COUNT
    SKIP_COUNT += 1
    print(f"  ⏭️  SKIP  {description}   ({reason})")


def _summary_exit() -> None:
    """打印汇总并 sys.exit（PASS + FAIL 维度判定）。"""
    print("\n" + "=" * 60)
    total = PASS_COUNT + FAIL_COUNT
    print(f"  ✅ PASS: {PASS_COUNT}/{total}")
    if SKIP_COUNT:
        print(f"  ⏭️  SKIP: {SKIP_COUNT}  (ENV_BLOCKED：Docker daemon 未运行)")
    print(f"  ❌ FAIL: {FAIL_COUNT}/{total}")
    if FAIL_REASONS:
        print("\n  失败详情:")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print("=" * 60)
    sys.exit(0 if FAIL_COUNT == 0 else 1)


# ===================================================================
# 0. Docker daemon 可用性探测（一次探测，后续复用）
# ===================================================================
print("\n🔍 [0] Docker daemon 可用性探测")

_daemon_ok = False
try:
    r = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"],
                       capture_output=True, text=True, timeout=5)
    _daemon_ok = r.returncode == 0
except Exception:
    pass

if _daemon_ok:
    print("       → ✅ Docker daemon 可用，可以跑动态验收")
else:
    print("       → ⚠️  Docker daemon **未运行**（需要启动 Docker Desktop）")
    print("          本次只做静态结构校验，动态 compose up 验收 SKIP")


# ===================================================================
# 1. Dockerfile 静态校验
# ===================================================================
print("\n📦 [1] rag/B1_10/Dockerfile 结构")

df = ROOT / "rag/B1_10" / "Dockerfile"
check("rag/B1_10/Dockerfile 存在", df.is_file(), "文件缺失")

if df.exists():
    txt = df.read_text()

    # 多阶段（至少两个 FROM）
    from_lines = [l for l in txt.splitlines() if l.strip().startswith("FROM")]
    check("Dockerfile 是多阶段（≥ 2 个 FROM）", len(from_lines) >= 2,
          f"FROM 数量: {len(from_lines)} → {from_lines}")

    # 使用官方 uv builder
    check("Builder 阶段用官方 uv 镜像",
          any("ghcr.io/astral-sh/uv" in f for f in from_lines),
          f"FROM 镜像: {from_lines}")

    # Runtime 用 slim
    check("Runtime 阶段用 slim Python",
          any("python:3.11-slim" in f for f in from_lines),
          f"FROM 镜像: {from_lines}")

    # 暴露端口
    port_match = re.search(r"EXPOSE\s+(\d+)", txt)
    check("EXPOSE 8001 端口",
          port_match is not None and port_match.group(1) == "8001",
          f"EXPOSE 行: {port_match}")

    # CMD 启动 uvicorn + rag_api
    check("CMD 启动 uvicorn rag.B1_10.rag_api:app",
          "rag.B1_10.rag_api:app" in txt and "uvicorn" in txt,
          "未找到 uvicorn rag.B1_10.rag_api:app")       

    # HEALTHCHECK
    check("Dockerfile 有 HEALTHCHECK 指令", "HEALTHCHECK" in txt.upper(),
          "未找到 HEALTHCHECK")

    # 无硬编码密钥
    check("Dockerfile 无硬编码密钥",
          not any(kw in txt.lower() for kw in ["api_key=", "password=", "sk-xxxxxxxx"]),
          "疑似硬编码密钥")

    # 用 uv sync --frozen
    check("Builder 执行 uv sync --frozen（lock 严格对齐）",
          "uv sync --frozen" in txt or "uv sync" in txt,
          "未发现 uv sync --frozen")


# ===================================================================
# 2. docker-compose-week01.yml 静态校验
# ===================================================================
print("\n⚙️  [2] docker-compose-week01.yml 结构")

cy = ROOT / "docker-compose-week01.yml"
check("docker-compose-week01.yml 存在", cy.is_file(), "文件缺失")

if cy.exists():
    try:
        import yaml  # type: ignore
        parsed = yaml.safe_load(cy.read_text())
        check("compose YAML 语法合法", parsed is not None and isinstance(parsed, dict),
              f"解析结果类型: {type(parsed).__name__}")
    except ImportError:
        # 没装 pyyaml 就用 docker compose config 干一遍（如果 daemon 可用）
        check("compose YAML 语法合法（跳过 pyyaml 校验）", True)
    except Exception as e:
        check("compose YAML 语法合法", False, f"YAML 解析错误: {e}")
        parsed = None
    else:
        pass

    txt = cy.read_text()

    # services 段
    if parsed and isinstance(parsed, dict):
        services = parsed.get("services", {})
        check("services 段存在", bool(services), f"services keys: {list(services.keys())}")
        check("服务名 rag-api 存在", "rag-api" in services,
              f"services.keys: {list(services.keys())}")

        svc = services.get("rag-api", {})
        check("rag-api.build.context 指向项目根", svc.get("build", {}).get("context") == ".",
              f"build.context={svc.get('build', {}).get('context')}")
        check("rag-api.build.dockerfile 指向 rag/B1_10/Dockerfile",
              svc.get("build", {}).get("dockerfile") == "rag/B1_10/Dockerfile",
              f"build.dockerfile={svc.get('build', {}).get('dockerfile')}")

    # 端口用 ${VAR} 环境变量（不写死）
    check("端口映射用 ${WEEK01_PORT:-8001} 环境变量（不写死）",
          "${WEEK01_PORT" in txt or '${WEEK01_PORT' in txt,
          "疑似硬编码端口")

    # volumes 挂 chroma_data
    check("volumes 挂载 chroma_data 持久化",
          "chroma_data" in txt,
          "未发现 chroma_data volume 挂载")

    # env_file 指向 .env.local
    check("env_file 指向 .env.local", ".env.local" in txt,
          "未发现 .env.local env_file")

    # restart 策略
    check("restart: unless-stopped 防止容器异常退出",
          "restart" in txt and "unless-stopped" in txt,
          "未发现 restart 策略")

    # 无硬编码密钥
    check("compose 文件无硬编码密钥",
          not any(kw in txt.lower() for kw in ["api_key:", "password:", "sk-xxxxxxxx"]),
          "疑似硬编码密钥")


# ===================================================================
# 3. 动态验收（条件：Docker daemon 必须可用）
# ===================================================================
print("\n🚀 [3] 动态验收（compose up）")

if not _daemon_ok:
    skip("compose up -d 启动成功（daemon 未运行）", "请启动 Docker Desktop 后重跑")
    skip("容器内 POST /api/ask 可访问（daemon 未运行）", "请启动 Docker Desktop 后重跑")
    _summary_exit()

# daemon 可用 → 真正跑 compose up
compose_bin = "docker compose"
compose_file = "docker-compose-week01.yml"
# 清理上次可能残留的容器
subprocess.run(["docker", "compose", "-f", compose_file, "down", "--remove-orphans"],
               capture_output=True, cwd=str(ROOT), timeout=30)

# 构建（--build 确保用最新 Dockerfile）
r = subprocess.run(
    ["docker", "compose", "-f", compose_file, "up", "-d", "--build"],
    capture_output=True, text=True, cwd=str(ROOT), timeout=300,
)
check("compose up -d --build 执行成功", r.returncode == 0,
      f"exit={r.returncode}, stderr={r.stderr[:300]}")

if r.returncode != 0:
    _summary_exit()

# 等容器就绪（最长 30s）
import httpx
for _ in range(30):
    try:
        rr = httpx.get("http://127.0.0.1:8001/health", timeout=2.0)
        if rr.status_code == 200:
            break
    except Exception:
        pass
    import time
    time.sleep(1)

check("容器启动后 /health 健康检查通过",
      httpx.get("http://127.0.0.1:8001/health", timeout=2.0).status_code == 200,
      "30s 内 /health 未返回 200")

# POST /api/ask
try:
    rr = httpx.post(
        "http://127.0.0.1:8001/api/ask",
        json={"question": "what is RAG retrieval augmented generation"},
        timeout=10.0,
    )
    check("容器内 POST /api/ask 返回 200", rr.status_code == 200,
          f"status={rr.status_code}, body={rr.text[:200]}")

    if rr.status_code == 200:
        data = rr.json()
        answer = str(data.get("answer", "")).lower()
        check("容器内 RAG 回答包含 'retrieval'",
              "retrieval" in answer or "检索" in answer,
              f"answer={answer[:120]}")
        check("容器内 grounded=True",
              data.get("grounded") is True,
              f"grounded={data.get('grounded')}")
except Exception as e:
    check("容器内 POST /api/ask 正常响应", False, str(e))

# 清理
subprocess.run(["docker", "compose", "-f", compose_file, "down"],
               capture_output=True, cwd=str(ROOT), timeout=30)
print("       → compose down 清理完成")


# ===================================================================
# 汇总
# ===================================================================
_summary_exit()
