# 05_global_checklist.md | 全局收口验收清单
> Vibe Step 6 / Step 7，全部任务完成后统一核验
> 每一条都有可执行的验证命令，看得见实实在在的效果
> 前置说明：Phase B（B-1 全搬 + B0 core/）是 Phase C 的硬前置，必须先完成

---

## 一、Phase A：8 周学习工程（B1–B35）✅ 已收官

### 模块通用验收（每一个 week 都勾选）
- [x] 所有 verify 脚本全部可跑、稳定绿
- [x] uv sync 一次成功，无依赖冲突
- [x] Docker Compose 可正常构建拉起
- [x] 日志规范、trace_id 可追踪
- [x] 无硬编码密钥、敏感信息
- [x] commit 干净，对应 backlog TaskID

### Week01–Week06（全搬前）
- [x] `uv run python week01/verify_*.py` 全部 PASS
- [x] `uv run python week02/verify_*.py` 全部 PASS
- [x] `uv run python week03/verify_*.py` 全部 PASS
- [x] `uv run python week04/verify_*.py` 全部 PASS
- [x] `uv run python week05/verify_*.py` 全部 PASS
- [x] `uv run python week06/verify_week06.py` 全部 PASS

### Week07–08 成品骨架
- [x] 客服系统：DB 优先 → RAG 兜底 → 拒答；Prompt 注入防护；内存缓存
- [x] 投研系统：CrewAI 5 agent 串行；dry-run 结构验证

---

## 二、Phase B：架构前置（B-1 + B0）🔨 本阶段

> **Phase C（简历增强改造）硬前置。不完成 Phase B 不启动 Phase C。**

### B-1 全搬 Week01-06 到六层分层目录
- [ ] **目录树正确**（02_spec.md §13）
  - [ ] `core/rag/agent/business/observability/eval/` 六层均存在
  - [ ] Week01-06 原有 demo 文件全部在新路径下找到（无丢失）
  - [ ] 旧 `week01/ ~ week06/` 目录已清空或删除
- [ ] **import 路径全修正**
  - [ ] `uv run python .verify_all_imports.py` 全部 PASS
  - [ ] 无任何旧路径 `from week0X import ...` 残留
  - [ ] 无循环 import（下层 import 上层）
- [ ] **verify 不重写**（只改 import，不改业务断言）
  - [ ] `diff --stat old/new verify_*.py` 只改 import 行
  - [ ] 所有 verify 业务断言与全搬前一致
- [ ] **.task_meta.json 自动生成**
  - [ ] 每个 `{module}/{taskID}/.task_meta.json` 存在
  - [ ] 含 task_id / 依赖 / 状态 / 锚点版本号字段

### B0 core/ 底座初始化
- [ ] **七字段 dispatch 注册表**（02_spec.md §10）
  - [ ] `core/dispatch.py` 存在
  - [ ] `uv run python core/verify_core.py` → 七字段 schema 注册断言全部 PASS
- [ ] **FailureType 四类枚举**（02_spec.md §11.2）
  - [ ] `tool_misselect / context_pollution / retrieval_empty / rule_conflict` 四类枚举存在
  - [ ] verify 有四类枚举断言
- [ ] **trace JSONL 字段完整性**（02_spec.md §12.4）
  - [ ] `trace_id / thread_id / step / tool / args / result / latency_ms / tokens / permission_tier / error` 全部字段
  - [ ] verify 断言 JSONL 字段完整性（不是 LangSmith 云端数据）
- [ ] **core/ 只读模式生效**（AGENTS.md §9）
  - [ ] 后续 Task 尝试修改 core/ 时 Hook 阻断
  - [ ] 修改 core/ 必须人工审批

---

## 三、Phase C：简历增强改造（B36–B52）🔨 依赖 Phase B

### Phase 1：Agent Loop 升级（B36–B40）
- [ ] **B36 LangGraph StateGraph 闭环**
  - [ ] `uv run python business/customer_service/B36/verify_agent_loop.py` → Thought→Action→Observation 完整链路打印
  - [ ] should_continue 正确收敛，至少一类收敛路径可触发
  - [ ] 状态含 intent → route → tool_exec → observation → final
- [ ] **B37 工具注册表分离**
  - [ ] 4 个工具都通过 `core.dispatch.register()` 注册
  - [ ] 每个工具七字段 schema 完整（02_spec.md §10）
  - [ ] verify 断言：新增第 5 个工具只改 registry 不改 loop
- [ ] **B38 上下文裁剪**
  - [ ] 四段顺序：system → memory → rag_context → tool_result → current_turn
  - [ ] `TOOL_RESULT_MAX_TOKENS` 从 `.env` 读取
  - [ ] 3000 token 长文档超预算后正确裁剪
- [ ] **B39 Checkpointer 持久化**
  - [ ] 同 thread_id 写入 → 读取恢复正确
  - [ ] 跨 thread 不污染
  - [ ] verify 打印"第二步：重启进程后继续第 4 轮"指引
- [ ] **B40 权限四级模型**
  - [ ] `auto_read / dry_run_confirm / explicit_confirm / forbidden` 枚举完整
  - [ ] dry-run 写工具首次只返回预览 → confirm 后才执行
  - [ ] forbidden 操作在 dispatch 层直接 reject

### Phase 2：可靠性六件套（B41–B44）
- [ ] **B41 熔断 Circuit Breaker**
  - [ ] 连续失败 3 次打开 → 第 4 次立即返回熔断错误 → 冷却后半开放行
- [ ] **B42 幂等键 Idempotency**
  - [ ] 3 次相同 payload → 只有 1 次真正执行
- [ ] **B43 Token 预算 Cost Guard**
  - [ ] 逼近 20k token 上限后拒绝新工具调用
