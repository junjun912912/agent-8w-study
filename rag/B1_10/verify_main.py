"""
rag/B1_10/verify_main.py — Task B4 FastAPI hello demo 验收脚本
===========================================================
验收项：
  1. main.py 存在且能被导入
  2. FastAPI 应用实例存在（app = FastAPI(...)）
  3. /docs 端点自动生成（Swagger UI）
  4. 示例端点可访问、返回正确 JSON
  5. 参数校验生效（Pydantic 模型 / Query 参数校验）
运行：uv run python rag/B1_10/verify_main.py
"""

from __future__ import annotations

import importlib
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WEEK01 = ROOT / "rag/B1_10"
PASS_COUNT = 0
FAIL_COUNT = 0
FAIL_REASONS: list[str] = []


def check(description: str, condition: bool, detail: str = "") -> None:
    """单条验收项判定。"""
    global PASS_COUNT, FAIL_COUNT
    if condition:
        PASS_COUNT += 1
        print(f"  ✅ PASS  {description}")
    else:
        FAIL_COUNT += 1
        FAIL_REASONS.append(f"{description} — {detail}")
        print(f"  ❌ FAIL  {description}   ({detail})")


def _stop_proc(proc):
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


# ---------------------------------------------------------------------------
# 1. main.py 存在 & 可导入
# ---------------------------------------------------------------------------
print("\n📄 [1] main.py 存在性与可导入性")

main_py = WEEK01 / "main.py"
check("rag/B1_10/main.py 存在", main_py.is_file(), "文件缺失")

if not main_py.exists():
    _summary_exit()

# 有 docstring / 头部注释
txt = main_py.read_text()
check("main.py 文件头部有模块注释",
      txt.strip().startswith(('"""', '#')),
      "建议添加模块级 docstring 说明用途")

check("main.py 无硬编码密钥",
      not any(kw in txt.lower() for kw in ["password=", "api_key=", "sk-xxxxxxxx"]),
      "疑似硬编码密钥")

# 能被 import
sys.path.insert(0, str(ROOT))
try:
    import rag.B1_10.main as main_mod  # noqa: F401
    check("import rag.B1_10.main 成功", True)
except Exception as e:
    check("import rag.B1_10.main 成功", False, str(e))
    _summary_exit()


# ---------------------------------------------------------------------------
# 2. FastAPI app 实例 & 关键端点
# ---------------------------------------------------------------------------
print("\n🏗️  [2] FastAPI app 实例 & 端点结构")

try:
    from rag.B1_10.main import app  # type: ignore
except Exception as e:
    check("week01.main.app 可访问", False, str(e))
    _summary_exit()

import fastapi as _fastapi
check("app 是 FastAPI 实例", isinstance(app, _fastapi.FastAPI),
      f"实际类型: {type(app).__name__}")

# 检查是否注册了路由
routes = [getattr(r, "path", None) for r in app.routes]
routes = [r for r in routes if r is not None]

print(f"       → 已注册路由: {routes}")

# 必须有 /docs（FastAPI 默认）
check("FastAPI 默认 /docs 路由存在（Swagger UI）",
      "/docs" in routes or any("docs" in str(r) for r in routes),
      f"未找到 /docs 路由（已注册: {routes}）")

# 至少有 1 个业务端点
_builtin = {"/docs", "/openapi.json", "/redoc"}
custom_routes = [r for r in routes if r not in _builtin]
check("至少有 1 个业务端点（非 /docs /openapi /redoc）",
      len(custom_routes) >= 1,
      f"业务端点数: {len(custom_routes)}")


# ---------------------------------------------------------------------------
# 3. 参数校验：启动服务 + 构造请求验证
# ---------------------------------------------------------------------------
print("\n🧪 [3] 启动 FastAPI 服务 + 端点功能验证")

test_route = custom_routes[0] if custom_routes else None
if test_route is None:
    check("有可测试的业务端点", False, "无业务端点可测")
    _summary_exit()

