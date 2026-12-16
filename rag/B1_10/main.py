"""
rag/B1_10/main.py — Task B4 FastAPI Hello Demo
============================================
功能：
    - 基础 FastAPI 应用骨架
    - 3 个业务端点：/hello /greet/{name} /items
    - 其中 /items 的 Query 参数 limit 带整数校验，演示 FastAPI 自动 422 行为
运行：uv run uvicorn rag.B1_10.main:app --reload --port 8000
打开：http://localhost:8000/docs
"""

from __future__ import annotations

from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel


# ---------------------------------------------------------------------------
# FastAPI 应用实例
# ---------------------------------------------------------------------------
app = FastAPI(
    title="Agent-8W-Study Week01 — FastAPI Hello Demo",
    description="Task B4 交付物：基础 FastAPI 骨架 + 参数校验演示",
    version="0.1.0",
)


# ---------------------------------------------------------------------------
# Pydantic 请求模型（演示 BaseModel 校验）
# ---------------------------------------------------------------------------
class HelloResponse(BaseModel):
    message: str
    version: str = "0.1.0"


class GreetResponse(BaseModel):
    name: str
    greeting: str


# ---------------------------------------------------------------------------
# 端点 1：GET /hello — 最简单的健康检查
# ---------------------------------------------------------------------------
@app.get("/hello", response_model=HelloResponse, summary="健康检查")
def hello() -> HelloResponse:
    """返回简单的 hello world，验证服务存活。"""
    return HelloResponse(message="Hello from agent-8w-study week01!")


# ---------------------------------------------------------------------------
# 端点 2：GET /greet/{name} — 路径参数校验（自动返回 422）
# ---------------------------------------------------------------------------
@app.get("/greet/{name}", response_model=GreetResponse, summary="带路径参数的问候")
def greet(name: str) -> GreetResponse:
    """对指定名字说你好，演示路径参数自动校验。"""
    safe_name = name.strip()
    if not safe_name:
        raise HTTPException(status_code=400, detail="name 不能为空")
    if len(safe_name) > 64:
        raise HTTPException(status_code=400, detail="name 过长（>64）")
    return GreetResponse(name=safe_name, greeting=f"你好，{safe_name}!")


# ---------------------------------------------------------------------------
# 端点 3：GET /items — 带整数 Query 参数的端点（参数校验核心演示）
# ---------------------------------------------------------------------------
@app.get("/items", summary="带必填整数参数的示例端点")
def list_items(
    page: int = Query(..., ge=1, le=100, description="页码，必填，1~100"),
    size: int = Query(..., ge=1, le=50, description="每页条数，必填，1~50"),
    keyword: Optional[str] = Query(None, min_length=1, max_length=64, description="可选关键词"),
) -> dict:
    """
    返回模拟 item 列表。

    参数规则：
      - page / size：整数 + 范围约束（FastAPI 自动返回 422 对非法值）
      - keyword：可选字符串，最长 64

    这个端点专门用于 verify 脚本的「参数校验生效」判定：
    不传 page / size 或传非整数，FastAPI 自动返回 HTTP 422。
    """
    items = [
        {"id": i, "name": f"item-{i}", "page": page, "size": size}
        for i in range(1, min(size, 50) + 1)
    ]
    result = {"page": page, "size": size, "keyword": keyword, "items": items}
    return result


# ---------------------------------------------------------------------------
# 应用启动入口（方便直接 python week01/main.py 跑起来）
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn

    uvicorn.run("week01.main:app", host="127.0.0.1", port=8000, reload=true)
