# 00_goal.md | 项目目标契约
> Vibe Step 1 脑暴定义
项目ID：agent-8w-study
版本：v2.1（架构前置：全搬 + core/ 底座）

## ✅ 一句话目标
基于 uv + Python3.11，按"三阶段"推进：Phase A（8 周学习工程 B1–B35 已完成 ✅）→ **Phase B（架构重构 B-1 全搬 + B0 core/ 底座）** → Phase C（简历增强改造 B36–B52）。最终产出一套**完整体现简历原文主张**的 Agent 工程仓库——LangGraph Agent Loop、可靠性六件套、Trace+Eval 建设、FastAPI 化投研系统、AutoGen vs CrewAI 对比，全链路 `uv run verify_*.py` 可验证、Docker Compose 可一键部署。

## ✅ 三阶段核心价值

### Phase A：8 周学习工程（B1–B35，已完成 ✅）
1. 吃透 LangChain、LangGraph、RAG、ToolCall、Memory、可观测、多智能体
2. 产出 2 个简历级项目骨架（客服系统 + 投研系统）
3. 掌握 Harness + 分批 Vibe 编码模式

### Phase B：架构前置（B-1 + B0，本阶段 🔨）
1. **B-1 全搬 Week01-06**：按 02_spec.md §13 六层分层（core/rag/agent/business/observability/eval）重排目录树，verify 只改 import 路径不改业务逻辑
2. **B0 core/ 底座初始化**：一次性建好共享底座（dispatch 七字段注册表、FailureType 四类枚举、trace JSONL 落盘、权限分层、cost guard 框架）。B0 完成后 `core/` 进入只读模式（AGENTS.md §9）
3. **为什么必须全搬而不是豁免**：全搬后所有模块统一按 `{module}/{taskID}/` 路径组织，verify 只需一个 `verify_all_imports.py` 就能确保全局 import 正确；豁免会导致新旧两套路径长期共存，后续维护成本更高

### Phase C：简历增强改造（B36–B52，依赖 Phase B 🔨）
1. Agent Loop 真闭环：B34 → LangGraph StateGraph（简历锚点 v2："意图识别 → 路由决策 → 工具执行 → 观察回写 → 判断是否继续"）
2. 可靠性六件套全落地：Idempotency / Timeout+CB / Retry+Fallback / Cost Guard / Permission Tier / Observability
3. Trace + Eval 可量化：LangSmith 完整 trace + 30 case eval 集 + failure_type 归因（项目级落盘 `eval/eval_{date}.json`）
4. 投研系统 FastAPI 化 + Docker + 中间产物落盘 + 单步可重跑 + AutoGen 对比

## ✅ 简历原文全覆盖清单（必须有代码体现）
| 简历段落（v2） | 对应 Backlog | 前置 |
| ---- | ---- | ---- |
| "agent loop 设计、工具 dispatch 注册、上下文组装与裁剪、checkpointer 会话持久化、权限边界划分、trace 与 eval 建设" | B36 + B37 + B38 + B39 + B40 + B45 + B46 | B-1 + B0 |
| "Idempotency / Timeout+CB / Retry+Fallback / Cost Guard / Permission Tier / Observability" | B41 + B42 + B43 + B44 | B0 |
| "HyDE / Multi-Query / BM25+向量混合 / cross-encoder rerank" | Week02 B11–B16 已有（全搬到 `rag/`） | B-1 |
| "LangSmith trace 每步 prompt、工具入出参与耗时" | B45（双模降级：云端或本地 JSONL） | B0 |
| "Prometheus 采 QPS、缓存命中、错误计数，Grafana 面板" | Week05 B28–B30 已有（全搬到 `observability/`） | B-1 |
| "CrewAI 5 角色串行，每步中间产物落盘，单步可重跑" | B47 + B48 | B-1 + B0 |
| "分级超时 / 熔断 / token 预算" | B49（复用 B44 六件套） | B44 |
| "同期 AutoGen GroupChat 跑同一任务做对比" | B50 | B-1 |
| "Compose 一键起整套服务" | B52 | B47 |

## ❌ 非目标（不可逾越边界）
- 不开发前端页面、Web 可视化大屏
- 不上云 K8s，仅单机 Docker Compose
- 不自研 LLM 内核、向量数据库内核，基于现有开源生态
- 禁止一次性生成全部代码，严格纵向切片、一次只完成一个 task
- 不做商业化部署、权限复杂 RBAC 系统（Permission Tier 是轻量四级，不是完整 RBAC）
- 不兼容 Windows 原生，优先 WSL2 / Mac / Linux

## 🏗️ 架构决策记录（ADR）
| 决策 | 选择 | 理由 |
|---|---|---|
| Week01-06 如何处理？ | **全搬**到六层分层目录（core/rag/agent/business/observability/eval） | 豁免会导致新旧两套路径共存、维护成本更高；全搬可一次性解决 import 路径混乱 |
| core/ 何时建？ | **B0** 在全搬之后、简历增强之前 | 所有六件套能力都依赖 core/ 底座，必须先建好再写业务代码 |
| verify 脚本依赖外部服务吗？ | **不依赖** | verify 必须在无 LLM / 无 Redis / 无 LangSmith 时也能跑绿测；双模降级贯穿始终 |
| timeout_sec 有通用上限吗？ | **无通用上限，工具自声明 + 走 .env 上限** | 简历只给了投研系统三个具体工具的超时值，泛化没有依据 |
| 收敛判据必须覆盖三类吗？ | **至少覆盖一类** | 覆盖三类是理想状态，但 Trae 单会话 vibe-coding 难以一次做完；至少一类可验证就够 |
