# 03_task_backlog.md | 任务看板 Backlog
> Vibe Step3，串行执行，前序验收通过，才启动下一个Task
>
> 简历锚点：全部 Task 均锚定《夏有军-AI-Agent应用开发工程师-简历 v2》原文
> 切片规则：单个 Task 源码 ≤ 3 个文件，单 Task 代码 ≤ 600 行（同 02_spec.md §8.6）
> 验收规范：同 02_spec.md §4 TDD 红绿模式 — 先 verify 红测 → 最小实现 → 绿测通过
> verify category：同 02_spec.md §9.1 — env_check / unit_logic / e2e_business / metric_eval

---

## 📐 架构前置（B-1 + B0）— Phase B 所有 Task 的依赖

> 架构决策：**全搬 Week01-06 到 02_spec.md §13 模块分层**，新建 `core/` 底座。
> 这是 B36–B52 的硬前置，**不完成这两项不启动 Phase 1**。

| TaskID | 归属模块 | 任务描述 | 前置 | 交付产物 | verify category | 可执行验证命令 |
| ---- | ---- | ---- | ---- | ---- | ---- | ---- |
| **B-1** | 仓库根 | **全搬 Week01-06 到新分层目录**：按 02_spec.md §13 分层重排目录树。旧目录 `week01/ ~ week06/` 的文件搬至对应分层目录（`rag/`、`agent/`、`observability/`、`eval/` 等），保留 `.task_meta.json`、`verify_*.py`、README；验证脚本**只改 import 路径、不改业务逻辑** | 无 | 重构后的目录树 + 所有 verify import 路径修正 + `.task_meta.json` 自动生成脚本 | unit_logic | `uv run python .verify_all_imports.py` → 所有 Week01-06 verify 脚本 import 路径正确、全部 PASS |
| **B0** | `core/` | **共享底座初始化**：一次性建好 02_spec.md §13 的 `core/` 目录。包含：dispatch 注册表（七字段 schema）、FailureType 枚举、SafeReturn 统一返回、trace JSONL 落盘器、权限分层检查器、cost guard 框架。**B0 完成后 `core/` 进入只读模式**（AGENTS.md §9） | B-1 | `core/dispatch.py`、`core/failure_types.py`、`core/safe_return.py`、`core/trace_logger.py`、`core/permission.py`、`core/cost_guard.py`、`verify_core.py` | unit_logic | `uv run python core/verify_core.py` → 七字段 schema 注册断言、FailureType 四类枚举断言、trace JSONL 字段完整性断言 |

---

## 🔒 已收官：B1 – B35（8 周训练营 Phase A 全部完成 ✅）

