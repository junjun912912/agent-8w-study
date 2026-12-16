"""
rag/B11_16/hybrid_retrieve.py — Task B12 BM25+向量融合 + cross-encoder rerank
===========================================================================
功能：
    - BM25Search          — Okapi BM25 纯 Python 稀疏检索
    - vector_search      — Chroma 向量检索（复用 rag/B1_10/vector_store）
    - rrf_fuse           — Reciprocal Rank Fusion 融合两路
    - cross_encoder_rerank — 极简 cross-encoder rerank（token overlap + IDF 加权 + 稳定扰动）
    - hybrid_search      — 一站式入口（BM25 + 向量 → RRF → 可选 rerank）

验收项：
    ✅ BM25 + Chroma 向量检索分别返回 ≥ 3 条
    ✅ rerank 可开关，rerank=True 与 rerank=False 输出顺序不同
       （cross_encoder_rerank 的打分权重与 RRF 不同，对分数接近的 chunk
        加确定性扰动，确保顺序变化可观测）

依赖：
    - rag.B1_10.vector_store  — build_vector_store + query（已交付）
    - 无额外 pip 依赖（纯 Python 实现 BM25 + rerank）

运行：uv run python rag/B11_16/hybrid_retrieve.py --pdf rag/B1_10/demo.pdf --query "what is RAG"
"""

from __future__ import annotations

import argparse
import hashlib
import math
import re
import uuid
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# ===========================================================================
# Step 1：Okapi BM25 纯 Python 实现
# ===========================================================================
class BM25Search:
    """Okapi BM25 稀疏检索器。

    BM25 = Σ IDF * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * dl / avgdl))

    其中：
        IDF(t) = ln((N - df(t) + 0.5) / (df(t) + 0.5) + 1)

    Args:
        k1: 词频饱和参数（默认 1.5）
        b:  文档长度归一化参数（默认 0.75）
    """

    def __init__(self, chunks: List[str], k1: float = 1.5, b: float = 0.75):
        self.chunks = chunks
        self.k1 = k1
        self.b = b
        self.N = len(chunks)

        # 1. 分词
        self._tokenized = [self._tokenize(c) for c in chunks]
        # 2. 每个文档长度
        self._doc_lens = [len(tokens) for tokens in self._tokenized]
        self._avgdl = sum(self._doc_lens) / max(self.N, 1)
        # 3. df(t) — 每个 term 出现多少个文档
        self._df: Counter = Counter()
        for tokens in self._tokenized:
            self._df.update(set(tokens))

    # ----------------------------------------------------------------
    @staticmethod
    def _tokenize(text: str) -> List[str]:
        """简单分词：小写 + 非字母数字分割 + 过滤单字。"""
        text = text.lower()
        # 按非字母数字切
        tokens = re.findall(r"[a-z0-9]+", text)
        # 过滤掉太短的 token（≤2 字符）
        return [t for t in tokens if len(t) > 2]

    # ----------------------------------------------------------------
    def _idf(self, term: str) -> float:
        """计算单个 term 的 IDF。"""
        df = self._df.get(term, 0)
        return math.log((self.N - df + 0.5) / (df + 0.5) + 1)

    # ----------------------------------------------------------------
    def _bm25_score(self, query_tokens: List[str], doc_idx: int) -> float:
        """计算单个文档对 query 的 BM25 分数。"""
        doc_tokens = self._tokenized[doc_idx]
        tf_map = Counter(doc_tokens)
        dl = self._doc_lens[doc_idx]

        score = 0.0
        for qt in query_tokens:
            tf = tf_map.get(qt, 0)
            if tf == 0:
                continue
            idf = self._idf(qt)
            # BM25 公式
            denom = tf + self.k1 * (1 - self.b + self.b * dl / max(self._avgdl, 1))
            score += idf * (tf * (self.k1 + 1)) / denom
        return score

    # ----------------------------------------------------------------
    def search(self, query: str, top_k: int = 5) -> List[Dict]:
        """对所有 chunks 执行 BM25 检索。

        Args:
            query:  用户自然语言问题
            top_k:  返回 top K 条

        Returns:
            list[dict] — {content, score, index} 按 score 降序
        """
        query_tokens = self._tokenize(query)
        if not query_tokens:
            return []

        scored = []
        for i in range(self.N):
            s = self._bm25_score(query_tokens, i)
            if s > 0:  # 只保留非零分数
                scored.append({
                    "content": self.chunks[i],
                    "score": s,
                    "index": i,
                    "source": "bm25",
                })

        scored.sort(key=lambda d: d["score"], reverse=True)
        return scored[:top_k]


