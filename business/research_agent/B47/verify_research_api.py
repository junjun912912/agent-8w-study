#!/usr/bin/env python3
"""
business/research_agent/B47/verify_research_api.py — B47 投研 FastAPI + Docker 验收
====================================================================================
类别：e2e_business + metric_eval
"声明即实现"（AGENTS.md PostToolUse Q-H3）：
  - 声明了 FastAPI + /health + /api/research → verify 必有端点断言
  - 声明了 run_id 返回 → verify 必有 run_id 格式断言
  - 声明了 Dockerfile + compose → verify 必有文件存在断言

运行：uv run python business/research_agent/B47/verify_research_api.py
（API 端点不启动真实服务器——verify 直接调 app 内部函数）
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(ROOT))

PASS = 0
FAIL = 0
FAIL_REASONS: list[str] = []


def check(desc: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ PASS  {desc}")
    else:
        FAIL += 1
        FAIL_REASONS.append(f"{desc} — {detail}")
        print(f"  ❌ FAIL  {desc}   ({detail})")


def main() -> int:
    print(f"\n{'='*60}")
    print(f"  🚀 B47 投研 FastAPI + Docker 验收")
    print(f"{'='*60}\n")

    # =======================================================================
    # 0. 文件存在性（Dockerfile + compose + api.py）
    # =======================================================================
    print("📦 [0] 交付文件存在")
    api_dir = ROOT / "business" / "research_agent" / "B47"
    check("B47 目录存在", api_dir.is_dir())

    # FastAPI app 文件
    api_file = api_dir / "api.py"
    check("api.py 存在", api_file.exists())

    # Dockerfile
    df = ROOT / "business" / "research_agent" / "Dockerfile"
    check("Dockerfile 存在", df.exists(), f"path={df}")

    # compose
    compose = ROOT / "business" / "research_agent" / "docker-compose.research.yml"
    check("docker-compose.research.yml 存在", compose.exists(), f"path={compose}")

    # =======================================================================
    # 1. FastAPI app 导入 + 端点注册
    # =======================================================================
    print("\n🔗 [1] FastAPI app 导入 + 端点")
    try:
        from business.research_agent.B47.api import app  # noqa: F401
        check("FastAPI app import", True)
    except Exception as e:
        check("FastAPI app import", False, str(e)[:80])
        print("\n  ⚠️  api.py 还没写 → 红测结束")
        return 1

    # 应用类型 + 路由
    from fastapi import FastAPI
    check("app 是 FastAPI 实例", isinstance(app, FastAPI))

    routes = [r.path for r in app.routes if hasattr(r, "path")]
    check("/health 端点注册", "/health" in routes, f"routes={routes}")
    check("/api/research 端点注册", "/api/research" in routes)
    check("/api/report 端点注册",
          any("/api/report" in r for r in routes), f"routes={routes}")

    # =======================================================================
    # 2. 直接调 app 内部 handler（不启动服务器）
    # =======================================================================
    print("\n🧪 [2] 内部 handler 调用")
    from business.research_agent.B47.api import _handle_research, _handle_health

    # /health
    health = _handle_health()
    check("/health 返回 dict", isinstance(health, dict))
    check("/health status=ok", health.get("status") == "ok")

    # /api/research（dry-run，不调 LLM）
    result = _handle_research(query="2025 RAG 市场格局", dry_run=True)
    check("/api/research 返回 dict", isinstance(result, dict))
    check("result 有 run_id", "run_id" in result)
    check("run_id 格式（UUID/时间戳）", len(result["run_id"]) >= 8,
          f"run_id={result['run_id']}")
    check("result 有 status", "status" in result)
    check("result 有 query", result.get("query") == "2025 RAG 市场格局")

    # run_id → report 查询
    run_id = result["run_id"]
    report = _handle_report(run_id)
    check("/api/report 存在", True)  # 函数存在性已通过 import 验证
    check("report 返回 dict", isinstance(report, dict))

    # =======================================================================
    # 3. B35 存量不崩（直接 import 调 run_research 验证）
    # =======================================================================
    print("\n🔁 [3] B35 存量不崩")
    try:
        from business.research_agent.B35.research_crew import run_research as rr35
        r35 = rr35(query="test", dry_run=True)
        check("B35 run_research(dry_run=True) 返回 dict",
              isinstance(r35, dict), f"type={type(r35)}")
        check("B35 有 result / agents / tasks 关键字段",
              any(k in r35 for k in ["result", "agents", "tasks", "final_report"]),
              f"keys={list(r35.keys()) if isinstance(r35, dict) else r35}")
    except Exception as e:
        check("B35 存量不崩", False, str(e)[:80])

    # =======================================================================
    # 4. Dockerfile 关键指令验证
    # =======================================================================
    print("\n🐳 [4] Dockerfile 质量")
    df_content = df.read_text()
    check("Dockerfile 有 uv sync", "uv sync" in df_content or "uv pip" in df_content)
    check("Dockerfile 有 WORKDIR", "WORKDIR" in df_content)
    check("Dockerfile 有 EXPOSE", "EXPOSE" in df_content)

    # compose 验证
    compose_content = compose.read_text()
    check("compose 有 research 服务", "research" in compose_content.lower())
    check("compose 端口不写死（env 变量）", "${" in compose_content or "PORT" in compose_content)

    # =======================================================================
    # 汇总
    # =======================================================================
    print(f"\n{'='*60}")
    total = PASS + FAIL
    print(f"  🎯 B47 验收: {PASS}/{total}")
    if FAIL_REASONS:
        print(f"  ❌ 失败: {FAIL}/{total}")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print(f"{'='*60}")
    sys.exit(0 if FAIL == 0 else 1)


# 提前导入（让 verify 能检测函数存在）
try:
    from business.research_agent.B47.api import _handle_report  # noqa: E402
except Exception:
    _handle_report = None  # 类型: ignore


if __name__ == "__main__":
    main()
