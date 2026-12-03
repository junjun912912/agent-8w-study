# 03_task_backlog.md | 任务看板 Backlog
> Vibe Step3，串行执行，前序验收通过，才启动下一个Task

| TaskID | 归属模块 | 任务描述 | 前置依赖 | 交付产物 | 验收勾选清单 |
| ---- | ---- | ---- | ---- | ---- | ---- |
| B1 | Harness底座 | 项目根初始化、目录创建、.gitignore、.env.example、基础README | 无 | 目录骨架、.env.example、.gitignore | - [ ] uv init成功<br>- [ ] 目录结构和arch_map对齐<br>- [ ] .gitignore规则齐全 |
| B2 | Harness底座 | 基础公共依赖 + .check_env.py 环境校验脚本 + utils基础文件 | B1 | uv add命令、.check_env.py、utils公共基础 | - [ ] uv run .check_env.py 返回True<br>- [ ] 导入基础包无报错 |
| B3 | Harness底座 | docker校验脚本 + 最小docker compose测试yaml | B2 | docker_verify.py、compose-verify.yml | - [ ] docker info / compose version 校验脚本可执行 |
| B4 | week01 | FastAPI hello demo main.py + verify脚本 | B3 | week01/main.py、week01/verify_main.py | - [ ] uv run启动服务<br>- [ ] /docs页面可访问，参数校验生效 |
| B5 | week01 | agent_demo.py LangChain v1简单时间工具Agent | B4 | week01/agent_demo.py、verify_agent_demo.py | - [ ] 正常打印Thought-Action-Observation链路<br>- [ ] 返回正确时间 |
| B6 | week01 | load_split.py PDF加载、递归文本切分，pypdf | B5 | week01/load_split.py、verify_load.py | - [ ] 可读取demo.pdf<br>- [ ] 输出分块数量、文本预览 |
| B7 | week01 | vector_store.py chroma + embedding入库&检索 | B6 | week01/vector_store.py、verify_vector.py | - [ ] 生成chroma持久目录<br>- [ ] 相似检索返回3条chunk |
| B8 | week01 | rag_core.py RAG核心链路：检索+prompt组装+LLM回答（无接口） | B7 | week01/rag_core.py、verify_rag_core.py | - [ ] 文档内问题回答正确<br>- [ ] 文档外问题拒绝编造 |
| B9 | week01 | rag_api.py FastAPI封装RAG接口 + verify_api.py | B8 | week01/rag_api.py、verify_api.py | - [ ] POST接口正常响应RAG答案<br>- [ ] swagger可调试 |
| B10 | week01 | week01 Dockerfile + docker-compose-week01.yml | B9 | Dockerfile、docker-compose-week01.yml | - [ ] compose up -d 启动成功<br>- [ ] 容器内接口可访问 |
| B11 | week02 | query_transform.py HyDE + MultiQuery查询改写 | B10 | week02/query_transform.py、verify_query_transform.py | - [ ] 输出原始query + 多条改写query |
| B12 | week02 | hybrid_retrieve.py BM25+向量融合 + cross-encoder rerank | B11 | week02/hybrid_retrieve.py、verify_hybrid.py | - [ ] 可开关rerank，打印顺序变化 |
| B13 | week02 | rag_eval.py RAGAs评估脚本、测试数据集 | B12 | week02/rag_eval.py、eval_dataset.json | - [ ] 输出faithfulness、answer_relevancy指标 |
| B14 | week02 | milvus_demo.py Milvus SDK增删查 + milvus单机compose | B13 | week02/milvus_demo.py、milvus-compose.yml | - [ ] 集合创建、插入、检索、删除无报错 |
| B15 | week02 | parse_complex_pdf.py MinerU解析带表格PDF | B14 | week02/parse_complex_pdf.py、verify_parse.py | - [ ] 表格文本成功提取 |
| B16 | week02 | advanced_rag_api.py Milvus后端+HyDE+混合检索RAG接口 | B15 | week02/advanced_rag_api.py、verify_adv_rag.py | - [ ] 和week01同测试集，RAGAs指标提升 |
| B17 | week03 | react_demo.py ReAct基础Agent、自定义工具 | B16 | week03/react_demo.py、verify_react.py | - [ ] 自动调用工具，完整Thought链路 |
| B18 | week03 | sql_agent.py SQLite自然语言转SQL Agent | B17 | week03/sql_agent.py、verify_sql.py、test.db | - [ ] 自然语言查询返回数据库结果 |
| B19 | week03 | struct_func_call.py Pydantic结构化FunctionCall输出 | B18 | week03/struct_func_call.py、verify_struct.py | - [ ] 返回合法pydantic对象，格式稳定 |
| B20 | week03 | agent_memory.py LangGraph checkpointer thread会话隔离 | B19 | week03/agent_memory.py、verify_memory.py | - [ ] 不同thread记忆隔离，重启可恢复会话 |
| B21 | week03 | agent_retry_middleware.py 工具异常捕获、重试逻辑 | B20 | week03/agent_retry_middleware.py、verify_retry.py | - [ ] 可重试错误自动重试，致命错误友好返回 |
| B22 | week03 | research_agent.py RAG知识库+模拟搜索工具研究助手 | B21 | week03/research_agent.py、verify_research.py | - [ ] 知识库问题走向量检索，外部问题调用搜索工具 |
| B23 | week04 | profile_demo.py py-spy性能采样脚本 | B22 | week04/profile_demo.py | - [ ] 可录制火焰图，识别耗时热点 |
| B24 | week04 | cache_demo.py Redis装饰器缓存embedding/LLM结果，命中率统计 | B23 | week04/cache_demo.py、verify_cache.py | - [ ] 重复请求命中缓存，不调用LLM/Embedding |
| B25 | week04 | async_rag_api.py 异步FastAPI + aiohttp | B24 | week04/async_rag_api.py、verify_async.py | - [ ] 并发请求不阻塞服务 |
| B26 | week04 | batch_emb.py 批量Embedding + locust压测脚本 | B25 | week04/batch_emb.py、locustfile.py | - [ ] 批量耗时低于循环逐条；locust可启动压测 |
| B27 | week05 | trace_demo.py LangSmith链路埋点接入Agent | B26 | week05/trace_demo.py、verify_trace.py | - [ ] LangSmith后台可看到完整trace链路 |
| B28 | week05 | metrics_api.py Prometheus埋点：QPS、缓存命中、错误计数 | B27 | week05/metrics_api.py、verify_metrics.py | - [ ] /metrics端点输出对应指标，随请求变化 |
| B29 | week05 | observability_compose.yml Prometheus+Grafana编排 | B28 | observability_compose.yml、grafana面板json | - [ ] compose拉起，grafana可加载指标图表 |
| B30 | week05 | full_stack_compose.yml 一站式：FastAPI + Milvus + Redis + JSON日志 | B29 | full_stack_compose.yml、log_config.py | - [ ] 一键拉起整套可观测RAG服务 |
| B31 | week06 | autogen_groupchat_demo.py AutoGen GroupChat基础示例 | B30 | week06/autogen_groupchat_demo.py、verify_autogen.py | - [ ] 多个agent轮流对话完成任务 |
| B32 | week06 | autogen_dev_team.py 研究员/程序员/测试员小组Agent | B31 | week06/autogen_dev_team.py、verify_team.py | - [ ] 输入需求，协作产出代码 |
| B33 | week06 | crewai_travel_crew.py CrewAI任务流旅行规划 | B32 | week06/crewai_travel_crew.py、verify_crew.py | - [ ] 按任务节点输出完整旅行方案 |
| B34 | week07_08 | project_customer_service 智能客服RAG完整项目 | B33 | project_customer_service/全套代码、compose、README、verify | - [ ] git clone + uv sync + compose up 一键跑通<br>- [ ] 数据库优先查询 + RAG兜底 + 监控 |
| B35 | week07_08 | project_research_agent CrewAI投研多Agent报告系统 + 项目汇总文档 | B34 | project_research_agent/全套、最终面试文档 | - [ ] 自动检索、汇总、生成报告<br>- [ ] 全项目checklist全部打勾 |
