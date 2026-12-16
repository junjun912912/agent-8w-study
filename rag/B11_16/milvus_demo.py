"""
rag/B11_16/milvus_demo.py — Task B14 Milvus SDK CRUD 演示
======================================================
功能：
    - FastHash 300 维 embedding（与 B7 Chroma 一致，零外部依赖）
    - create_collection / insert_rows / search / delete_rows / drop_collection
    - Milvus 连接失败自动降级 Chroma fallback

设计说明：
    - 向量维度 300（与 rag/B1_10/vector_store.py 的 FastHashEmbedding 对齐）
    - 优先用 Milvus Python SDK（pymilvus），连接失败 → 自动降级
    - 降级 fallback 用 rag/B1_10/vector_store Chroma 做验证
    - 不需要真实 embedding 模型（零 ONNX / sentence-transformers 依赖）

运行：uv run python rag/B11_16/milvus_demo.py --pdf rag/B1_10/demo.pdf --query "what is RAG"
"""

from __future__ import annotations

import argparse
import hashlib
import uuid
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# ===========================================================================
# Step 1：FastHash 300 维 Embedding（与 week01/vector_store 一致）
# ===========================================================================
DIM = 300


def fast_hash_embed(text: str, dim: int = DIM) -> List[float]:
    """把文本编码为 300 维向量（FastHash + L2 归一化）。

    Args:
        text: 输入文本
        dim:  输出向量维度（默认 300）

    Returns:
        list[float] — L2 归一化后的向量
    """
    if not text:
        return [0.0] * dim

    # char n-gram (n=3)
    ngrams = []
    text_lower = text.lower()
    for i in range(len(text_lower) - 2):
        ngrams.append(text_lower[i:i + 3])

    if not ngrams:
        return [0.0] * dim

    vec = [0.0] * dim
    for gram in ngrams:
        h = hashlib.md5(gram.encode("utf-8")).hexdigest()
        bucket = int(h[:8], 16) % dim
        vec[bucket] += 1.0

    # L2 归一化
    import math
    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        vec = [x / norm for x in vec]
    return vec


# ===========================================================================
# Step 2：Milvus 连接探测 + 降级
# ===========================================================================
_milvus_available: Optional[bool] = None
_milvus_error: Optional[str] = None


def _check_milvus_available() -> bool:
    """探测 Milvus 是否可连接（一次探测，后续复用）。"""
    global _milvus_available, _milvus_error
    if _milvus_available is not None:
        return _milvus_available

    try:
        from pymilvus import connections  # type: ignore
        try:
            connections.connect(
                alias="default",
                host="127.0.0.1",
                port=19530,
                timeout=3,
            )
            # 真测一下 server 响应
            from pymilvus import utility  # type: ignore
            utility.get_server_version()
            _milvus_available = True
        except Exception as e:
            _milvus_error = str(e)
            _milvus_available = False
    except ImportError as e:
        _milvus_error = f"pymilvus not installed: {e}"
        _milvus_available = False

    return _milvus_available


def milvus_available() -> bool:
    """公开接口：返回 Milvus 是否可用。"""
    return _check_milvus_available()


# ===========================================================================
# Step 3：Milvus CRUD 主实现
# ===========================================================================
def create_collection(
    collection_name: str,
    dim: int = DIM,
    description: str = "Milvus demo collection",
) -> Optional["Collection"]:  # type: ignore
    """创建 Milvus 集合。

    Schema:
        id:        INT64   (primary key, AUTOID=True)
        text:      VARCHAR (max_length=4096)
        embedding: FLOAT_VECTOR (dim=300)

    Args:
        collection_name: 集合名
        dim:             向量维度

    Returns:
        pymilvus.Collection 对象；Milvus 不可用返回 None
    """
    if not milvus_available():
        return None

    from pymilvus import Collection, FieldSchema, CollectionSchema, DataType  # type: ignore

    # 如果已存在 → drop 重建（保持幂等）
    try:
        from pymilvus import utility  # type: ignore
        if utility.has_collection(collection_name):
            utility.drop_collection(collection_name)
    except Exception:
        pass

    fields = [
        FieldSchema(name="id", dtype=DataType.INT64, is_primary=True, auto_id=False),
        FieldSchema(name="text", dtype=DataType.VARCHAR, max_length=4096),
        FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=dim),
    ]
    schema = CollectionSchema(fields, description)
    collection = Collection(collection_name, schema)

    # 创建索引（COSINE metric type）
    index_params = {
        "metric_type": "COSINE",
        "index_type": "IVF_FLAT",
        "params": {"nlist": 64},
    }
    collection.create_index(field_name="embedding", index_params=index_params)
    collection.load()

    return collection


