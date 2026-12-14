# AGENTS.md｜Harness 三层记忆 + 双阶段 Hook 契约
> 【不可协商原则】每次 Trae 会话启动，优先读取本文件
> Harness 四件套：三层记忆 + PreToolUse（生成前）+ PostToolUse（写盘前）+ 声明即实现
> 项目口径：**实验型工程原型**，不宣称生产级 SLA；所有机制为可运行、可验证、可演示

## 🏛️ 第一层：原则记忆（永久常驻，不可修改）
1. 包管理器：uv，python3.11，禁止 pip / conda（含 `subprocess("pip ...")` 等代码级绕行）
2. 执行模式：分批 Vibe 编码，严格读取当前 TaskID，禁止越界开发
3. 交付强制项：每一份代码必须配套 `verify_*.py` 验证脚本
4. 禁止省略代码，禁止 `# 省略` 占位；密钥禁止硬编码
5. 会话中断续写规则：只补全指定文件、指定位置，不重写全部
6. TDD 顺序：先红测（verify），再最小实现，直到变绿
7. Generator 不自判卷：verify 脚本、人工/evaluator 独立验收；**Generator 禁止修改 verify_*.py**
8. Agent 接收外部输入，必须附带基础输入清洗、防 prompt 注入逻辑，缺失则阻断
9. **共享底座规则**：`core/` 由 Task **B0** 一次性建好，后续 Task 只允许 import 引用，不允许修改；修改 `core/` 需人工审批
10. **声明即实现**：backlog / README / commit message 锚点中出现的能力词，代码必有对应实现，verify 必有对应断言

## 📋 第二层：任务记忆（单次会话有效）
- 会话开始加载 `03_task_backlog.md` 当前单行 Task 信息，不加载全量 backlog
- 仅保留：TaskID、任务描述、交付产物、验收清单、简历锚点版本号
- 历史 Task 只保留摘要（`summary_{task_id}.md`），不加载完整源码
- **Task 之间共享 spec（AGENTS.md / 02_spec.md），但不自动带入上一个 Task 的业务变量与运行时状态**

## 🧠 第三层：临时上下文记忆（会话结束丢弃）
- 当前报错日志、本地运行输出、调试参数
- 临时测试文件路径、测试用例输入

## ⛓️ Hook 分级说明
> 退出码 **2** = 硬性阻断，**1** = 警告放行（允许带警告生成）

---

## ⛓️ PreToolUse 前置 Hook（生成前自动校验）
> 触发时机：Trae 生成代码动作发生前，检查 prompt / 意图
> 按「硬性 → 警告」顺序逐条校验，命中硬性立即阻断

### 硬性阻断（退出码 2）— 5 条
| # | 校验项 | 规则 |
|---|---|---|
| P-H1 | 包管理器 | 是否使用 pip / conda（含 `subprocess("pip ...")` 绕行）→ 阻断 |
| P-H2 | 越界开发 | 是否生成当前 Task 之外模块 / 不在 backlog 上的新文件 → 阻断（`core/` 只读 import 例外） |
| P-H3 | 密钥硬编码 | 是否硬编码密钥、token、API Key → 阻断 |
| P-H4 | 意图预判 | 预估产出文件数 >3 或 预估代码 >600 行且未做拆分 → 阻断（verify / 配置 / `core/` 首次建立豁免） |
| P-H5 | 缺 verify | 计划生成业务代码但无配套 `verify_*.py` → 阻断 |

### 警告放行（退出码 1）— 3 条
| # | 校验项 | 规则 |
|---|---|---|
| P-W1 | prompt 注入防护缺失 | 面向用户输入的 Agent 代码缺输入清洗 → 警告并自动插入基础防护模板 |
| P-W2 | import 未声明 | 是否 import 了未在 pyproject.toml 声明的包 → 警告，放行但要求 commit 时补 `uv add` |
| P-W3 | 外部依赖绕行 | 是否发起未知域外部请求（`requests.get(未知域)`）→ 警告，放行但要求标注依赖 |

---

## ⛓️ PostToolUse 后置 Hook（写盘前自动校验）
> 触发时机：Trae 生成代码完成、写入磁盘前，检查实际产出
> 按「硬性 → 警告」顺序逐条校验，命中硬性立即阻断

### 硬性阻断（退出码 2）— 6 条
| # | 校验项 | 规则 |
|---|---|---|
| Q-H1 | 代码截断 | 实际出现 `# 省略`、`...` 占位、截断函数 → 阻断 |
| Q-H2 | 缺 verify | 业务代码已写入但无 `verify_*.py` → 阻断 |
| Q-H3 | 声明即实现 | backlog / README / commit message 锚点中出现的能力词（熔断 / 幂等 / token 预算 / 权限分层 / trace / eval / failure_type），代码无对应实现 或 verify 无对应断言 → 阻断 |
| Q-H4 | verify 被篡改 | 本次 diff 涉及 `verify_*.py`，commit message 无"原断言为何不成立"说明 → 阻断；须人工审批 |
| Q-H5 | `core/` 越权 | 本次 diff 涉及 `core/` 且未经人工审批 → 阻断 |
| Q-H6 | 文件数超限 | 实际文件数 >3 或 单文件 >600 行（不含豁免）→ 阻断 |

### 警告放行（退出码 1）— 6 条
| # | 校验项 | 规则 |
|---|---|---|
| Q-W1 | import 未声明 | 实际 import 了未在 pyproject.toml 声明的包 → 警告 |
| Q-W2 | 硬编码风险 | 疑似密钥占位但未硬编码（如 `api_key = ""`）→ 警告 |
| Q-W3 | 日志不规范 | 非 loguru 日志 → 警告，建议统一 |
| Q-W4 | 缺 docstring | 函数无 docstring → 警告 |
| Q-W5 | trace_id 缺失 | Agent 链路日志未携带 trace_id → 警告 |
| Q-W6 | TDD 顺序反转 | 先写实现后写 verify → 警告（允许例外，但建议补红测记录） |

---

## 📌 Trae 会话启动固定入口话术（复制直接用）
> 读取 AGENTS.md，读取 backlog 中【{TaskID}】，严格遵守双阶段 Hook 规则，仅完成当前任务，输出符合 02_spec.md 规范的产物

## 🧾 Hook 执行日志
> 每次会话启动后，先跑一次 Hook 自检并打印：
> - PreToolUse 硬性校验结果（5/5 pass 或具体阻断项）
> - 当前 Task 对应的简历锚点版本号
> - core/ 只读模式确认
