# B47 投研系统 Dockerfile
# 多阶段构建：builder 装依赖，runtime 最小化镜像

FROM python:3.11-slim AS builder

# uv 安装
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

# 只复制依赖声明（利用 Docker 缓存）
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# ===========================================================================
FROM python:3.11-slim AS runtime

# uv + python path
ENV PATH="/usr/local/bin:/app/.venv/bin:$PATH"
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

# 复制 venv + 源码
COPY --from=builder /app/.venv .venv
COPY . .

# 端口走 env（02_spec.md §5）
ARG RESEARCH_PORT=8001
ENV RESEARCH_PORT=${RESEARCH_PORT}

EXPOSE ${RESEARCH_PORT}

CMD ["uv", "run", "python", "-m", "business.research_agent.B47.api"]