| TaskID | 归属模块 | 任务描述 | 前置 | 交付产物 | 验证命令 |
| ---- | ---- | ---- | ---- | ---- | ---- |
| B1–B3 | Harness | 项目底座、uv 初始化、.check_env / docker 校验 | — | 目录骨架、.env.example、.gitignore、.check_env.py | `uv run python .check_env.py` |
| B4–B10 | week01 → `rag/` | Naive RAG：FastAPI demo → ReAct agent → PDF 切分 → Chroma → RAGCore → RAG API → Week01 Compose | B3 | `rag/B1-10/` 全套 + verify_*.py + Dockerfile + compose | `uv run python rag/B1-10/verify_*.py` |
| B11–B16 | week02 → `rag/` + `eval/` | Advanced RAG：HyDE + MultiQuery → BM25+向量混合 → RAGAs 评估 → Milvus SDK → MinerU 表格解析 → Milvus RAG API | B10 | `rag/B11-16/` + `eval/eval_dataset.json` + milvus-compose.yml | `uv run python rag/B11-16/verify_*.py` |
| B17–B22 | week03 → `agent/` | Agent 核心：ReAct 手写循环 → SQL Agent → 结构化 FunctionCall → LangGraph checkpointer → Retry Middleware → 研究助手 | B16 | `agent/B17-22/` 全套 + verify_*.py | `uv run python agent/B17-22/verify_*.py` |
| B23–B26 | week04 → `observability/` | 性能优化：py-spy 采样 → Redis/内存双降级缓存 → aiohttp 异步 API → 批量 Embedding + locust | B22 | `observability/B23-26/` + locustfile.py | `uv run python observability/B23-26/verify_*.py` |
| B27–B30 | week05 → `observability/` | 可观测：LangSmith trace → Prometheus metrics → Prometheus+Grafana Compose → full_stack 一站式 Compose | B26 | `observability/B27-30/` + observability_compose.yml + prometheus.yml + grafana/ | `uv run python observability/B27-30/verify_*.py` |
| B31–B33 | week06 → `agent/` + `business/` | Multi-Agent：AutoGen GroupChat Writer+Critic → AutoGen Dev Team → CrewAI Travel Crew | B30 | `agent/B31-33/` + verify_*.py | `uv run python agent/B31-33/verify_week06.py` |
| B34 | `business/customer_service/` | 智能客服 RAG 成品（同步路由类 + Prompt 注入防护 + 内存缓存 + Prometheus + Compose） | B33 | `business/customer_service/B34/` 全套 + verify + compose | `uv run python business/customer_service/B34/verify_customer_service.py` |
| B35 | `business/research_agent/` | CrewAI 投研多 Agent（dry-run 结构验证 + kickoff 真实调用） | B34 | `business/research_agent/B35/` + verify | `uv run python business/research_agent/B35/verify_research_crew.py` |

---

## 🚧 Phase B：简历增强改造（B36 – B52，依赖 B-1 + B0）

### Phase 1：Agent Loop 升级（B36 – B40）
> **简历锚点 v2**：
> - "Agent loop 与工具注册：意图识别 → 路由决策 → 工具执行 → 观察回写 → 判断是否继续"
> - "dispatch 表按意图注册 4 个工具（FAQ 精确查询 / 产品库 SQL / 知识库检索 / 转人工），新增工具只加注册项、不改主循环"
> - "上下文组装：system 约束 + 会话记忆 + 检索片段 + 工具结果，四段固定顺序；工具结果按 token 上限截断后回灌"
> - "checkpointer 会话持久化、thread_id 隔离、重启可恢复"
> - "权限边界：读类自动执行；写类先 dry-run 输出变更预览再人工确认；系统级与不可逆操作直接拒绝"

