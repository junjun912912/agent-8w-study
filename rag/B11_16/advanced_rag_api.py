"""
rag/B11_16/advanced_rag_api.py — Task B16 增强版 RAG API
======================================================
串联 Week01 + Week02 全部组件：
    B11  HyDE + MultiQuery       (week02.query_transform)
    B12  BM25 + RRF + rerank     (week02.hybrid_retrieve)
    B14  Milvus 探测 + 降级      (week02.milvus_demo)
    B07  Chroma / FastHash 降级  (week01.vector_store)

对比 Week01 rag_api.py：
    Week01：query → embed → Chroma → Fake 回答
    Week02：query → HyDE/MultiQuery → embed → Milvus/Chroma
            + BM25 → RRF → rerank → 更好的 contexts → Fake 回答

设计说明：
    - 与 Week01 接口对齐：ask(question) → {answer, grounded, contexts}
    - Milvus 可用 → 真存真用；不可用 → 自动降级 Chroma
    - HyDE/MultiQuery/混合检索/rerank 全部可开关
    - B13 rag_eval.py 同 eval_dataset.json 评估
运行：uv run python rag/B11_16/advanced_rag_api.py --pdf rag/B1_10/demo.pdf --query "what is RAG"
"""

from __future__ import annotations

import argparse
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

# 模块级 ROOT（类内延迟查找，文件顶部定义）
ROOT = Path(__file__).resolve().parent.parent


# ===========================================================================
# Step 1：初始化（加载 PDF → 切分 → Milvus/Chroma 入库）
# ===========================================================================
class AdvancedRAGAPI:
    """增强版 RAG API（Milvus + HyDE + 混合检索 + rerank）。"""

    def __init__(
        self,
        pdf_path: str | Path,
        top_k: int = 5,
        use_hyde: bool = True,
        use_multi: bool = True,
        use_hybrid: bool = True,
        use_rerank: bool = True,
    ):
        self.pdf_path = str(pdf_path)
        self.top_k = top_k
        self.use_hyde = use_hyde
        self.use_multi = use_multi
        self.use_hybrid = use_hybrid
        self.use_rerank = use_rerank

        # --- 1. 加载 + 切分 ---
        from rag.B1_10.load_split import load_pdf, recursive_split
        pages = load_pdf(self.pdf_path)
        non_empty = [p for p in pages if p.strip()]
        all_text = "\n\n".join(non_empty)
        self.chunks = recursive_split(all_text, chunk_size=400, overlap=50)
        print(f"  📦 PDF loaded: {len(pages)} pages → {len(self.chunks)} chunks")

        # --- 2. BM25 初始化（week02.hybrid_retrieve）---
        from rag.B11_16.hybrid_retrieve import BM25Search
        self.bm25 = BM25Search(self.chunks)
        print(f"  🧮 BM25Search initialized (N={self.bm25.N})")

        # --- 3. Milvus 探测 → 入库（降级 Chroma）---
        from rag.B11_16.milvus_demo import (
            milvus_available, create_collection, insert_rows,
            fast_hash_embed, ROOT as _WEEK02_ROOT,
        )
        from rag.B1_10.vector_store import build_vector_store

        self._milvus_ok = milvus_available()
        self._collection = None
        self._vec_backend = "chroma"  # 默认 Chroma

        if self._milvus_ok:
            try:
                col_name = f"advanced_rag_{uuid.uuid4().hex[:8]}"
                self._collection = create_collection(col_name, dim=300)
                rows = [
                    {"id": i, "text": c, "embedding": fast_hash_embed(c)}
                    for i, c in enumerate(self.chunks)
                ]
                n = insert_rows(self._collection, rows)
                self._vec_backend = "milvus"
                self._milvus_col_name = col_name
                print(f"  🟢 Milvus backend: collection={col_name}, inserted={n}")
            except Exception as e:
                print(f"  ⚠️  Milvus 入库失败 ({e})，降级 Chroma")
                self._milvus_ok = False

        if not self._milvus_ok:
            # 降级 Chroma
            chroma_dir = ROOT / "chroma_data" / f"advanced_rag_{uuid.uuid4().hex[:6]}"
            self._collection = build_vector_store(
                self.chunks, str(chroma_dir),
                collection_name="advanced_rag_fallback",
            )
            self._vec_backend = "chroma"
            print(f"  🟡 Chroma fallback backend: dir={chroma_dir.name}")

        print(f"  🔧 配置: HyDE={use_hyde}, MultiQuery={use_multi}, "
              f"Hybrid={use_hybrid}, Rerank={use_rerank}")

    # ----------------------------------------------------------------
    # 内部：向量检索（Milvus 或 Chroma）
    # ----------------------------------------------------------------
    def _vector_search(self, query_text: str, query_vec: List[float], top_k: int) -> List[Dict]:
        """向量检索：根据 _vec_backend 选择 Milvus 或 Chroma。"""
        from rag.B1_10.vector_store import query as chroma_query
        from rag.B11_16.milvus_demo import search as milvus_search

        if self._vec_backend == "milvus" and self._milvus_ok:
            raw = milvus_search(self._collection, query_vec, top_k=top_k)
            # 统一格式：{content, distance, source}
            out = []
            for r in raw:
                out.append({
                    "content": r.get("text", ""),
                    "distance": r.get("distance", 1.0),
                    "source": "milvus",
                })
            return out

        # Chroma 降级
        raw = chroma_query(self._collection, query_text, top_k=top_k)
        out = []
        for r in raw:
            out.append({
                "content": r.get("content", ""),
                "distance": r.get("distance", 1.0),
                "source": "chroma",
            })
        return out

    # ----------------------------------------------------------------
    # 内部：混合检索（BM25 + 向量 + RRF + rerank）
    # ----------------------------------------------------------------
    def _hybrid_search(self, query: str, query_vec: List[float], top_k: int) -> List[Dict]:
        """混合检索：week02.hybrid_retrieve 完整链路。"""
        from rag.B11_16.hybrid_retrieve import (
            bm25_search, rrf_fuse, cross_encoder_rerank,
        )

        # BM25
        bm25_results = bm25_search(self.chunks, query, top_k=top_k * 2)

        # 向量
        vec_results = self._vector_search(query, query_vec, top_k=top_k * 2)

        # RRF
        fused = rrf_fuse(bm25_results, vec_results, top_k=top_k * 2)

        # Rerank（可开关）
        if self.use_rerank:
            return cross_encoder_rerank(fused, query, top_k=top_k)
        return fused[:top_k]

    # ===========================================================================
    # Step 2：ask() — 主入口（串联 HyDE/MultiQuery/混合检索 → 回答）
    # ===========================================================================
    def ask(self, question: str) -> Dict[str, Any]:
        """完整 RAG 链路：HyDE → embed → 混合检索 → contexts → 回答。

        Returns:
            dict: {
                "answer": str,        # 最终回答
                "grounded": bool,     # 是否文档内问题（Week01 兼容字段）
                "contexts": list[dict],  # 检索到的 chunk
                "query": str,         # 原始 query
                "hyde_used": bool,    # 是否启用 HyDE
                "backend": str,       # milvus / chroma
            }
        """
        # --- 1. query 改写 ---
        final_query = question
        hyde_doc = None
        multi_rewrites = None

        if self.use_hyde:
            from rag.B11_16.query_transform import hyde_transform
            hyde_doc = hyde_transform(question)
            # HyDE 生成假设文档 → 用假设文档做向量检索（Week02 核心策略）

        if self.use_multi:
            from rag.B11_16.query_transform import multi_query_transform
            multi_rewrites = multi_query_transform(question)

        # --- 2. 向量编码（HyDE 优先）---
        from rag.B11_16.milvus_demo import fast_hash_embed

        embed_text = hyde_doc if hyde_doc else question
        query_vec = fast_hash_embed(embed_text)

        # --- 3. 检索（混合或纯向量）---
        if self.use_hybrid:
            contexts = self._hybrid_search(question, query_vec, self.top_k)
        else:
            contexts = self._vector_search(question, query_vec, self.top_k)

        # --- 4. 判断 grounded ---
        context_texts = [c.get("content", "") for c in contexts if c.get("content")]
        query_tokens = set(question.lower().replace("?", " ").replace(".", " ").split())
        query_tokens = {t for t in query_tokens if len(t) > 2}
        any_match = any(
            bool(query_tokens & set(c.lower().replace("?", " ").replace(".", " ").split()))
            for c in context_texts
        )
        grounded = len(context_texts) > 0 and any_match

        # --- 5. 组装 context 文本（Fake 回答，Week02 暂不需要真实 LLM）---
        context_joined = "\n\n".join(context_texts[:3])

        if grounded and context_texts:
            answer = (
                f"根据检索到的文档内容，关于“{question}”的问题，"
                f"文档中有相关信息可以回答。"
            )
        else:
            answer = (
                f"根据我检索到的文档内容，我无法回答“{question}”这个问题。"
                f"文档中没有相关信息。"
            )

        return {
            "answer": answer,
            "grounded": grounded,
            "contexts": contexts,
            "query": question,
            "hyde_used": bool(hyde_doc),
            "backend": self._vec_backend,
        }