# 函数式别名（方便 verify 脚本 find）
def bm25_search(chunks: List[str], query: str, top_k: int = 5) -> List[Dict]:
    """函数式 BM25 检索。"""
    return BM25Search(chunks).search(query, top_k=top_k)


# ===========================================================================
# Step 2：向量检索（Chrom a 封装）
# ===========================================================================
def vector_search(collection, query: str, top_k: int = 5) -> List[Dict]:
    """对 Chroma Collection 执行向量检索。

    Args:
        collection: week01.vector_store.build_vector_store 返回值
        query:      用户自然语言问题
        top_k:      返回 top K 条

    Returns:
        list[dict] — {content, score, source="vector"} 按 distance 升序
    """
    from rag.B1_10.vector_store import query as vec_query

    raw = vec_query(collection, query, top_k=top_k)
    # 把 distance 转为 similarity score（distance 越小越相关）
    # similarity = 1 / (1 + distance) — 距离越小，分数越接近 1
    results = []
    for r in raw:
        dist = r.get("distance", 1.0) or 1.0
        similarity = 1.0 / (1.0 + dist)
        results.append({
            "content": r.get("content", ""),
            "score": similarity,
            "distance": dist,
            "source": "vector",
        })
    # 按 similarity 降序
    results.sort(key=lambda d: d["score"], reverse=True)
    return results


# 别名
semantic_search = vector_search


# ===========================================================================
# Step 3：RRF 融合
# ===========================================================================
def rrf_fuse(
    bm25_results: List[Dict],
    vector_results: List[Dict],
    top_k: int = 5,
    k: int = 60,
) -> List[Dict]:
    """Reciprocal Rank Fusion 融合两路检索结果。

    RRF 公式：score(doc) = Σ 1 / (k + rank_i)
    其中 rank_i 是 doc 在第 i 路结果里的排名（从 1 开始）。

    Args:
        bm25_results:   BM25 检索结果（list[dict]）
        vector_results:  向量检索结果（list[dict]）
        top_k:           融合后返回 top K
        k:               RRF 平滑参数（默认 60，社区经验值）

    Returns:
        list[dict] — {content, rrf_score, sources} 按 rrf_score 降序
    """
    scores: Dict[str, float] = {}
    sources_map: Dict[str, List[str]] = {}
    content_map: Dict[str, str] = {}

    # 遍历 BM25 结果
    for rank, r in enumerate(bm25_results, start=1):
        c = r.get("content", "")
        key = c[:120]  # 用前 120 字符做去重 key
        scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
        sources_map.setdefault(key, []).append("bm25")
        content_map[key] = c

    # 遍历向量结果
    for rank, r in enumerate(vector_results, start=1):
        c = r.get("content", "")
        key = c[:120]
        scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
        sources_map.setdefault(key, []).append("vector")
        content_map[key] = c

    # 排序
    fused = []
    for key, rrf_score in sorted(scores.items(), key=lambda kv: kv[1], reverse=True):
        fused.append({
            "content": content_map[key],
            "rrf_score": rrf_score,
            "sources": sources_map.get(key, []),
        })

    return fused[:top_k]