| TaskID | 归属模块 | 任务描述 | 前置 | 交付产物 | verify category | 可执行验证命令 |
| ---- | ---- | ---- | ---- | ---- | ---- | ---- |
| **B36** | `agent/` + `business/customer_service/` | **Agent Loop 重构**：把 B34 的 `service.py` if-else 同步路由类，升级为 LangGraph `StateGraph` 闭环——状态含 `intent → route → tool_exec → observation → should_continue → final`；复用 `agent/B17-22/react_demo.py` 的 ReAct 模式，工具用真实的 DB/RAG 调用而非 mock；收敛判据至少覆盖一类（优先"已达终态"和"步数达 max_steps"） | B0 + B34 | `agent/B36/agent_loop.py` + `business/customer_service/B36/verify_agent_loop.py` | e2e_business | `uv run python business/customer_service/B36/verify_agent_loop.py` → **必须看到完整 Thought→Action→Observation 链路打印 + should_continue 正确收敛 + 至少一类收敛路径触发** |
| **B37** | `agent/` + `business/customer_service/` | **工具注册表分离**：4 个工具（FAQ 精确 / 产品库 SQL / 知识库 RAG / 转人工）从 service.py 硬编码抽出；通过 `core.dispatch.register()` 注册，七字段 schema（02_spec.md §10）；新增工具只改 `business/customer_service/B37/tools/` + registry，不改 loop 主循环 | B36 | `business/customer_service/B37/tools/` + `verify_tool_registry.py` | unit_logic | `uv run python business/customer_service/B37/verify_tool_registry.py` → **所有 4 个工具都声明了七字段；新增第 5 个工具（如优惠券查询）只改 registry 不改 loop** |
| **B38** | `agent/` + `observability/` | **上下文组装 + Token 裁剪**：四段固定顺序（`core/context_builder.py`：system → memory → rag_context → tool_result → current_turn）；每段独立 token budget，超预算从尾部裁剪；`TOOL_RESULT_MAX_TOKENS` 从 `.env` 读取 | B36 | `core/context_builder.py`（B0 后补）+ `verify_context_trimmer.py` | unit_logic | `uv run python business/customer_service/B38/verify_context_trimmer.py` → **构造 3000 token 长文档走 RAG 路径 → 打印每段 budget 实际占用 → 验证超预算裁剪后不污染路由判断** |
| **B39** | `agent/` + `core/` | **Checkpointer 会话持久化**：B36 的 StateGraph 加 `SqliteSaver`；`POST /api/ask` 接受 `thread_id` 参数；`GET /api/session/{thread_id}` 查历史；verify 先验证**同进程内**写入/读取正确性，第二步跨进程验证打印操作指引（02_spec.md §9.5） | B36 | `agent/B39/session_manager.py` + `verify_session.py` | e2e_business | `uv run python business/customer_service/B39/verify_session.py` → **同 thread_id 写入 → 读取恢复正确 + 跨 thread 不污染；打印"第二步：重启进程后继续第 4 轮"指引** |
| **B40** | `core/` + `business/customer_service/` | **权限四级模型**：`core/permission.py` 提供 `auto_read / dry_run_confirm / explicit_confirm / forbidden` 枚举；tool_registry 每个工具声明 tier；dry-run 写工具返回 `{"dry_run": true, "preview": "..."}` + `/api/confirm` 确认端点；forbidden 操作在 dispatch 层直接 reject | B37 | `core/permission.py`（B0 后补完整）+ `business/customer_service/B40/verify_permission.py` | unit_logic + e2e_business | `uv run python business/customer_service/B40/verify_permission.py` → **dry-run 写工具首次只返回预览 → confirm 后才执行 → forbidden 操作直接拒绝** |

---

### Phase 2：可靠性六件套补全（B41 – B44）
> **简历锚点 v2**：
> - "可靠性六件套：Idempotency（工具调用带幂等键，重放不重复写入）／Timeout+CB（工具级超时 + 连续失败熔断）／Retry+Fallback（指数退避 + 多 provider 回退）／Cost Guard（会话级 token 预算）／Permission Tier（读自动、写 dry-run+确认、不可逆拒绝）／Observability（trace + metrics 全量埋点）"
>
> 当前存量：Retry（B21 已有）+ Permission（B40 刚做）+ Observability（B28 已有）。缺 Timeout+CB / Idempotency / Cost Guard。
> 并行依赖：B41/B42/B43 互不依赖，可并行；B44 汇合。

