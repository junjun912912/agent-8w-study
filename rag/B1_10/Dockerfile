# ============================================================
# rag/B1_10/Dockerfile — Task B10 容器化 rag_api
# 多阶段构建：builder 装依赖 → runtime 最小镜像
# ============================================================

# ---------- Stage 1: Builder（装依赖） ----------
FROM python:3.11-slim AS builder

WORKDIR /app

# pip 装 uv（绕开 ghcr.io 镜像 + 自带 Python 3.11）
RUN pip install --no-cache-dir uv

# 先拷贝依赖声明 + README（hatchling 打包需要 README.md）
COPY pyproject.toml uv.lock* README.md* ./

# 装依赖 + 创建 .venv
RUN uv sync --frozen --no-dev

# 最后拷贝项目源码
COPY . .

# ---------- Stage 2: Runtime（最小镜像） ----------
FROM python:3.11-slim AS runtime

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    UVICORN_HOST="0.0.0.0" \
    UVICORN_PORT="8001"

# 只从 builder 拷贝 venv + 源码
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app /app

RUN mkdir -p /app/chroma_data

EXPOSE 8001

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8001/health', timeout=3)" \
    || exit 1

CMD ["uvicorn", "rag.B1_10.rag_api:app", "--host", "0.0.0.0", "--port", "8001"]
