"""
rag/B1_10/vector_store.py — Task B7 Chroma + Embedding 入库 & 检索
==============================================================
功能：
    - build_vector_store(chunks, chroma_path) → Chroma Collection
    - query(collection, query_text, top_k)    → list[dict]（含 content / distance）
    - CLI 入口：自动从 demo.pdf 加载 + 切分 → 入库 → 检索演示

设计原则：
    - Chroma 持久化用 PersistentClient（本地目录，关闭后保留数据）
    - 默认嵌入用本地 FastHashEmbeddingFunction（char n-gram + 归一化），
      完全本地计算、无外部模型下载依赖，适合验证 Chroma 链路闭环；
      后续 rag/B1_10/rag_core.py 会切到真实 LLM embedding（走 .env.local）
    - 所有 chroma_data / .sqlite 持久目录均在 .gitignore 中（不提交）

运行：uv run python rag/B1_10/vector_store.py rag/B1_10/demo.pdf --top-k 3
"""

from __future__ import annotations

import argparse
import hashlib
import math
import sys
import uuid
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional


# ===========================================================================
# 本地 FastHashEmbeddingFunction（零外部依赖）
# ===========================================================================
class FastHashEmbeddingFunction:
    """基于 char n-gram + 哈希 + 归一化的极简 EmbeddingFunction。

    设计用途：B7 验证 Chroma 入库 & 检索链路闭环。
        - 不下载任何模型，纯本地 CPU 计算，毫秒级
        - 300 维固定长度向量，足够 Chroma 做 distance 排序
        - 语义上相似的文本（相同子串多）会得到相近 embedding

    注意：这是最小实现，不是生产级 embedding；week02+ 会接入真实模型。
    """

    EMBEDDING_DIM = 300
    NGRAM_SIZE = 3  # 字符 n-gram 大小

    def __call__(self, input: List[str]) -> List[List[float]]:
        """Chroma EmbeddingFunction 协议：输入 list[str]，输出 list[list[float]]。"""
        return [self._embed(text) for text in input]

    # Chroma 内部也会调用 embed_query，这里与 __call__ 等价
    def embed_query(self, input) -> List[List[float]]:
        """query 专用 embedding（Chroma 期望二维 List[List[float]]）。"""
        if isinstance(input, str):
            return [self._embed(input)]
        if isinstance(input, list) and input and isinstance(input[0], str):
            return [self._embed(input[0])]
        return [self._embed(str(input))]

    def _embed(self, text: str) -> List[float]:
        """核心嵌入逻辑。"""
        text = (text or "").lower().strip()
        vec = [0.0] * self.EMBEDDING_DIM

        if not text:
            return vec

        # 1. 生成 char n-gram
        ngrams = [text[i:i + self.NGRAM_SIZE]
                  for i in range(len(text) - self.NGRAM_SIZE + 1)]
        counts = Counter(ngrams)

        # 2. 每个 n-gram 通过哈希映射到向量的一个 bucket，累加之权重
        for gram, count in counts.items():
            h = hashlib.md5(gram.encode("utf-8")).hexdigest()
            bucket = int(h[:8], 16) % self.EMBEDDING_DIM
            # 用哈希的后半部分做符号（正负）
            sign = 1.0 if int(h[8:16], 16) % 2 == 0 else -1.0
            vec[bucket] += sign * count

        # 3. L2 归一化
        norm = math.sqrt(sum(x * x for x in vec))
        if norm > 1e-12:
            vec = [x / norm for x in vec]

        return vec


# ===========================================================================
# embedding 构造（懒加载，支持三种模式）
# ===========================================================================
def _build_embedding_function(kind: str = "default"):
    """构造 Chroma 用的 EmbeddingFunction。

    Args:
        kind: "default" → FastHashEmbeddingFunction（本地计算，零下载）
                          "chroma-ef" → Chroma 官方 DefaultEmbeddingFunction（会下 ONNX，~79MB）
                          "st"        → SentenceTransformer（首次下 ~23MB）

    Returns:
        Chroma EmbeddingFunction 实例
    """
    if kind in ("default", "fast", "hash"):
        return FastHashEmbeddingFunction()

    from chromadb.utils import embedding_functions as ef

    if kind == "st":
        try:
            return ef.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
        except Exception as e:
            print(f"⚠️  sentence-transformers 初始化失败，回退 FastHash: {e}")
            return FastHashEmbeddingFunction()

    if kind == "chroma-ef":
        try:
            return ef.DefaultEmbeddingFunction()
        except Exception as e:
            print(f"⚠️  Chroma DefaultEmbeddingFunction 初始化失败，回退 FastHash: {e}")
            return FastHashEmbeddingFunction()

    return FastHashEmbeddingFunction()


