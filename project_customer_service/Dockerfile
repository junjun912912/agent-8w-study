# =============================================================================
# B34 Customer Service API Dockerfile
# =============================================================================
# 多阶段：builder（uv sync）→ runtime（复制 .venv + 代码）
# =============================================================================
FROM python:3.11-slim AS builder

WORKDIR /app

RUN pip install --no-cache-dir uv

# 先复制依赖文件（利用 docker layer cache）
COPY pyproject.toml uv.lock* ./

RUN uv sync --frozen --no-dev

# --- runtime ---
FROM python:3.11-slim AS runtime

WORKDIR /app

# 复制 .venv
COPY --from=builder /app/.venv /app/.venv

# 复制代码（项目根结构需要）
COPY . /app/

ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONPATH="/app"
ENV PYTHONDONTWRITEBYTECODE=1

EXPOSE 8030

CMD ["uv", "run", "python", "-m", "project_customer_service.app.api"]