| TaskID | 归属模块 | 任务描述 | 前置 | 交付产物 | verify category | 可执行验证命令 |
| ---- | ---- | ---- | ---- | ---- | ---- | ---- |
| **B41** | `core/` + `observability/` | **熔断 Circuit Breaker**：状态机 CLOSED→OPEN→HALF_OPEN；连续 N 次失败打开；冷却后半开放行；降级返回 `core/safe_return.py` 的友好信息（B0 已建好） | B0 | `core/circuit_breaker.py`（B0 后补完整）+ `observability/B41/verify_circuit_breaker.py` | unit_logic | `uv run python observability/B41/verify_circuit_breaker.py` → **flaky 工具连续失败 3 次 → 第 4 次立即返回熔断错误（不等待）→ 冷却 1s 后半开放行 → 成功后自动恢复** |
| **B42** | `core/` | **幂等键 Idempotency**：幂等键 = sha256(thread_id + tool_name + args_json)；SQLite 存最近 1h 已执行记录；重放相同 payload 直接返回上次结果 | B0 | `core/idempotency.py` + `verify_idempotency.py` | unit_logic | `uv run python core/verify_idempotency.py` → **连续发 3 次相同写工具 payload → 只有 1 次真正执行 → 打印幂等命中日志** |
| **B43** | `core/` | **Cost Guard Token 预算**：会话级 token 计数器（中文 1.5 char/token、英文 4 char/token）；超预算拒绝新工具调用；预算值从 `.env` 的 `TRAJECTORY_TOKEN_BUDGET` 读取（默认 20k） | B0 | `core/cost_guard.py`（B0 后补完整）+ `verify_cost_guard.py` | unit_logic | `uv run python core/verify_cost_guard.py` → **构造多轮对话逼近 10k token 上限 → 最后几轮打印"token 预算耗尽，无法继续"** |
| **B44** | `core/` | **六件套统一封装**：合并 B21 retry + B40 permission + B41 CB + B42 幂等 + B43 cost_guard + B28 Prometheus；`core/failure_types.py` 四类枚举（`tool_misselect / context_pollution / retrieval_empty / rule_conflict`）；所有工具注册统一走 `core.dispatch.register()`；verify 断言 FailureType 四类枚举 | B40 + B41 + B42 + B43 | `core/reliability_orchestrator.py` + `verify_reliability.py` | e2e_business + metric_eval | `uv run python core/verify_reliability.py` → **故意触发 4 类 FailureType → 每类都正确标记并打到 Prometheus counter → 打印 failure_type 分布直方图** |

---

### Phase 3：Trace + Eval 建设（B45 – B46）
> **简历锚点 v2**：
> - "Trace 与 Eval：LangSmith 记录每步 prompt、工具入出参与耗时；case 覆盖正常问答、检索为空、工具异常、注入输入、长上下文、多轮追问，逐条记 failure_type（工具选错 / 上下文污染 / 检索为空 / 规则冲突）"
> - "优化效果用同一测试集做对照验证，不凭感觉判断"

| TaskID | 归属模块 | 任务描述 | 前置 | 交付产物 | verify category | 可执行验证命令 |
| ---- | ---- | ---- | ---- | ---- | ---- | ---- |
| **B45** | `observability/` + `core/` | **LangSmith 完整接入**：在 B36 Agent loop 每个节点加 trace；双模降级（有 `LANGSMITH_API_KEY` → 推云端，无 → 本地 JSONL dump 到 `outputs/trace_{date}.jsonl`；verify 断言 JSONL 字段完整性而不是 LangSmith 云端数据（02_spec.md §12.4） | B36 + B0 | `observability/B45/trace_instrument.py` + `verify_trace_full.py` | unit_logic | `LANGSMITH_TRACING_V2=true uv run python business/customer_service/B45/verify_trace_full.py` → **JSONL 文件落盘、字段完整性断言通过；无 key 时自动降级本地** |
| **B46** | `eval/` + `business/customer_service/` | **Eval Case 集 + Runner**：30 case（6 类 × 每类 5 条：正常问答 / 检索为空 / 工具异常 / Prompt 注入 / 长上下文 / 多轮追问）；跑一遍输出 `eval/eval_{date}.json`（项目级落盘，02_spec.md §11.3）；Prometheus 加 `cs_eval_pass_total` / `cs_eval_latency_seconds` | B45 | `eval/eval_dataset.json` + `business/customer_service/B46/eval_runner.py` + `verify_eval.py` | metric_eval | `uv run python business/customer_service/B46/eval_runner.py` → **打印 pass_rate + 各类 failure_type 计数 + avg_latency；改一处路由后重跑，验证 pass_rate 变化可量化** |

---

