# 02_spec.md | 全局技术规约 Spec
> Vibe Step3，所有 Task 必须遵守，作为验收基准
> v3.0：新增 §9–§17，覆盖 verify 标准、六件套注册、eval 契约、Agent 体系契约、模块分层、目录结构、对比实验
> 项目口径：实验型工程原型。本 spec 只约束简历中已明写的能力
> 架构决策：**全搬 Week01-06 到新分层**（B-1 前置 + B0 core/ 底座），本 spec 中的 §13/§14 作为全搬后的统一标准

## 1. 包管理规范
✅ 统一使用 uv；所有新增依赖输出 `uv add xxx`
❌ 禁止 pip、pip install、conda（含代码级绕行）
✅ pyproject.toml、uv.lock 由 uv 维护，不手动改写
✅ 所有脚本统一执行入口：`uv run xxx.py`

## 2. 代码文件规范
1. 每个业务脚本配套独立验证脚本，命名 `verify_*.py`
2. 密钥统一读取项目根目录 `.env`，python-dotenv 加载；禁止硬编码 KEY
3. 所有文件头部增加简短注释，函数必须有 docstring
4. 禁止 `# 此处省略 xxx 代码`，代码必须完整可运行
5. 日志统一使用 loguru，统一日志格式，携带 `trace_id`
6. Agent 接收外部用户输入时，必须包含基础输入清洗、prompt 注入防护逻辑

## 3. 环境文件规范
- `.env.example`：提交 git，占位变量，无真实密钥
- `.env.local`：本地私有，加入 gitignore，存放真实密钥
- 所有 docker compose 从环境变量读取配置，不写死参数
- 新增工具超时上限统一从 `.env` 的 `TOOL_MAX_TIMEOUT_SEC` 读取，不硬编码

## 4. 测试 & 验收规范（TDD 红绿模式）
1. 实现前先交付 verify 验证脚本（红测，预期失败）
2. 交付最小实现代码，直到 verify 脚本全部 pass（绿）
3. 验证输出必须是确定性判定：True / False，不能模糊描述

## 5. Docker Compose 规范
- 每个模块独立 compose yaml，命名 `docker-compose-weekXX.yml`
- 容器内部同样使用 uv 同步依赖
- 外部端口不写死，优先通过 env 变量注入

## 6. Git 规范
- 每个 Task 通过验证后 commit
- commit message 模板：`feat(weekXX/taskID): 简要描述功能`
- 不提交：.venv、*.sqlite、向量库持久化数据、.env.local、缓存目录
- chroma、milvus 本地数据、sqlite 数据库、缓存文件全部禁止提交 git

## 7. Trae 编码边界规约
1. 当前 Task 范围之外的代码一律禁止生成（`core/` 只读 import 例外）
2. 收到超出边界的生成请求，触发 Hook 阻断（退出码 = 2）
3. 会话中断续写：仅补全指定文件、指定位置，不重写全量文件

---

## 8. 简历增强阶段（B36–B52）补充规约

### 8.1 双向简历锚定
✅ **Task → 简历**：每个 Task 在 `03_task_backlog.md` 中有明确"简历锚点"文字引用 + 锚点版本号（如 `锚点：简历 v2 §3.2`），交付物能直接对应简历某段表述
✅ **简历 → Task**：简历（及项目 README）中出现的每条可验证承诺（机制、字段、指标、阈值），必须在 backlog 中有对应 Task；缺失视为"简历超前于代码"，**交付前必须补齐或下调简历表述**
❌ 不做简历未提及的"锦上添花"功能

### 8.2 增强而非重写（存量保留原则）
✅ B36-B40 是升级 B34 已有 service.py；B47-B51 是升级 B35 已有 research_crew.py
✅ Week01-06 的 demo 文件**经 B-1 全搬后**全部保留在新分层目录中，作为底层能力复用
❌ 禁止删除或大幅重构（"大幅"量化：新增/删除 >3 个函数 或 重写 >50% 行数）
✅ **"存量保留"只约束业务逻辑与文件结构**；新增可靠性机制（checkpointer / trace / 权限 / eval）时允许重写旧文件的相关段落

### 8.3 双模降级
✅ 所有外部依赖（LLM / Milvus / Redis / LangSmith / Docker daemon）必须实现"有服务 → 真实 / 无服务 → 降级 mock 或内存"
✅ verify 脚本**不能**依赖外部服务才能通过
✅ **LangSmith 开关策略**：默认开启；无 API Key 时自动降级输出本地 `outputs/trace_*.jsonl`；开关仅作降级兜底，不默认关闭

### 8.4 Agent Loop 闭环
✅ B36 的 LangGraph StateGraph 必须有完整 Thought→Action→Observation→收敛 链路
✅ 状态图必须有显式 `should_continue` 判断节点
✅ **收敛判据至少覆盖一类**（非强制三类全覆盖）：① 已达终态（成功/失败/转人工）② 步数达 `max_steps` ③ 连续 N 步无进展
✅ verify 必须断言：至少一类收敛路径可触发（优先覆盖"步数达 max_steps"和"已达终态"两类）
❌ 不能回退到 B34 的"if-else 同步路由"模式