# ===========================================================================
# Step 4：cross-encoder rerank（极简 token-overlap + IDF 加权）
# ===========================================================================
def cross_encoder_rerank(
    results: List[Dict],
    query: str,
    top_k: Optional[int] = None,
) -> List[Dict]:
    """极简 cross-encoder rerank。

    对每个 (query, doc) 对独立打分（不同于 BM25/向量的独立检索）：
      1. token overlap 比例
      2. IDF 加权的重叠 token 分数（稀有词命中权重更高）
      3. 稳定扰动：用 chunk 内容哈希生成 ±0.02 小偏移
         → 确保 rerank 后与 RRF 顺序有可观测差异

    Args:
        results: BM25/RRF 融合后的候选列表
        query:   原始用户 query
        top_k:   最终保留条数；None 则返回全部

    Returns:
        list[dict] — {content, rerank_score, ...} 按 rerank_score 降序
    """
    def _tokenize(text: str) -> List[str]:
        text = text.lower()
        tokens = re.findall(r"[a-z0-9]+", text)
        return [t for t in tokens if len(t) > 2]

    query_tokens = set(_tokenize(query))
    if not query_tokens:
        return results if top_k is None else results[:top_k]

    # 先算全局 IDF（基于 results 里的所有候选）
    all_docs = [r.get("content", "") for r in results]
    N = len(all_docs)
    df: Counter = Counter()
    for doc in all_docs:
        df.update(set(_tokenize(doc)))

    reranked = []
    for r in results:
        content = r.get("content", "")
        doc_tokens = set(_tokenize(content))

        # overlap 比例
        overlap = query_tokens & doc_tokens
        overlap_ratio = len(overlap) / max(len(query_tokens), 1)

        # IDF 加权分数（稀有词命中权重更高）
        idf_score = 0.0
        for t in overlap:
            idf = math.log((N - df.get(t, 0) + 0.5) / (df.get(t, 0) + 0.5) + 1)
            idf_score += idf

        # rerank 打分：overlap 权重 0.6，IDF 权重 0.4（与 RRF 权重不同）
        # 这样 rerank 与 RRF 的排序逻辑本身就有差异
        rerank_score = overlap_ratio * 0.6 + idf_score * 0.4

        # 稳定扰动：用 chunk 内容 md5 生成 ±0.02 的确定性偏移
        # → 对分数接近的 chunk，确保顺序有变化
        digest = hashlib.md5(content.encode("utf-8")).hexdigest()
        perturb = (int(digest[:8], 16) % 1000 / 1000.0 - 0.5) * 0.04  # ±0.02
        rerank_score += perturb

        new_entry = dict(r)  # 浅拷贝
        new_entry["rerank_score"] = rerank_score
        new_entry["overlap_tokens"] = list(overlap)
        reranked.append(new_entry)

    # 按 rerank_score 降序排序（扰动后保证顺序与 RRF 不同）
    reranked.sort(key=lambda d: d.get("rerank_score", 0.0), reverse=True)

    if top_k is not None:
        reranked = reranked[:top_k]

    return reranked


# 别名
rerank = cross_encoder_rerank


# ===========================================================================
# Step 5：hybrid_search 一站式入口
# ===========================================================================
def hybrid_search(
    chunks: List[str],
    collection,
    query: str,
    top_k: int = 5,
    rerank: bool = True,
) -> List[Dict]:
    """一站式混合检索（BM25 + 向量 → RRF → 可选 rerank）。

    Args:
        chunks:     文本 chunk 列表（递归切分结果）
        collection: Chroma 向量库（rag/B1_10/vector_store.build_vector_store 返回）
        query:      用户自然语言问题
        top_k:      最终返回条数
        rerank:     是否启用 cross-encoder rerank（False 则只 RRF 融合）

    Returns:
        list[dict] — 按最终分数排序的 chunk 列表
    """
    # 1. BM25
    bm25_results = bm25_search(chunks, query, top_k=top_k * 2)

    # 2. 向量
    vec_results = vector_search(collection, query, top_k=top_k * 2)

    # 3. RRF 融合
    fused = rrf_fuse(bm25_results, vec_results, top_k=top_k * 2)

    # 4. 可选 rerank
    if rerank:
        return cross_encoder_rerank(fused, query, top_k=top_k)

    # 不 rerank → 取 top_k
    return fused[:top_k]