# 启动 uvicorn 到后台
PORT = 8765
proc = None
try:
    proc = subprocess.Popen(
        ["uv", "run", "uvicorn", "rag.B1_10.main:app",
         "--host", "127.0.0.1", "--port", str(PORT),
         "--log-level", "warning"],
        cwd=str(ROOT),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True,
    )

    import httpx

    # 等待服务就绪
    ready = False
    for _ in range(30):
        try:
            r = httpx.get(f"http://127.0.0.1:{PORT}/docs", timeout=1.0)
            if r.status_code == 200:
                ready = True
                break
        except Exception:
            time.sleep(0.2)

    check("uvicorn 服务启动成功（/docs 返回 200）", ready, "30 次轮询内未就绪")
    if not ready:
        _stop_proc(proc)
        _summary_exit()

    # 3a. /docs 端点可访问
    r = httpx.get(f"http://127.0.0.1:{PORT}/docs", timeout=5.0)
    check("GET /docs 返回 200", r.status_code == 200, f"status={r.status_code}")
    check("/docs 页面包含 Swagger UI 标识",
          "swagger" in r.text.lower() or "Swagger UI" in r.text,
          "响应体中未见 Swagger UI 标识")

    # 3b. /openapi.json 可访问
    r = httpx.get(f"http://127.0.0.1:{PORT}/openapi.json", timeout=5.0)
    check("GET /openapi.json 返回 200", r.status_code == 200, f"status={r.status_code}")
    openapi = r.json()
    check("/openapi.json 包含 info.title",
          "info" in openapi and "title" in openapi["info"],
          "info.title 缺失")

    # 3c. 业务端点正常响应
    r = httpx.get(f"http://127.0.0.1:{PORT}{test_route}", timeout=5.0)
    check(f"GET {test_route} 返回 200", r.status_code == 200,
          f"status={r.status_code}, body={r.text[:200]}")

    # 3d. 参数校验：优先找带必填 query 参数的端点 → 不传即返回 422
    # 路径参数（path param）无法"不传"，所以只测 query 参数端点
    param_endpoint = None
    if "paths" in openapi:
        # 第一轮：优先带必填 query 参数的端点
        for path, methods in openapi["paths"].items():
            for method, spec in methods.items():
                if not isinstance(spec, dict):
                    continue
                params = spec.get("parameters", [])
                has_required_query = any(
                    isinstance(p, dict) and p.get("in") == "query" and
                    (p.get("required") is True or
                     (isinstance(p.get("schema"), dict) and
                      p["schema"].get("type") in ("integer", "number", "string")))
                    for p in params
                )
                if has_required_query and method in ("get", "post", "put"):
                    param_endpoint = (method.upper(), path, "query")
                    break
            if param_endpoint:
                break

    if param_endpoint:
        method, path_tmpl, _kind = param_endpoint
        check(f"找到带必填参数的端点 {method} {path_tmpl}", True)

        # 路径参数占位符仍需替换（{name} → 1），但不传 query 参数
        import re as _re
        path_replaced = _re.sub(r"\{(\w+)\}", r"1", path_tmpl)
        url = f"http://127.0.0.1:{PORT}{path_replaced}"

        try:
            r = httpx.request(method.lower(), url, timeout=5.0)
            check(f"{method} {path_tmpl} 不传必填 query 参数时返回 422",
                  r.status_code == 422,
                  f"status={r.status_code}（FastAPI 参数校验应返回 422）")
        except Exception as e:
            check(f"{method} {path_tmpl} 参数校验生效", False, str(e))
    else:
        txt = main_py.read_text()
        has_param_validation = bool(re.search(
            r'(Query\(|Path\(|Body\(|BaseModel|pydantic)', txt
        ))
        check("main.py 体现了参数校验（Query/Path/Body/BaseModel）",
              has_param_validation,
              "main.py 应包含至少一处参数校验代码")

finally:
    _stop_proc(proc)


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()