### Phase 4：投研系统升级（B47 – B51）
> **简历锚点 v2**：
> - "FastAPI + LangSmith + Docker"
> - "每步中间产物落盘（step-n.json + run_meta），单步失败可重跑不必整链重来"
> - "可靠性落地：分级超时（搜索 15s / 财报 30s / 成稿 60s）、连续 3 次失败熔断 60s、429 指数退避后降级本地模型、单次 trajectory 限 20k token"
> - "同期用 AutoGen GroupChat 跑同一任务，多轮自由对话结论易发散、难复现，最终选依赖明确的串行流程"
> - "trace + run_meta 支撑失败定位到具体 Agent 与工具"

| TaskID | 归属模块 | 任务描述 | 前置 | 交付产物 | verify category | 可执行验证命令 |
| ---- | ---- | ---- | ---- | ---- | ---- | ---- |
| **B47** | `business/research_agent/` | **投研系统 FastAPI 化 + Docker**：当前只有 CLI 脚本 → 新增 `POST /api/research`（返回 run_id）、`GET /api/report/{run_id}`、`GET /health`、`GET /metrics`；Dockerfile（多阶段 uv 构建）、docker-compose.yml | B35 + B0 | `business/research_agent/B47/app/` + `Dockerfile` + `docker-compose.yml` + `verify_research_api.py` | e2e_business | `uv run python -m business.research_agent.B47.app.api` → `curl -X POST http://localhost:8031/api/research -d '{"query":"2025 RAG"}'` 返回 run_id → compose up 容器内可访问 |
| **B48** | `business/research_agent/` | **中间产物落盘 + 单步可重跑**：CrewAI 每个 Task 完成后 hook 落盘 `outputs/run_{ts}/step_n.json`（含 task_description / output / tool_calls / latency_ms）；新增 `--rerun-step N` 参数只重跑某步 | B47 | `business/research_agent/B48/step_hook.py` + `verify_step_hook.py` | e2e_business | `uv run python business/research_agent/B35/research_crew.py --run-real` → `ls outputs/run_*/step_*.json` 能看到 1~5 全部；手动删 step_3.json 后 `--rerun-step 3` 只跑第 3 步 |
| **B49** | `business/research_agent/` | **投研可靠性落地**：分级超时（搜索工具 15s / 财报 30s / 成稿 60s）、连续 3 次失败熔断 60s、429 指数退避后降级 mock 输出、单次 trajectory 限 20k token；通过 `core.dispatch.register()` 七字段 schema 声明 | B44 + B48 | `business/research_agent/B49/tools_wrapper.py` + `verify_research_reliability.py` | e2e_business | `uv run python business/research_agent/B49/verify_research_reliability.py` → **故意让搜索工具连续超时 3 次 → 第 4 次熔断 → 模拟 429 → 降级 mock** |
| **B50** | `business/research_agent/` | **AutoGen GroupChat 投研场景对比**：`agent/B31-33/autogen_groupchat_demo.py` 是 Writer+Critic 示例 → 新增投研版 GroupChat（5 agent 自由对话）；和 CrewAI 串行版跑同一 query；verify 输出 `compare/run_crewai.json` + `compare/run_autogen.json`；`compare.md` 人工补 | B47 | `business/research_agent/B50/autogen_compare.py` + `verify_compare.py` | metric_eval | `uv run python business/research_agent/B50/autogen_compare.py --query "2025 RAG"` → 打印串行 vs 自由对话 4 项量化指标（任务完成度 / 结论一致性 / token 消耗 / 耗时）→ JSON 落盘 |
| **B51** | `business/research_agent/` | **Trace + run_meta 精确定位**：每个 agent 加 LangSmith trace（复用 B45）；结合 B48 的 step_n.json，失败时能精确定位 `which agent → which tool → which step_id` | B48 + B45 | `business/research_agent/B51/trace_hook.py` + `verify_trace_research.py` | e2e_business | `uv run python business/research_agent/B51/verify_trace_research.py` → **故意让竞品分析失败 → trace 和 run_meta 同时指向 step_3 → 打印精确失败定位日志** |

