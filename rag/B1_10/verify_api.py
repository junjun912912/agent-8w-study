"""
rag/B1_10/verify_api.py — Task B9 FastAPI RAG 接口 验收脚本
=========================================================
验收项（来自 03_task_backlog.md B9）：
  1. rag_api.py 存在且能 import，暴露 FastAPI app 实例
  2. POST /api/ask 正常响应 RAG 答案（JSON 含 answer / grounded / sources）
  3. /docs Swagger UI 可调试（包含 /api/ask 端点定义）
运行：uv run python rag/B1_10/verify_api.py
"""

from __future__ import annotations

import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WEEK01 = ROOT / "rag/B1_10"
PORT = 8767  # 专用端口，避免与 B4 的 8765 冲突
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
    """打印汇总并 sys.exit。"""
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


def _stop(proc):
    """尽力杀掉后台 uvicorn 进程。"""
    if proc is None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=3)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 0. 前置：确保 demo.pdf 存在
# ---------------------------------------------------------------------------
print("\n📂 [0] 前置条件检查")

demo_pdf = WEEK01 / "demo.pdf"
if not demo_pdf.exists():
    from verify_load import _make_demo_pdf  # noqa
    _make_demo_pdf(demo_pdf)
check("demo.pdf 存在", demo_pdf.exists())


# ---------------------------------------------------------------------------
# 1. 文件 & 结构
# ---------------------------------------------------------------------------
print("\n📄 [1] rag_api.py 文件与结构")

api_py = WEEK01 / "rag_api.py"
check("rag/B1_10/rag_api.py 存在", api_py.is_file(), "文件缺失")

if not api_py.exists():
    _summary_exit()

txt = api_py.read_text()

check("rag_api.py 有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")
check("rag_api.py 有 FastAPI 导入", "from fastapi import FastAPI" in txt or "FastAPI(" in txt,
      "未发现 FastAPI")
check("rag_api.py 有 RAGCore 导入", "rag_core" in txt or "RAGCore" in txt,
      "未发现 RAGCore 引用")
check("rag_api.py 有 POST 端点定义", "POST" in txt or "@app.post" in txt or "@router.post" in txt,
      "未发现 POST 端点")
check("rag_api.py 无硬编码密钥",
      not any(kw in txt.lower() for kw in ["api_key=", "sk-xxxxxxxx", "password="]),
      "疑似硬编码密钥")
check("rag_api.py 有 Request / Response Pydantic 模型",
      any(kw in txt for kw in ["BaseModel", "Request", "Response"]),
      "未发现 Pydantic 请求/响应模型")


# ---------------------------------------------------------------------------
# 2. import + FastAPI app 实例
# ---------------------------------------------------------------------------
print("\n🔗 [2] import + FastAPI app 实例化")

sys.path.insert(0, str(ROOT))
try:
    import rag.B1_10.rag_api as api  # noqa: F401
    check("import rag.B1_10.rag_api 成功", True)
except Exception as e:
    check("import rag.B1_10.rag_api 成功", False, str(e))
    _summary_exit()

# 必须有 app
import fastapi as _fapi
app = getattr(api, "app", None)
check("暴露 FastAPI app 实例", app is not None, "未找到 app")
if app is None:
    _summary_exit()

check("app 是 FastAPI 实例", isinstance(app, _fapi.FastAPI), f"type={type(app).__name__}")

# 检查有 /api/ask 路由
routes = [getattr(r, "path", "") for r in app.routes]
api_routes = [r for r in routes if r.startswith("/api")]
check("app 有 /api 前缀路由（/api/ask）", any("/api" in r for r in routes),
      f"api 前缀路由: {api_routes}")


# ---------------------------------------------------------------------------
# 3. 启动服务 + 测试 POST /api/ask
# ---------------------------------------------------------------------------
print("\n🧪 [3] 启动 FastAPI 服务 + POST /api/ask 测试")

proc = None
try:
    proc = subprocess.Popen(
        ["uv", "run", "uvicorn", "week01.rag_api:app",
         "--host", "127.0.0.1", "--port", str(PORT),
         "--log-level", "warning"],
        cwd=str(ROOT),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True,
    )

    import httpx

    # 等待就绪（RAGCore 初始化可能稍慢，给长一点）
    ready = False
    for _ in range(60):
        try:
            r = httpx.get(f"http://127.0.0.1:{PORT}/docs", timeout=1.0)
            if r.status_code == 200:
                ready = True
                break
        except Exception:
            time.sleep(0.2)

    check("uvicorn 服务启动成功（/docs 200）", ready, "60 次轮询内未就绪")

    if not ready:
        _stop(proc)
        _summary_exit()

    # 3a. /docs 可访问
    r = httpx.get(f"http://127.0.0.1:{PORT}/docs", timeout=5.0)
    check("GET /docs 返回 200", r.status_code == 200, f"status={r.status_code}")

    # Swagger UI 从 openapi.json 动态加载路由，所以查 openapi.json
    r = httpx.get(f"http://127.0.0.1:{PORT}/openapi.json", timeout=5.0)
    openapi = r.json()
    paths = openapi.get("paths", {})
    check("/openapi.json 包含 /api/ask 端点定义",
          "/api/ask" in paths,
          f"已注册 paths: {list(paths.keys())}")

    # 3b. POST /api/ask — 文档内问题
    r = httpx.post(
        f"http://127.0.0.1:{PORT}/api/ask",
        json={"question": "what is RAG retrieval augmented generation"},
        timeout=10.0,
    )
    check("POST /api/ask 文档内问题返回 200", r.status_code == 200,
          f"status={r.status_code}, body={r.text[:200]}")

    if r.status_code == 200:
        data = r.json()
        check("响应 JSON 含 answer 字段", "answer" in data, f"keys={list(data.keys())}")
        check("响应 JSON 含 grounded 字段", "grounded" in data, f"keys={list(data.keys())}")
        check("响应 JSON 含 sources 字段", "sources" in data, f"keys={list(data.keys())}")

        answer = str(data.get("answer", "")).lower()
        check("文档内问题 answer 包含 'retrieval'",
              "retrieval" in answer or "检索" in answer,
              f"answer={answer[:120]}")

        # grounded=True
        check("文档内问题 grounded=True", data.get("grounded") is True,
              f"grounded={data.get('grounded')}")

        print(f"       → answer 预览: {str(data.get('answer', ''))[:120]}...")

    # 3c. POST /api/ask — 文档外问题 → 应拒答
    r = httpx.post(
        f"http://127.0.0.1:{PORT}/api/ask",
        json={"question": "who invented pizza"},
        timeout=10.0,
    )
    check("POST /api/ask 文档外问题返回 200", r.status_code == 200,
          f"status={r.status_code}, body={r.text[:200]}")

    if r.status_code == 200:
        data = r.json()
        answer_out = str(data.get("answer", "")).lower()
        refuse_keywords = ["不知道", "not in document", "无法回答", "未提及",
                           "can't find", "cannot find", "文档中没有"]
        is_refuse = any(kw in answer_out for kw in refuse_keywords)
        check("文档外问题触发拒答（拒绝编造）", is_refuse,
              f"answer={answer_out[:160]}")
        check("文档外问题 grounded=False", data.get("grounded") is False,
              f"grounded={data.get('grounded')}")

finally:
    _stop(proc)


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()
