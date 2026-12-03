# rag
一句话：检索增强生成，把外部文档召回给大模型，减少幻觉。
- 基础链路：文档加载 → 分块 → embedding → 向量库存储 → 查询改写 → 召回 → 重排 → 组装 Prompt → LLM 生成
- 模块拆分：load_split、vector_store、retrieve、rag_core
- 评估：RAGAs 指标 faithfulness、answer_relevancy
- 约束：文档外问题拒绝编造答案；用户输入做清洗防注入
- 可复用：能力封装进 utils，供 week01～week07 项目复用