---

### Phase 5：一键集成收官（B52）
> **简历锚点 v2**：
> - "Compose 一键起整套服务，不接受'能跑一次'的交付"

| TaskID | 归属模块 | 任务描述 | 前置 | 交付产物 | verify category | 可执行验证命令 |
| ---- | ---- | ---- | ---- | ---- | ---- | ---- |
| **B52** | 仓库根 | **一键 Compose 集成**：整合 `full_stack_compose.yml`，包含 cs-api + research-api + prometheus + grafana；一键起 + 一键验脚本 | B47 + 现有 compose | `full_stack_compose.yml`（更新版）+ `docker_verify_integrated.py` | e2e_business | `docker compose -f full_stack_compose.yml up -d` → `curl health` 两个都 200 → Grafana 面板可见 → `uv run python docker_verify_integrated.py` 全部绿 |

---

## 📐 整体依赖拓扑

```
架构前置（必须先做）
  B-1 全搬 Week01-06 ──→ B0 core/ 底座
                              │
Phase 1  Agent Loop 升级
  B36 (StateGraph) ──→ B37 (dispatch registry) ──→ B40 (permission tier)
  B36 ──→ B38 (context trimmer)
  B36 ──→ B39 (checkpointer)

Phase 2  可靠性六件套（B41/B42/B43 并行 ──→ B44 汇合）
  B41 (CB) + B42 (幂等) + B43 (token预算) + B40 (permission) ──→ B44 (统一封装)

Phase 3  Trace + Eval
  B36 ──→ B45 (trace) ──→ B46 (eval 30 case)

Phase 4  投研系统升级
  B35 ──→ B47 (FastAPI + Docker)
  B47 ──→ B48 (中间产物 + rerun) ──→ B49 (可靠性, 依赖 B44)
  B47 ──→ B50 (AutoGen 对比)
  B48 + B45 ──→ B51 (trace + run_meta 定位)

Phase 5  一键集成
  B52 整合所有已升级模块
```

## 🔗 复用矩阵（简历"按周推进的 Agent 工程仓库"）

| 新 Task | 复用存量 | 复用类型 |
| ---- | ---- | ---- |
| B0 core/dispatch.py | week03/react_demo.py Tool class | 抽公共层 |
| B0 core/safe_return.py | week03/agent_retry_middleware.py SafeReturn | 抽公共层 |
| B0 core/failure_types.py | week03/agent_retry_middleware.py 异常分类 | 抽公共层 + 扩展四类枚举 |
| B36 agent_loop.py | week03/react_demo.py ReAct 手写循环 + LangGraph | 升级而非重写 |
| B37 tool_registry | B0 core/dispatch.py 七字段 schema | 新建但依赖 B0 |
| B38 context_trimmer | week01/rag_core.py prompt 组装 + 长度裁剪 | 复用逻辑 |
| B39 session_manager | week03/agent_memory.py LangGraph SqliteSaver | 升级而非重写 |
| B44 reliability_orchestrator | week03/agent_retry_middleware.py retry + week05/metrics.py Prometheus | 统一封装 |
| B45 trace_instrument | week05/trace_demo.py LangSmith + 本地降级双模 | 复用逻辑 |
| B46 eval_runner | week02/rag_eval.py RAGAs 评估 | 升级为项目级 |
| B49 tools_wrapper | week03/agent_retry_middleware.py retry_tool 装饰器 | 复用逻辑 |
| B50 autogen_compare | week06/autogen_groupchat_demo.py round_robin mock 降级 + 双模 | 复用逻辑 + 投研场景化 |
| B52 full_stack_compose.yml | week05/observability_compose.yml prometheus + grafana | 复用 |