### 8.5 verify 脚本必须看得见效果
✅ 每个 `verify_*.py` 必须**输出可视化验证结果**（打印 Thought 链路、Prometheus counter 增长值、熔断状态变化）
✅ 必须形如：`uv run python verify_xxx.py` 回车即出结果
✅ 最终产物（`run_*/step_*.json`、`trace_*.jsonl`、`eval_*.json`）必须能被 `ls` 直接看到

### 8.6 切片规则
✅ 单个 Task 源码 ≤3 文件；单 Task 代码 ≤600 行
✅ 一个 Task = 一次 Trae 会话输入
✅ **豁免**：`verify_*.py`、配置文件（.env / yaml）、`core/` 首次建立、`outputs/` 产物，不受 600 行 / 3 文件限制

---

## 9. verify 脚本标准契约

### 9.1 四分分类（每个 verify 必须声明所属类别）
| 类别 | 职责 | 示例 |
|---|---|---|
| `env_check` | 环境连通校验 | Redis/Chroma 可连、.env 变量齐全 |
| `unit_logic` | 单元逻辑校验 | dispatch 注册、schema 校验、工具单测 |
| `e2e_business` | E2E 业务验收 | Agent 完整 loop 走通 |
| `metric_eval` | 指标评测 | RAG 命中率、eval pass 率、成本 |

### 9.2 退出码约定
- `0` = 全部 pass
- 非 0 = 失败
- stderr 必须输出**失败 case + 原因**（不接受"只返回 False"）
- 禁止用 `pytest` 参数覆盖退出码逻辑

### 9.3 职责与禁令
- verify 禁止写业务主逻辑（只能调用被验模块）
- verify 可 mock 外部依赖（LLM/向量库/Redis）做离线验证
- **Generator 禁止修改 verify_*.py**；变更 verify 需 commit message 附"原断言为何不成立" + 人工审批
- RAG/Eval 类 verify 必须输出指标到 `outputs/verify_{date}.json`，含 `{task_id, category, pass, failure_type, latency_ms, token_cost}`

### 9.4 声明即实现的落地（可执行定义）
- **每个 verify 必须显式断言该 Task 在 README / backlog 锚点中声称的能力**
- 声明了"熔断" → verify 必有熔断触发与恢复断言
- 声明了"failure_type 四类" → verify 必有四类枚举断言
- 声明了"token 预算" → verify 必有超限终止断言
- **verify 无对应断言 = 视为未实现**

### 9.5 跨进程验证允许分步
> 某些验证天然需要跨进程（如"进程重启后 session 可恢复"），Trae 单会话内无法完整覆盖
- 第一步（当前 verify）：在**同一进程内**验证 session 隔离、checkpointer 写入/读取 API 正确性
- 第二步（独立验收）：人工或 CI 脚本执行"启动 → 写数据 → kill → 重启 → 读数据"链路
- verify 必须**打印清晰的第二步操作指引**，不静默跳过

---

## 10. 可靠性六件套工具注册契约
每个工具通过 `dispatch.register(name, schema, handler)` 注册，schema 必须显式声明以下 7 项，verify 逐项断言：

| 字段 | 类型 | 约束 |
|---|---|---|
| `idempotency_key` | str \| None | 写类工具必填；重放不重复写入 |
| `timeout_sec` | int | **工具自声明**，verify 仅断言"声明了且 ≤ `.env` 的 `TOOL_MAX_TIMEOUT_SEC` 上限"，不做读/写类硬编码上限 |
| `circuit_breaker` | `{fail_threshold, open_sec}` \| None | 连续失败 N 次熔断 M 秒 |
| `retry_policy` | `{max_retries, backoff, fallback_provider}` \| None | 指数退避 + jitter；多 provider 回退 |
| `cost_guard` | `{token_budget_per_trajectory}` | 单次 trajectory 上限（默认 20k） |
| `permission_tier` | enum | `auto_read \| dry_run_confirm \| explicit_confirm \| forbidden` |
| `trace_fields` | list | 必须记录 `tool_name / args / result / latency_ms / token_in / token_out` |

- 工具失败必须返回结构化错误：`{error_type, message, retryable}`
- 禁止裸抛异常
- 新增工具只允许改 `tools/` 目录 + dispatch 注册表，**禁止改 agent loop 主文件**

---

## 11. Eval 输出契约

### 11.1 字段（每条 case 必含）
`task_id / input / expected / actual / pass / failure_type / steps / tool_calls / cost / latency`

### 11.2 failure_type 枚举（四类，不允许自由文本）
- `tool_misselect`（工具选错）
- `context_pollution`（上下文污染）
- `retrieval_empty`（检索为空）
- `rule_conflict`（业务规则冲突）

### 11.3 落盘层级：**项目级**（跨 Task 持久）
- 路径：`eval/eval_{date}.json`（项目根下 `eval/` 目录，**不是** outputs 下）
- `pass` 判定必须为确定性布尔值
- 结果落盘后，**改代码前后必须 diff 此文件**才能证明优化有效
- 新增工具 / 改路由 / 改上下文顺序，必须重跑**全部 eval case** 并在 commit message 附 pass 率变化
- Task 完成后，新 case 追加到同一个 `eval_dataset.json`（项目级 eval 数据集）