def insert_rows(collection, rows: List[Dict]) -> int:
    """向 Milvus 集合插入数据。

    Args:
        collection: create_collection 返回的 Collection 对象
        rows:       list[dict] — 每个 dict 必须包含 id / text / embedding

    Returns:
        实际插入的条数
    """
    if collection is None:
        return 0

    # 按字段拆成 list
    ids = [r["id"] for r in rows]
    texts = [r["text"] for r in rows]
    embeddings = [r["embedding"] for r in rows]

    collection.insert([ids, texts, embeddings])
    collection.flush()
    return len(rows)


def search(
    collection,
    query_vector: List[float],
    top_k: int = 5,
    output_fields: Optional[List[str]] = None,
) -> List[Dict]:
    """在 Milvus 集合中检索。

    Args:
        collection:   Collection 对象
        query_vector: 查询向量
        top_k:        返回条数

    Returns:
        list[dict] — [{id, text, distance, score}]
    """
    if collection is None:
        return []

    collection.load()

    search_params = {"metric_type": "COSINE", "params": {"nprobe": 10}}
    output_fields = output_fields or ["text"]

    results = collection.search(
        data=[query_vector],
        anns_field="embedding",
        param=search_params,
        limit=top_k,
        output_fields=output_fields,
    )

    out = []
    for hits in results:
        for hit in hits:
            entity = hit.entity
            out.append({
                "id": hit.id,
                "text": entity.get("text", ""),
                "distance": hit.distance,
                "score": hit.score if hasattr(hit, "score") else hit.distance,
            })

    return out


def delete_rows(collection, ids: List[int]) -> int:
    """按 id 删除 Milvus 行。

    Args:
        collection: Collection 对象
        ids:        要删除的 id 列表

    Returns:
        删除条数
    """
    if collection is None or not ids:
        return 0

    expr = f"id in {ids}"
    collection.delete(expr)
    collection.flush()
    return len(ids)


def drop_collection(collection_name: str) -> bool:
    """删除整个 Milvus 集合。

    Args:
        collection_name: 集合名

    Returns:
        是否成功
    """
    if not milvus_available():
        return False

    try:
        from pymilvus import utility  # type: ignore
        if utility.has_collection(collection_name):
            utility.drop_collection(collection_name)
        return True
    except Exception:
        return False


# ===========================================================================
# Step 4：降级 Chroma Fallback（Milvus 不可用时自动调用）
# ===========================================================================
def _fallback_search(query_vector: List[float], query_text: str, top_k: int = 5,
                     pdf_path: Optional[Path] = None) -> List[Dict]:
    """Milvus 不可用时，降级 Chroma 做搜索。

    Args:
        query_vector:  查询向量（FastHash）
        query_text:    原始 query 文本
        top_k:         返回条数
        pdf_path:      用于 fallback 的 PDF 文件路径（默认 rag/B1_10/demo.pdf）

    Returns:
        list[dict] — [{text, distance, source="chroma_fallback"}]
    """
    from rag.B1_10.load_split import load_pdf, recursive_split
    from rag.B1_10.vector_store import build_vector_store, query as vec_query

    demo_pdf = pdf_path or (ROOT / "week01" / "demo.pdf")
    if not demo_pdf.exists():
        return []

    pages = load_pdf(str(demo_pdf))
    non_empty = [p for p in pages if p.strip()]
    all_text = "\n\n".join(non_empty)
    chunks = recursive_split(all_text, chunk_size=400, overlap=50)

    chroma_dir = ROOT / "chroma_data" / f"milvus_fallback_{uuid.uuid4().hex[:6]}"
    col = build_vector_store(chunks, str(chroma_dir), collection_name="milvus_fallback")

    results = vec_query(col, query_text, top_k=top_k)
    # 加上 source 标记方便区分
    for r in results:
        r["source"] = "chroma_fallback"
    return results


