# agent-8w-study

> AI Agent & RAG 全链路学习项目 · 从 Naive RAG 到 Multi-Agent 简历级项目

---

## 📖 项目简介

本项目是一个系统性的 AI Agent 学习计划，覆盖从基础 RAG（检索增强生成）到多智能体协作的完整技术栈。分为 **8 周**递进式模块，最终产出两个简历级完整项目。

### 技术栈

| 类别 | 技术 |
|------|------|
| 语言 | Python 3.11 |
| 包管理 | uv（禁止 pip） |
| Agent 框架 | LangChain ≥1.0、LangGraph、AutoGen、CrewAI |
| 向量库 | Chroma（本地）、Milvus（容器） |
| Web 服务 | FastAPI + Uvicorn |
| 缓存 | Redis |
| 可观测 | Prometheus、LangSmith、loguru |
| 容器 | Docker + Docker Compose v2 |

### 目录结构

```
agent-8w-study/
├── utils/              # 全局公共工具（日志、env加载、重试、输入清洗）
├── week01/             # Naive RAG + FastAPI
├── week02/             # Advanced RAG（HyDE、混合检索、RAGAs、Milvus）
├── week03/             # Agent ToolCall / Memory / LangGraph
├── week04/             # 性能优化、缓存、批处理、压测
├── week05/             # 可观测：Prometheus、LangSmith、全栈 Compose
├── week06/             # Multi-Agent：AutoGen / CrewAI
├── week07_08/
│   ├── project_customer_service/    # 简历级项目 1：智能客服 RAG
│   └── project_research_agent/      # 简历级项目 2：投研多 Agent 系统
├── notes/              # 学习笔记与评估报告
├── 04_harness/         # Harness 契约与自动化校验
├── .env.example        # 环境变量占位模板
├── .gitignore
├── pyproject.toml
└── README.md
```

---

## 🚀 启动流程

```bash
# 1. 克隆并进入项目
cd agent-8w-study

# 2. 确保 python 3.11 可用（uv 会自动下载）
uv python pin 3.11

# 3. 同步依赖
uv sync

# 4. 配置环境变量
cp .env.example .env.local
# 编辑 .env.local 填入真实密钥

# 5. 运行某个 week 模块
uv run python week01/main.py
```

### Docker 运行（可选）

每个模块提供独立的 Compose 文件，例如：

```bash
docker compose -f docker-compose-week01.yml up -d
```

---

## 👨‍💻 开发规则

> 详见 [02_spec.md](./02_spec.md) 和 [04_harness/AGENTS.md](./04_harness/AGENTS.md)

### 核心规约

| 规则 | 说明 |
|------|------|
| 包管理 | **统一使用 uv**，禁止 pip / pip install / conda |
| Python 版本 | 锁定 **3.11** |
| TDD 模式 | 先写 verify 红测脚本 → 最小实现 → 绿测通过 |
| 验证强制 | 每个业务脚本必须配套 `verify_*.py` 验证脚本 |
| 密钥管理 | 统一读 `.env.local`（python-dotenv），**禁止硬编码** |
| 日志规范 | 统一使用 loguru，携带 trace_id |
| 输入清洗 | Agent 接收外部输入必须有 prompt 注入防护 |
| 代码完整性 | 禁止 `# 此处省略`，所有代码必须完整可运行 |

### 依赖管理

```bash
# 添加依赖
uv add fastapi uvicorn

# 添加开发依赖
uv add --dev pytest ruff

# 执行脚本
uv run python week01/main.py
```

### 验证脚本

每个模块目录下的 `verify_*.py` 是独立验收入口：

```bash
uv run python verify_b1.py       # Task B1 验收
uv run python week01/verify_main.py
```

---

## 🌿 分支策略

```
main ────────────────────────────── 生产分支（始终可运行）
  │
  └── feat/B1-harness-init ─────── Task B1 特性分支
  └── feat/B2-env-check ────────── Task B2 特性分支
  └── feat/week01-rag ──────────── week01 整体完成后合并
  └── feat/week02-advanced-rag ─── week02 特性分支
  └── ...
```

### Commit 规范

```
feat(week01/B4): 新增 FastAPI hello demo main.py
feat(week03/B17): ReAct 基础 Agent + 自定义工具
fix(week02/B12): 修复 cross-encoder rerank 空列表崩溃
docs(arch): 更新架构地图 week07_08 项目说明
test: 补充 B1 verify 脚本边界用例
```

### 合并规则

1. 每个 Task（B1~B35）完成验证后，单独 commit 到对应 feat 分支
2. 一个 week 全部 Task 通过 verify 后，合并到 `main`
3. 合并前必须确保 `uv run python verify_*.py` 全部 PASS

---

## 📎 相关文档

| 文档 | 路径 |
|------|------|
| 目标与愿景 | [00_goal.md](./00_goal.md) |
| 架构地图 | [01_arch_map.md](./01_arch_map.md) |
| 技术规约 | [02_spec.md](./02_spec.md) |
| 任务看板 | [03_task_backlog.md](./03_task_backlog.md) |
| Harness 契约 | [04_harness/AGENTS.md](./04_harness/AGENTS.md) |
| 全局验收清单 | [05_global_checklist.md](./05_global_checklist.md) |
| 本地环境指南 | [06_local_env_guide.md](./06_local_env_guide.md) |