# ===========================================================================
# Step 3：便捷函数（直接调用）
# ===========================================================================
def ask(pdf_path: str, question: str, top_k: int = 5) -> Dict[str, Any]:
    """便捷函数：创建 API + 跑 ask（每次新实例，适合单次测试）。"""
    api = AdvancedRAGAPI(pdf_path, top_k=top_k)
    return api.ask(question)


# ===========================================================================
# Step 4：CLI 入口
# ===========================================================================
def run_demo(pdf_path: str, query: str, top_k: int = 3) -> None:
    """完整演示：初始化 → ask → 打印结果。"""
    print("=" * 60)
    print("  Task B16 Advanced RAG API Demo")
    print("=" * 60)

    rag = AdvancedRAGAPI(pdf_path, top_k=top_k)

    print(f"\n  🧑 Question: {query}")
    print(f"  🔧 Backend: {rag._vec_backend}")

    result = rag.ask(query)

    print(f"\n  📋 Result:")
    print(f"     grounded = {result['grounded']}")
    print(f"     answer   = {result['answer']}")
    print(f"     contexts = {len(result['contexts'])} chunks")
    print(f"     hyde_used = {result['hyde_used']}")

    for i, c in enumerate(result["contexts"]):
        text = c.get("content", "")[:80]
        src = c.get("source", "")
        dist = c.get("distance", c.get("rrf_score", c.get("rerank_score", "?")))
        print(f"     [{i}] ({src}) dist={dist} | {text}...")

    print("\n" + "=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Advanced RAG API Demo")
    parser.add_argument("--pdf", default=str(ROOT / "week01" / "demo.pdf"),
                        help="PDF 路径")
    parser.add_argument("--query", default="what is retrieval augmented generation",
                        help="用户 question")
    parser.add_argument("--top-k", type=int, default=3, help="返回条数")
    args = parser.parse_args()

    run_demo(args.pdf, args.query, args.top_k)
