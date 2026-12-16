# RAG 技术介绍

## 什么是 RAG

RAG（Retrieval-Augmented Generation）即检索增强生成，
是一种将**外部知识检索**与**LLM 生成**结合的技术。

## 核心流程

1. **加载**：PDF/MD/TXT → 原始文本
2. **切分**：递归字符切分 → 小 chunk
3. **向量化**：Embedding 模型 → 向量
4. **存储**：Chroma/FAISS → 向量库
5. **检索**：query → 最相似的 chunk
6. **生成**：LLM + 检索到的 context → 回答

## 关键优势

- **知识新鲜**：不需要重新训练模型
- **可解释**：每个回答有 source chunk 可追溯
- **成本低**：比 fine-tuning 便宜得多