# ===========================================================================
# Step 5：一站式入口（自动降级）
# ===========================================================================
class MilvusDemo:
    """Milvus CRUD demo 类，内置自动降级。"""

    def __init__(self, collection_name: str = None, dim: int = DIM,
                 pdf_path: Optional[Path] = None):
        self.collection_name = collection_name or f"demo_{uuid.uuid4().hex[:8]}"
        self.dim = dim
        self.pdf_path = pdf_path
        self._collection = None
        self._is_milvus = milvus_available()

        if self._is_milvus:
            self._collection = create_collection(self.collection_name, dim)
            print(f"  🟢 Milvus 模式: collection={self.collection_name}")
        else:
            print(f"  🟡 Chroma Fallback 模式（Milvus 未运行）")

    def insert(self, rows: List[Dict]) -> int:
        """插入数据。"""
        if self._is_milvus:
            return insert_rows(self._collection, rows)
        # fallback：chroma 不支持在线 insert，这里返回 0 表示跳过
        return 0

    def search(self, query_vector: List[float], query_text: str, top_k: int = 5) -> List[Dict]:
        """检索。"""
        if self._is_milvus:
            return search(self._collection, query_vector, top_k=top_k)
        return _fallback_search(query_vector, query_text, top_k=top_k,
                                pdf_path=self.pdf_path)

    def drop(self) -> None:
        """删除集合（仅 Milvus 模式生效）。"""
        if self._is_milvus:
            drop_collection(self.collection_name)


# ===========================================================================
# Step 6：CLI 入口
# ===========================================================================
def run_demo(query: str, top_k: int = 4, pdf_path: Optional[Path] = None) -> None:
    """完整演示：检测 Milvus → CRUD → 打印结果。"""
    print("=" * 60)
    print("  Task B14 Milvus CRUD Demo")
    print("=" * 60)

    # 准备 PDF chunks
    from rag.B1_10.load_split import load_pdf, recursive_split

    demo_pdf = pdf_path or (ROOT / "week01" / "demo.pdf")
    print(f"\n  📄 PDF: {demo_pdf}")
    print(f"  🧑 Query: {query}")

    if not demo_pdf.exists():
        print(f"  ❌ PDF 文件不存在: {demo_pdf}")
        return

    pages = load_pdf(str(demo_pdf))
    non_empty = [p for p in pages if p.strip()]
    all_text = "\n\n".join(non_empty)
    chunks = recursive_split(all_text, chunk_size=400, overlap=50)
    print(f"  📦 chunks: {len(chunks)}")

    # Milvus Demo 类（自动降级）
    demo = MilvusDemo(pdf_path=pdf_path)

    # INSERT
    print(f"\n  ➕  INSERT {len(chunks)} rows...")
    rows = [{"id": i, "text": c, "embedding": fast_hash_embed(c)} for i, c in enumerate(chunks)]
    n = demo.insert(rows)
    print(f"       inserted={n}")

    # SEARCH
    print(f"\n  🔍  SEARCH top-{top_k}:")
    q_vec = fast_hash_embed(query)
    results = demo.search(q_vec, query, top_k=top_k)
    for i, r in enumerate(results):
        dist = r.get("distance", "?")
        text = r.get("text", "")[:70]
        src = r.get("source", "milvus")
        print(f"    [{i}] dist={dist} ({src}) | {text}...")

    # DROP
    print(f"\n  🗑️   DROP collection {demo.collection_name}...")
    demo.drop()
    print("       done.")

    print("\n" + "=" * 60)


# 模块级 ROOT
ROOT = Path(__file__).resolve().parent.parent


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Milvus CRUD Demo")
    parser.add_argument("--pdf", default=None,
                        help="PDF 文件路径（默认 rag/B1_10/demo.pdf）")
    parser.add_argument("--query", default="what is retrieval augmented generation",
                        help="查询文本")
    parser.add_argument("--top-k", type=int, default=4, help="返回条数")
    args = parser.parse_args()

    pdf_path = Path(args.pdf).resolve() if args.pdf else None
    run_demo(args.query, args.top_k, pdf_path)