---

## 12. 上下文 + Checkpointer + 权限 + Trace 契约

### 12.1 上下文四段固定顺序
`system → 会话记忆 → 检索片段 → 工具结果 → 当前 turn`
- 调整顺序必须更新 verify，并重跑 `context_pollution` 类 eval case
- 工具结果回灌前按 `TOOL_RESULT_MAX_TOKENS`（.env 定义）截断

### 12.2 Checkpointer 持久化
- 必须用 `thread_id` 隔离会话
- verify 断言：**同 thread_id 写入 → 读取恢复正确** + **跨 thread 不污染**
- 存储路径 `data/sessions/{thread_id}.sqlite`，禁止提交 git

### 12.3 权限分层
- 四层枚举：`auto_read / dry_run_confirm / explicit_confirm / forbidden`
- 写类工具执行前必须输出 dry-run 预览（diff 或拟变更 JSON）
- 不可逆操作在 dispatch 层直接 reject，不进入 handler
- verify 必须包含**权限拒绝 case**（越权调用被拦）

### 12.4 Trace 字段（字段完整性断言，不依赖 LangSmith 服务端）
- trace 落盘为 JSONL：`outputs/trace_{date}.jsonl`
- 字段必含：`trace_id / thread_id / step / tool / args / result / latency_ms / tokens / permission_tier / error`
- verify 断言的是 **JSONL 字段完整性**，不是 LangSmith 上有数据
- LangSmith 在线埋点为可选（无 Key 时降级为离线 JSONL，见 §8.3）

---

## 13. 模块分层 import 边界
> **前置依赖：B-1（全搬 Week01-06）+ B0（core/ 底座）**，本 Task 完成后立即执行

```
core/           # 基础 harness：记忆、调度、dispatch、trace、权限拦截、六件套注册表
rag/            # 检索、embedding、rerank、chunking
agent/          # agent loop、状态图、工具、LangGraph
business/       # 业务逻辑（客服 customer_service / 投研 research_agent 等）
observability/  # Prometheus、LangSmith、日志、熔断、幂等、cost guard
eval/           # eval_dataset.json、run_eval、rag_eval
```

- **下层不允许反向 import 上层业务代码**（`core/` 不可 import `business/`）
- verify 脚本只允许导入**对外暴露接口**（不直接 import `core/` 内部实现）
- `core/` 由 B0 一次性建好，后续只读 import；修改需人工审批

---

## 14. 单元目录标准结构
> **前置依赖：B-1（全搬）**，全搬后 Week01-06 统一走此结构

```
{module}/{taskID}/
├── README.md           # 任务描述 + 验收清单（勾选状态）+ 简历锚点
├── {module}.py         # 实现
├── verify_{module}.py  # 红→绿验证脚本（含 category 声明）
├── .task_meta.json     # task_id / 依赖 / 状态 / verify 结果 / 锚点版本
└── outputs/            # 中间产物（step-n.json、trace_.jsonl、eval_.json）
```

- 缺少任一文件 → PostToolUse Hook 阻断
- README 中的验收清单必须与实际 verify 结果一致，**不允许手工勾选**
- 路径示例：`rag/B11/query_transform.py`、`business/B36/agent_loop.py`

---

## 15. 对比实验产物落盘
> **降级方案**：当前阶段 verify 输出 JSON 即可，`compare.md` 人工补（不自动生成）

- 路径：`compare/{task_name}/`
- 必含：`run_crewai.json` / `run_autogen.json` / `compare.md`（人工写）
- `compare.md` 必须含**具体发散/收敛证据**，可引用 case_id
- 禁止"感觉更好"式结论
- 对比实验的 eval case 必须与项目级 `eval/eval_dataset.json` 中对应 case 一致

---

## 16. 跨会话摘要落盘
- 每个 Task 完成后生成 `summary_{task_id}.md`：做了什么、verify 结果、遗留问题
- 新会话加载 backlog 时**只读 summary 摘要**，不加载完整源码
- summary 提交 git，作为"按周推进"的证据

---

## 17. 落盘路径速查

| 产物 | 路径 | 层级 | git 入库 |
|---|---|---|---|
| Eval 数据集 + 报告 | `eval/eval_dataset.json` / `eval/eval_{date}.json` | 项目级 | ✅ |
| Trace JSONL | `outputs/trace_{date}.jsonl` | Task 级 | ✅（脱敏后） |
| 投研中间产物 | `business/research_agent/outputs/run_{ts}/step_n.json` | Task 级 | ✅ |
| Checkpointer session | `data/sessions/{thread_id}.sqlite` | 运行时 | ❌ |
| Verify 指标快照 | `outputs/verify_{date}.json` | Task 级 | ✅ |
| 对比实验产物 | `compare/{task_name}/` | 项目级 | ✅ |
| Task 摘要 | `summary_{task_id}.md` | Task 级 | ✅ |
| .task_meta.json | `{module}/{taskID}/.task_meta.json` | Task 级 | ✅ |