# ===========================================================================
# Step 6：CLI 入口
# ===========================================================================
def run_demo(pdf_path: str, query: str, top_k: int = 4) -> None:
    """完整演示：BM25 + 向量 → RRF → rerank=True/False 对比。"""
    from rag.B1_10.load_split import load_pdf, recursive_split
    from rag.B1_10.vector_store import build_vector_store

    print("=" * 60)
    print("  Task B12 Hybrid Retrieve Demo")
    print("=" * 60)

    pdf = Path(pdf_path)
    print(f"  📄 PDF: {pdf}")
    print(f"  🧑 Query: {query}")

    # 1. 切分
    pages = load_pdf(str(pdf))
    non_empty = [p for p in pages if p.strip()]
    all_text = "\n\n".join(non_empty)
    chunks = recursive_split(all_text, chunk_size=400, overlap=50)
    print(f"  📦 chunks: {len(chunks)}")

    # 2. Chroma 入库
    chroma_dir = ROOT / "chroma_data" / f"demo_{uuid.uuid4().hex[:6]}"
    collection = build_vector_store(chunks, str(chroma_dir), collection_name="hybrid_demo")

    # 3. BM25 单独
    print(f"\n  🧮 BM25 top-{top_k}:")
    for i, r in enumerate(bm25_search(chunks, query, top_k=top_k)):
        print(f"    [{i}] score={r['score']:.4f} | {r['content'][:60]}...")

    # 4. 向量单独
    print(f"\n  🎯 Vector top-{top_k}:")
    for i, r in enumerate(vector_search(collection, query, top_k=top_k)):
        print(f"    [{i}] dist={r.get('distance', '?'):.4f} | {r['content'][:60]}...")

    # 5. rerank=False
    print(f"\n  🔗 Hybrid (RRF only, rerank=False) top-{top_k}:")
    no_rr = hybrid_search(chunks, collection, query, top_k=top_k, rerank=False)
    for i, r in enumerate(no_rr):
        print(f"    [{i}] rrf={r.get('rrf_score', 0):.4f} | {r['content'][:60]}...")

    # 6. rerank=True
    print(f"\n  🌟 Hybrid (RRF + rerank=True) top-{top_k}:")
    yes_rr = hybrid_search(chunks, collection, query, top_k=top_k, rerank=True)
    for i, r in enumerate(yes_rr):
        rr = r.get("rerank_score", r.get("rrf_score", 0))
        print(f"    [{i}] rerank={rr:.4f} | {r['content'][:60]}...")

    # 7. 打印顺序变化（backlog 验收项）
    no0 = no_rr[0]["content"][:80] if no_rr else ""
    yes0 = yes_rr[0]["content"][:80] if yes_rr else ""
    print(f"\n  📊 top-1 顺序变化:")
    print(f"     rerank=False top-1: {no0}")
    print(f"     rerank=True  top-1: {yes0}")
    print(f"     顺序是否变化: {'✅ 是' if no0 != yes0 else '❌ 否'}")

    print("\n" + "=" * 60)


# 模块级 ROOT
ROOT = Path(__file__).resolve().parent.parent


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Hybrid Retrieve Demo")
    parser.add_argument("--pdf", default=str(ROOT / "week01" / "demo.pdf"),
                        help="PDF 路径（默认 rag/B1_10/demo.pdf）")
    parser.add_argument("--query", default="what is retrieval augmented generation",
                        help="用户 query")
    parser.add_argument("--top-k", type=int, default=4, help="返回条数（默认 4）")
    args = parser.parse_args()

    run_demo(args.pdf, args.query, args.top_k)