# ===========================================================================
# Step 1：构建向量库（入库）
# ===========================================================================
def build_vector_store(
    chunks: List[str],
    chroma_path: str | Path,
    collection_name: str = "rag_chunks",
    embedding: str = "default",
    ids: Optional[List[str]] = None,
    metadatas: Optional[List[Dict]] = None,
):
    """把 chunks 写入 Chroma 持久化向量库。

    Args:
        chunks:          文本 chunk 列表（load_split.recursive_split 的输出）
        chroma_path:     Chroma 持久化目录
        collection_name: collection 名称（重复调用会覆盖同名 collection）
        embedding:       "default" / "fast"（FastHash，零下载）
                        "st"（sentence-transformers，需下载）
        ids:             每条 chunk 的 id；None 则自动生成 chunk_0, chunk_1, ...
        metadatas:       每条 chunk 的 metadata dict；None 则不写

    Returns:
        Chroma Collection 对象（可直接用于 .query()）
    """
    import chromadb

    chroma_path = Path(chroma_path)
    chroma_path.parent.mkdir(parents=True, exist_ok=True)

    client = chromadb.PersistentClient(path=str(chroma_path))

    # 已有同名 collection 先删（每次 build 都是新鲜数据）
    try:
        client.delete_collection(name=collection_name)
    except Exception:
        pass

    ef = _build_embedding_function(embedding)

    collection = client.create_collection(
        name=collection_name,
        embedding_function=ef,
        get_or_create=False,
    )

    # 准备 ids
    if ids is None:
        ids = [f"chunk_{i}" for i in range(len(chunks))]

    # 分批 add（Chroma 单次 add 上限 41666 条）
    batch_size = 500
    for start in range(0, len(chunks), batch_size):
        end = start + batch_size
        batch_ids = ids[start:end]
        batch_docs = chunks[start:end]
        batch_meta = metadatas[start:end] if metadatas else None

        kwargs = {"ids": batch_ids, "documents": batch_docs}
        if batch_meta:
            kwargs["metadatas"] = batch_meta
        collection.add(**kwargs)

    return collection


# 别名：与 verify 脚本中可能用到的名称对齐
add_documents = build_vector_store
build_index = build_vector_store


# ===========================================================================
# Step 2：相似检索
# ===========================================================================
def query(
    collection,
    query_text: str,
    top_k: int = 3,
    include: Optional[List[str]] = None,
) -> List[Dict]:
    """对 Chroma Collection 做相似检索。

    Args:
        collection: build_vector_store 返回的 Collection 对象
        query_text: 查询文本（用 collection 的 embedding_function 编码）
        top_k:     返回 top K 条
        include:    Chroma .query() 要 include 的字段，默认 documents + distances

    Returns:
        list[dict]，每个 dict 含 content / distance / id（以及可能的 metadata）
    """
    if include is None:
        include = ["documents", "distances"]

    result = collection.query(
        query_texts=[query_text],
        n_results=top_k,
        include=include,
    )

    # 把 Chroma 嵌套结构打平成 list[dict]
    results: List[Dict] = []
    ids_list = result.get("ids", [[]])[0]
    docs_list = result.get("documents", [[]])[0]
    dists_list = result.get("distances", [[]])[0]
    metas_list = (result.get("metadatas") or [[None] * len(docs_list)])[0]

    for i in range(len(docs_list)):
        entry: Dict = {
            "content": docs_list[i],
            "distance": dists_list[i] if i < len(dists_list) else None,
            "id": ids_list[i] if i < len(ids_list) else None,
        }
        if metas_list and metas_list[i]:
            entry["metadata"] = metas_list[i]
        results.append(entry)

    return results


# 别名：与 verify 脚本中可能用到的名称对齐
retrieve = query
search = query


# ===========================================================================
# Step 3：CLI 入口
# ===========================================================================
def run_demo(pdf_path: str, top_k: int = 3, embedding: str = "default") -> None:
    """完整 demo：读 PDF → 切分 → Chroma 入库 → 检索打印。"""
    from rag.B1_10.load_split import load_pdf, recursive_split

    print("=" * 60)
    print("  Task B7 Chroma + Embedding Vector Store Demo")
    print("=" * 60)

    pdf = Path(pdf_path)
    chroma_path = ROOT / "chroma_data" / f"demo_{uuid.uuid4().hex[:8]}"

    print(f"  📄 PDF: {pdf}")
    print(f"  💾 Chroma 持久目录: {chroma_path}")

    # 1. 加载 + 切分
    pages = load_pdf(str(pdf))
    non_empty = [p for p in pages if p.strip()]
    all_text = "\n\n".join(non_empty)
    chunks = recursive_split(all_text, chunk_size=400, overlap=50)
    print(f"  📦 chunk 数量: {len(chunks)}")

    # 2. 入库
    print(f"  🔧 构建 Chroma 向量库（embedding={embedding}，FastHash 本地计算）...")
    collection = build_vector_store(chunks, str(chroma_path), embedding=embedding)
    count = collection.count()
    print(f"  ✅ 入库完成，collection 有 {count} 条")

    # 3. 检索
    query_text = "what is RAG retrieval augmented generation"
    print(f"\n  🔍 query='{query_text}'  top-{top_k}")
    results = query(collection, query_text, top_k=top_k)

    for i, r in enumerate(results):
        preview = r["content"][:90].replace("\n", " ")
        print(f"  [{i}] distance={r['distance']:.4f} | {preview}...")

    print("\n" + "=" * 60)


# 模块级 ROOT（方便 CLI 定位 chroma_data 目录）
ROOT = Path(__file__).resolve().parent.parent


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Chroma Vector Store Demo")
    parser.add_argument("pdf_path", nargs="?", default=str(ROOT / "week01" / "demo.pdf"),
                        help="PDF 文件路径（默认 rag/B1_10/demo.pdf）")
    parser.add_argument("--top-k", type=int, default=3, help="检索返回条数（默认 3）")
    parser.add_argument("--embedding", choices=["default", "st", "chroma-ef"], default="default",
                        help="embedding 类型：default（FastHash 本地）/ st / chroma-ef")
    args = parser.parse_args()

    run_demo(args.pdf_path, top_k=args.top_k, embedding=args.embedding)
