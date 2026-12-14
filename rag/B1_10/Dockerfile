# ============================================================
# week01/Dockerfile — Task B10 容器化 rag_api
# 多阶段构建：builder 装依赖 → runtime 最小镜像
# 设计原则：
#   1. 使用官方 uv 镜像作为 builder（Python 3.11 + uv）
#   2. runtime 用 python:3.11-slim，镜像体最小化
#   3. 只拷贝运行必需文件，chroma_data 运行时 volumes 挂载
#   4. 无硬编码密钥，端口用环境变量注入
# ============================================================

# ---------- Stage 1: Builder（装依赖 + 构建） ----------
FROM ghcr.io/astral-sh/uv:latest AS builder

# 工作目录
WORKDIR /app

# 先拷贝依赖声明（利用 Docker 层缓存）
COPY pyproject.toml uv.lock* ./

# 安装所有依赖到 .venv（同步依赖 + 项目自身 editable）
# --frozen 确保严格按 lock 安装，不做版本漂移
RUN uv sync --frozen

# 再拷贝项目源码
COPY week01 ./week01
COPY utils ./utils
COPY .env.example .env.example

# ---------- Stage 2: Runtime（最小镜像） ----------
FROM python:3.11-slim AS runtime

WORKDIR /app

# 环境变量（防 pyc + 缓冲，加速启动）
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    UVICORN_HOST="0.0.0.0" \
    UVICORN_PORT="8001"

# 从 builder 拷贝整个虚拟环境 + 项目文件
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/week01 /app/week01
COPY --from=builder /app/utils /app/utils
COPY --from=builder /app/.env.example /app/.env.example

# chroma_data 目录运行时由 docker-compose volume 挂载，这里先创建占位
RUN mkdir -p /app/chroma_data

# 暴露端口（docker-compose 也会映射）
EXPOSE 8001

# 健康检查（容器启动后 uvicorn 就绪 → /health 返回 200）
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8001/health', timeout=3)" \
    || exit 1

# 启动命令
CMD ["uvicorn", "week01.rag_api:app", "--host", "0.0.0.0", "--port", "8001"]
