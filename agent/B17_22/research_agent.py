"""
agent/B17_22/research_agent.py — Task B22 Research Agent：RAG 知识库 + 搜索工具 路由
===================================================================================
核心能力（backlog 双验收项）：
    1. ✅ 知识库问题 → Chroma 向量检索（week01 demo.pdf）
    2. ✅ 外部问题   → FakeSearchTool 模拟搜索

路由策略：
    ask(query):
        │
        ▼
    ┌─ Chroma 向量检索（top-k）
    │    如果 top-1 score 够好 → source="vector"（知识库覆盖）
    │    如果 top-1 score 差   → 触发搜索工具
    │
    ▼
    ┌─ FakeSearchTool.search(query)
    │    返回预设搜索结果（GPT-5 / Tesla FSD / Apple Intelligence 等）
    │    source="search"
    │
    ▼
    返回 {"answer", "source", "contexts", "grounded"}

设计说明：
    - 复用 week01.vector_store（Chroma + FastHashEmbedding）
    - 复用 week01.load_split（PDF 加载 + 切分）
    - FakeSearchTool 用关键词匹配返回预设结果（零依赖）
运行：uv run python agent/B17_22/research_agent.py --query "retrieval augmented generation 是什么？"
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


# ===========================================================================
# Step 0：复用 week01 组件（动态 import 避免硬路径）
# ===========================================================================
def _ensure_sys_path() -> None:
    """确保 ROOT 和 WEEK01 在 sys.path 里。"""
    root = Path(__file__).resolve().parent.parent
    for p in [str(root), str(root / "week01")]:
        if p not in sys.path:
            sys.path.insert(0, p)


_ensure_sys_path()


# ===========================================================================
# Step 1：FakeSearchTool（模拟外部搜索）
# ===========================================================================
class FakeSearchTool:
    """模拟搜索引擎。按关键词匹配返回预设结果。

    实际生产会接 Tavily / SerpAPI / DuckDuckGo。
    """

    _PRESETS: Dict[str, List[str]] = {
        # AI 大模型
        "gpt-5": [
            "GPT-5 是 OpenAI 于 2024 年发布的下一代大语言模型，支持多模态输入输出，"
            "参数规模预计超过 1 万亿，在 Reasoning、Math、Code 等能力上显著提升。",
            "GPT-5 新增了 Agent 原生支持，可以自主分解复杂任务并调用工具链完成。",
        ],
        "gpt-4o": [
            "GPT-4o 是 OpenAI 2024 年 5 月发布的实时多模态模型，支持音频/视频输入，"
            "延迟低至 200ms，适合实时语音对话场景。",
        ],
        "claude-3.5": [
            "Claude 3.5 Sonnet 是 Anthropic 2024 年推出的模型，在代码生成、长上下文处理上表现突出，"
            "支持 200K token 上下文窗口。",
        ],
        # 公司产品
        "tesla": [
            "特斯拉 2024 年更新了 FSD v12，完全端到端神经网络，取消了显式规则，"
            "通过大规模驾驶数据训练实现端到端决策。",
        ],
        "apple": [
            "Apple Intelligence 是苹果 2024 年发布的端侧 AI 系统，整合了 Siri、系统级文本理解，"
            "支持写作辅助、图像生成等能力，数据不上传云端。",
        ],
        # 技术概念（week01 demo.pdf 里也有，边界情况）
        "rag": [
            "RAG（Retrieval-Augmented Generation）是 2023 年兴起的架构，"
            "解决大模型幻觉问题，通过从外部知识库检索相关文档来增强生成。",
        ],
        "vector database": [
            "主流向量数据库包括 Chroma、Milvus、Pinecone、Weaviate、Qdrant、FAISS，"
            "各自在扩展性、易用性、云服务上有不同侧重。",
        ],
    }

    def search(self, query: str, top_k: int = 3) -> List[Dict[str, str]]:
        """搜索 query，返回 top-k 条结果（每条含 title + content）。"""
        q_lower = query.lower()
        results = []

        # 匹配预设
        for keyword, contents in self._PRESETS.items():
            if keyword in q_lower or keyword in query:
                for c in contents[:top_k]:
                    results.append({
                        "title": f"[FakeSearch] {keyword} 相关",
                        "content": c,
                        "source_url": f"https://example.com/search?q={keyword}",
                    })

        if not results:
            # Fallback：通用搜索结果
            results.append({
                "title": "[FakeSearch] 通用搜索结果",
                "content": f"关于 '{query}'，搜索引擎返回了若干相关网页。"
                           f"（这是 FakeSearchTool 模拟的占位结果）",
                "source_url": "https://example.com/search",
            })

        return results[:top_k]


# ===========================================================================
# Step 2：Chroma 向量检索（封装 week01 组件）
# ===========================================================================
class VectorRetriever:
    """Chroma 向量检索器（复用 week01 demo.pdf + FastHashEmbedding）。"""

    def __init__(self, pdf_path: Optional[str | Path] = None,
                 collection_name: str = "research_agent_kb"):
        self.pdf_path = Path(pdf_path) if pdf_path else \
            Path(__file__).resolve().parent.parent / "week01" / "demo.pdf"
        self.collection_name = collection_name
        self.collection = None

    def _lazy_init(self) -> None:
        """首次调用时才初始化 Chroma（惰性 + 幂等）。"""
        if self.collection is not None:
            return

        from rag.B1_10.vector_store import build_vector_store  # noqa: F401
        from rag.B1_10.load_split import load_pdf, recursive_split

        # 1. 加载 PDF + 切分
        pages = load_pdf(str(self.pdf_path))
        all_text = "\n\n".join(pages)
        chunks = recursive_split(all_text, chunk_size=400, overlap=50)

        # 2. 构建 Chroma（FastHash embedding，复用 week01）
        # chroma_path: Chroma 持久化目录（在项目根 chroma_data 下）
        chroma_dir = Path(__file__).resolve().parent.parent / "chroma_data"
        chroma_dir.mkdir(parents=True, exist_ok=True)
        self.collection = build_vector_store(
            chunks=chunks,
            chroma_path=str(chroma_dir),
            collection_name=self.collection_name,
            embedding="default",
        )

    def retrieve(self, query: str, top_k: int = 3) -> List[Dict[str, Any]]:
        """检索 top-k chunk。返回 [{content, distance}, ...]。"""
        self._lazy_init()
        from rag.B1_10.vector_store import query as vec_query
        return vec_query(self.collection, query_text=query, top_k=top_k)


# ===========================================================================
# Step 3：ResearchAgent 主类（路由 + 融合）
# ===========================================================================
class ResearchAgent:
    """研究 Agent：RAG 知识库 + 外部搜索路由。"""

    # distance 阈值：Chroma 返回 distance，越低越相似。
    # week01 demo.pdf 的 distance 范围大约 0.8~1.5。
    # 设 1.2 为分界线：top-1 distance <= 1.2 算知识库覆盖。
    VECTOR_DISTANCE_THRESHOLD = 1.2

    def __init__(self, vector_retriever: Optional[VectorRetriever] = None,
                 search_tool: Optional[FakeSearchTool] = None):
        self.retriever = vector_retriever or VectorRetriever()
        self.search = search_tool or FakeSearchTool()

    # --------------------------------------------------------------
    def ask(self, query: str, top_k: int = 3) -> Dict[str, Any]:
        """完整链路：route（意图判断）→ 检索 → 搜索（如需）→ 回答。

        路由（routing）策略：
            is_internal = top-1 distance <= THRESHOLD → source="vector"（知识库覆盖）
            is_external = top-1 distance > THRESHOLD → source="search"（走 FakeSearchTool）

        Returns:
            dict: {
                "answer": str,
                "source": "vector" | "search" | "hybrid",
                "vector_results": [...],
                "search_results": [...],
                "grounded": bool,
            }
        """
        # Step 1: 先走 Chroma 向量检索（知识库路径）
        vector_results = self._safe_vector_retrieve(query, top_k)

        # Step 2: 路由判断 — 是否 should_search（需要走外部搜索工具）
        top1_distance = vector_results[0].get("distance", 999) if vector_results else 999
        is_internal = len(vector_results) > 0 and top1_distance <= self.VECTOR_DISTANCE_THRESHOLD
        should_search = not is_internal

        search_results = []
        source_parts = []

        if is_internal:
            source_parts.append("vector")
        else:
            # is_external: 知识库没覆盖 → 调搜索工具（routing 路由到 FakeSearchTool）
            search_results = self.search.search(query, top_k=top_k)
            source_parts.append("search")

        # Step 3: 格式化回答（融合两条路径的结果）
        answer = self._format_answer(query, vector_results, search_results, is_internal)
        source = "+".join(source_parts) if len(source_parts) > 1 else source_parts[0]

        return {
            "answer": answer,
            "source": source,
            "vector_results": vector_results,
            "search_results": search_results,
            "grounded": is_internal,
        }

    # --------------------------------------------------------------
    def _safe_vector_retrieve(self, query: str, top_k: int) -> List[Dict]:
        """安全调用向量检索（不崩溃）。"""
        try:
            return self.retriever.retrieve(query, top_k=top_k)
        except Exception as e:
            print(f"  ⚠️ 向量检索异常: {e}")
            return []

    # --------------------------------------------------------------
    def _format_answer(self, query, vector_results, search_results, vector_confident) -> str:
        """把检索结果格式化成自然语言回答。"""
        answer_parts = []

        if vector_confident and vector_results:
            answer_parts.append("📚 根据内部知识库（demo.pdf）检索到的内容：\n")
            for i, r in enumerate(vector_results[:2], 1):
                content = r.get("content", "")[:150]
                answer_parts.append(f"  [{i}] {content}...")
        else:
            if search_results:
                answer_parts.append("🌐 根据模拟搜索工具返回的结果：\n")
                for i, r in enumerate(search_results[:2], 1):
                    title = r.get("title", "")
                    content = r.get("content", "")[:150]
                    answer_parts.append(f"  [{i}] {title}\n      {content}...")
            else:
                answer_parts.append("❌ 未能找到相关信息。")

        return "\n".join(answer_parts)


# ===========================================================================
# Step 4：CLI 入口
# ===========================================================================
def run_demo(query: str) -> None:
    """完整演示：知识库问题 + 外部问题。"""
    print("=" * 60)
    print("  🔍 Task B22 Research Agent Demo")
    print("=" * 60)

    agent = ResearchAgent()

    print(f"\n  🧑 Query: {query}")
    result = agent.ask(query)

    print(f"\n  📋 Result:")
    print(f"     source:  {result['source']}")
    print(f"     grounded: {result['grounded']}")
    print(f"\n  💬 Answer:")
    print(f"  {result['answer']}")

    print("\n" + "=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Research Agent Demo")
    parser.add_argument("--query", default="retrieval augmented generation 是什么？",
                        help="研究问题")
    args = parser.parse_args()

    run_demo(args.query)
