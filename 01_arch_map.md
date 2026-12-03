# 01_arch_map.md | 现状&目标架构地图
> Vibe Step 2 现状梳理与设计，提交Git

## 1. 目录树
agent-8w-study/
├── 00_goal.md
├── 01_arch_map.md
├── 02_spec.md
├── 03_task_backlog.md
├── 05_global_checklist.md
├── 06_local_env_guide.md
├── 07_review_report.md
├── 04_harness/
│   ├── AGENTS.md
│   ├── README_HARNESS.md
│   └── context_strategy.md
├── utils/          # 全局公共工具：日志、env加载、trace、重试、输入清洗
├── week01/        # Naive RAG + FastAPI
├── week02/        # Advanced RAG Hybrid / RAGAs / Milvus
├── week03/        # Agent ToolCall / Memory / LangGraph
├── week04/        # 性能优化、缓存、批处理、压测
├── week05/        # 可观测、Prometheus、LangSmith、全栈compose
├── week06/        # Multi-Agent AutoGen / CrewAI
├── week07_08/     # 两个简历级项目
│   ├── project_customer_service
│   └── project_research_agent
├── notes/         # 学习笔记、评估报告
├── .env.example
├── .gitignore
├── pyproject.toml
└── README.md



## 2. 依赖栈图谱
- 运行核心：python3.11 + uv
- Agent框架：langchain>=1.0，langgraph
- 向量库：Chroma（本地轻量）、Milvus（单机容器）
- Web服务：FastAPI + uvicorn
- 检索增强：ragas、rank_bm25、sentence-transformers
- 多智能体：pyautogen、crewai
- 缓存：redis-py
- 观测：prometheus-client、loguru、langsmith-sdk
- 测试&压测：pytest、locust、py-spy
- 容器：docker / docker compose v2

## 3. 模块依赖关系
1. week01：基础底座，所有上层模块依赖其RAG基础能力
2. week02：依赖week01文档加载、分块逻辑，升级检索策略
3. week03：依赖week01向量检索，增加Agent、Tool、Memory
4. week04：通用性能组件，可复用在任意RAG/Agent服务
5. week05：通用可观测底座，全模块复用埋点、日志规范
6. week06：多Agent模块，低依赖，可独立迭代
7. week07_08：聚合前面所有模块能力，组装成完整业务项目

## 4. 切片规则（用于Task拆分）
- 单个Task产出：最多2~3个源码文件
- 单Task代码上限：≤600行
- 超上限则拆分为新Task
- 一个Task = 一次Trae会话输入