- [ ] **B44 六件套统一封装**
  - [ ] FailureType 四类枚举 + Prometheus counter 埋点
  - [ ] `uv run python core/verify_reliability.py` → 4 类 FailureType 全部正确标记

### Phase 3：Trace + Eval（B45–B46）
- [ ] **B45 LangSmith 完整接入**
  - [ ] trace 落盘为 `outputs/trace_{date}.jsonl`
  - [ ] 字段完整性断言通过（不依赖 LangSmith 云端）
  - [ ] 无 API Key 时自动降级 JSONL
- [ ] **B46 Eval Case 集**
  - [ ] 30 case（6 类 × 5 条）落盘 `eval/eval_dataset.json`
  - [ ] 跑一遍输出 `eval/eval_{date}.json`（项目级）
  - [ ] pass_rate + failure_type 分布 + avg_latency 可量化
  - [ ] Prometheus 新增 cs_eval_pass_total / cs_eval_latency_seconds

### Phase 4：投研系统升级（B47–B51）
- [ ] **B47 FastAPI + Docker**
  - [ ] `POST /api/research` 返回 run_id
  - [ ] `GET /api/report/{run_id}` 可查
  - [ ] compose up → 容器内两个系统都 /health 200
- [ ] **B48 中间产物落盘 + 单步重跑**
  - [ ] `ls outputs/run_*/step_*.json` → step_1.json ~ step_5.json 全部存在
  - [ ] `--rerun-step 3` 只跑第 3 步 → 后续输出连贯
- [ ] **B49 投研可靠性**
  - [ ] 分级超时（搜索 15s / 财报 30s / 成稿 60s）
  - [ ] 连续 3 次失败熔断 60s
  - [ ] 429 降级 mock 输出
  - [ ] trajectory token 限 20k
- [ ] **B50 AutoGen vs CrewAI 对比**
  - [ ] 同一 query 跑两种实现 → 4 项量化指标对比
  - [ ] `compare/run_crewai.json` + `compare/run_autogen.json` 落盘
  - [ ] `compare.md` 人工补（含具体发散/收敛证据）
- [ ] **B51 Trace + run_meta 精确定位**
  - [ ] 故意让某步失败 → trace + run_meta 同时指向 step_id

### Phase 5：一键集成（B52）
- [ ] **full_stack_compose.yml**
  - [ ] compose up → cs-api + research-api + prometheus + grafana 全部 up
  - [ ] Grafana 面板可见两个系统的指标
  - [ ] `uv run python docker_verify_integrated.py` 全部绿

---

## 四、全局汇总验收（最终收口，Phase B+C 全部完成后）
- [ ] B-1 全搬 + B0 core/ 底座全部 PASS ✅
- [ ] Phase C B36–B52 所有 verify 全部 PASS ✅
- [ ] 两个成品项目可独立一键部署
- [ ] `eval/eval_dataset.json` + `compare/` + `outputs/trace_*.jsonl` 全部归档
- [ ] 无硬编码密钥、无 chroma_data / .env.local / sqlite 入库
- [ ] commit 对应 backlog TaskID
- [ ] backlog 全部 Task 勾选完成
- [ ] 产出简历答辩讲解文档（更新 ARCHITECTURE.md）
- [ ] 简历中的每一个技术主张都能在仓库代码中找到对应实现

---

## 五、简历原文 vs 仓库代码对应速查表（面试举证用）

| 简历原文主张（v2） | 仓库文件 | 验证命令 |
|---|---|---|
| "agent loop 设计、工具 dispatch 注册、上下文组装与裁剪、checkpointer 会话持久化、权限边界划分、trace 与 eval 建设" | `agent/B36/` + `core/dispatch.py` + `core/context_builder.py` + `agent/B39/session_manager.py` + `core/permission.py` + `observability/B45/` + `eval/` | 各 verify_*.py |
| "Idempotency ／ Timeout+CB ／ Retry+Fallback ／ Cost Guard ／ Permission Tier ／ Observability" | `core/idempotency.py` + `core/circuit_breaker.py` + `core/failure_types.py` + `core/cost_guard.py` + `core/permission.py` + `observability/` | `uv run python core/verify_reliability.py` |
| "HyDE / Multi-Query 改写、BM25 与向量混合召回、cross-encoder 重排" | `rag/B11-16/query_transform.py` + `rag/B11-16/hybrid_retrieve.py` | `uv run python rag/B11-16/verify_hybrid.py` |
| "LangSmith 逐步 trace（prompt、工具入出参、耗时、token）" | `observability/B45/trace_instrument.py`（双模降级 JSONL） | `uv run python observability/B45/verify_trace_full.py` |
| "Prometheus 采 QPS、缓存命中与错误计数，Grafana 面板" | `observability/B27-30/prometheus.yml` + `grafana/` | `docker compose -f observability_compose.yml up -d` |
| "CrewAI 5 角色串行，每步中间产物落盘，单步失败可重跑" | `business/research_agent/B47/` + `business/research_agent/B48/` | `uv run python business/research_agent/B35/research_crew.py --run-real` + `ls outputs/run_*/` |
| "分级超时（搜索 15s / 财报 30s / 成稿 60s）、连续 3 次失败熔断 60s" | `business/research_agent/B49/tools_wrapper.py`（七字段声明） | `uv run python business/research_agent/B49/verify_research_reliability.py` |
| "同期用 AutoGen GroupChat 跑同一任务做对比" | `business/research_agent/B50/autogen_compare.py` | `uv run python business/research_agent/B50/autogen_compare.py` |
| "Compose 一键起整套服务" | `full_stack_compose.yml`（B52 更新版） | `docker compose -f full_stack_compose.yml up -d` |
