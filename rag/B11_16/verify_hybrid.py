"""
rag/B11_16/verify_hybrid.py — Task B12 BM25+向量融合 + rerank 验收
==============================================================
验收项（来自 03_task_backlog.md B12）：
  1. hybrid_retrieve.py 存在且能 import
  2. BM25 + Chroma 向量检索分别返回 ≥ 3 条
  3. RRF 融合返回 ≥ 3 条
  4. rerank 可开关（rerank=True 与 rerank=False 输出顺序不同）
  5. 无硬编码密钥；函数有 docstring
运行：uv run python rag/B11_16/verify_hybrid.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WEEK01 = ROOT / "rag/B1_10"
WEEK02 = ROOT / "rag/B11_16"
PASS_COUNT = 0
FAIL_COUNT = 0
FAIL_REASONS: list[str] = []


def check(description: str, condition: bool, detail: str = "") -> None:
    global PASS_COUNT, FAIL_COUNT
    if condition:
        PASS_COUNT += 1
        print(f"  ✅ PASS  {description}")
    else:
        FAIL_COUNT += 1
        FAIL_REASONS.append(f"{description} — {detail}")
        print(f"  ❌ FAIL  {description}   ({detail})")


def _summary_exit() -> None:
    print("\n" + "=" * 60)
    total = PASS_COUNT + FAIL_COUNT
    print(f"  验收通过: {PASS_COUNT}/{total}")
    print(f"  验收失败: {FAIL_COUNT}/{total}")
    if FAIL_REASONS:
        print("\n  失败详情:")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print("=" * 60)
    sys.exit(0 if FAIL_COUNT == 0 else 1)


# ---------------------------------------------------------------------------
# 0. 前置：确保 demo.pdf 存在
# ---------------------------------------------------------------------------
print("\n📂 [0] 前置条件检查")

demo_pdf = WEEK01 / "demo.pdf"
if not demo_pdf.exists():
    from rag.B1_10.verify_load import _make_demo_pdf  # noqa
    _make_demo_pdf(demo_pdf)
check("demo.pdf 存在", demo_pdf.exists())


# ---------------------------------------------------------------------------
# 1. 文件 & 结构
# ---------------------------------------------------------------------------
print("\n📄 [1] hybrid_retrieve.py 文件与结构")

hr_py = WEEK02 / "hybrid_retrieve.py"
check("rag/B11_16/hybrid_retrieve.py 存在", hr_py.is_file(), "文件缺失")

if not hr_py.exists():
    _summary_exit()

txt = hr_py.read_text()

check("hybrid_retrieve.py 有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")
check("hybrid_retrieve.py 有 BM25 实现",
      any(kw in txt for kw in ["BM25", "bm25", "Okapi", "inverted", "idf"]),
      "未发现 BM25 / Okapi / idf 相关代码")
check("hybrid_retrieve.py 有向量检索融合",
      any(kw in txt for kw in ["vector_store", "chroma", "vec_query", "semantic"]),
      "未发现 vector_store/chroma 引用")
check("hybrid_retrieve.py 有 RRF 融合",
      any(kw in txt for kw in ["RRF", "rrf", "reciprocal_rank_fusion", "融合"]),
      "未发现 RRF / reciprocal_rank_fusion")
check("hybrid_retrieve.py 有 rerank（可开关）",
      any(kw in txt for kw in ["rerank", "cross_encoder", "cross-encoder"]),
      "未发现 rerank / cross-encoder")
check("hybrid_retrieve.py 有 rerank 开关参数",
      "rerank" in txt and ("bool" in txt or "True" in txt or "False" in txt),
      "未发现 rerank 开关（bool 参数）")
check("hybrid_retrieve.py 无硬编码密钥",
      not any(kw in txt.lower() for kw in ["api_key=", "sk-xxxxxxxx", "password="]),
      "疑似硬编码密钥")


# ---------------------------------------------------------------------------
# 2. import 链
# ---------------------------------------------------------------------------
print("\n🔗 [2] import + 暴露符号")

sys.path.insert(0, str(ROOT))
try:
    import rag.B11_16.hybrid_retrieve as hr  # noqa: F401
    check("import rag.B11_16.hybrid_retrieve 成功", True)
except Exception as e:
    check("import rag.B11_16.hybrid_retrieve 成功", False, str(e))
    _summary_exit()

# 暴露关键函数
has_bm25 = hasattr(hr, "bm25_search") or hasattr(hr, "BM25Search")
has_vec = hasattr(hr, "vector_search") or hasattr(hr, "semantic_search")
has_fuse = hasattr(hr, "rrf_fuse") or hasattr(hr, "hybrid_search") or hasattr(hr, "fuse")
has_rerank = hasattr(hr, "rerank") or hasattr(hr, "cross_encoder_rerank")
check("暴露 BM25 检索函数 / 类", has_bm25, "未发现 bm25_search / BM25Search")
check("暴露向量检索函数", has_vec, "未发现 vector_search / semantic_search")
check("暴露融合函数 (RRF/hybrid)", has_fuse, "未发现 rrf_fuse / hybrid_search")
check("暴露 rerank 函数", has_rerank, "未发现 rerank / cross_encoder_rerank")

if not (has_bm25 and has_vec and has_fuse):
    _summary_exit()


# ---------------------------------------------------------------------------
# 3. 功能性：BM25 + 向量 + RRF + rerank
# ---------------------------------------------------------------------------
print("\n🧪 [3] 功能性测试（加载 demo.pdf → chunks → 检索）")

try:
    # 准备 chunks
    from rag.B1_10.load_split import load_pdf, recursive_split
    from rag.B1_10.vector_store import build_vector_store

    pages = load_pdf(str(demo_pdf))
    non_empty = [p for p in pages if p.strip()]
    all_text = "\n\n".join(non_empty)
    chunks = recursive_split(all_text, chunk_size=400, overlap=50)
    check(f"拿到 {len(chunks)} 个 chunk", len(chunks) >= 2, f"仅 {len(chunks)}")

    # Chroma 入库（每次临时目录）
    import uuid as _uuid
    chroma_dir = ROOT / "chroma_data" / f"verify_hr_{_uuid.uuid4().hex[:6]}"
    collection = build_vector_store(chunks, str(chroma_dir), collection_name="hybrid_verify")

    query = "what is retrieval augmented generation"

    # --- BM25 ---
    bm25_func = getattr(hr, "bm25_search", None)
    if bm25_func is None:
        BM25Class = getattr(hr, "BM25Search", None)
        if BM25Class:
            bm25 = BM25Class(chunks)
            bm25_results = bm25.search(query, top_k=5)
        else:
            bm25_results = []
    else:
        bm25_results = bm25_func(chunks, query, top_k=5)

    check(f"BM25 检索返回 ≥ 3 条（实际 {len(bm25_results)}）", len(bm25_results) >= 3,
          f"len={len(bm25_results)}")

    # --- 向量 ---
    from rag.B1_10.vector_store import query as vec_query
    vec_results = vec_query(collection, query, top_k=5)
    check(f"向量检索返回 ≥ 3 条（实际 {len(vec_results)}）", len(vec_results) >= 3,
          f"len={len(vec_results)}")

    # --- 融合 ---
    if hasattr(hr, "rrf_fuse"):
        fused = hr.rrf_fuse(bm25_results, vec_results, top_k=5)
    elif hasattr(hr, "hybrid_search"):
        # hybrid_search 可能内部自己做 bm25 + vec
        fused = hr.hybrid_search(chunks, collection, query, top_k=5)
    elif hasattr(hr, "fuse"):
        fused = hr.fuse(bm25_results, vec_results, top_k=5)
    else:
        fused = []

    check(f"RRF/混合融合返回 ≥ 3 条（实际 {len(fused)}）", len(fused) >= 3,
          f"len={len(fused)}")

    # --- rerank 开关（核心验收：rerank=True vs False 顺序不同）---
    rerank_func = getattr(hr, "rerank", None) or getattr(hr, "cross_encoder_rerank", None)
    hybrid_func = getattr(hr, "hybrid_search", None) or getattr(hr, "fuse", None)

    if hybrid_func is not None and "rerank" in str(hybrid_func.__code__.co_varnames[:10]):
        # hybrid 函数接受 rerank 参数
        result_no = hybrid_func(chunks, collection, query, top_k=5, rerank=False)
        result_yes = hybrid_func(chunks, collection, query, top_k=5, rerank=True)
    elif rerank_func is not None:
        # 分开：融合 + rerank
        result_no = list(fused)
        result_yes = rerank_func(fused, query)
    else:
        result_no = list(fused)
        result_yes = list(fused)

    # 比较两个列表的第一个元素（或完整顺序）
    def _signatures(results):
        """提取结果的 id/content 签名用于比较顺序。"""
        sigs = []
        for r in results:
            if isinstance(r, dict):
                sigs.append(r.get("id") or r.get("content", "")[:50])
            elif isinstance(r, (tuple, list)):
                sigs.append(str(r[0])[:50])
            else:
                sigs.append(str(r)[:50])
        return sigs

    sig_no = _signatures(result_no)
    sig_yes = _signatures(result_yes)
    order_changed = sig_no != sig_yes

    check("rerank=False 与 rerank=True 输出顺序不同（backlog 核心验收）",
          order_changed,
          f"no_rerank[0]={sig_no[0] if sig_no else 'N/A'!r}, "
          f"yes_rerank[0]={sig_yes[0] if sig_yes else 'N/A'!r}")

    print(f"       → rerank=False top-1: {sig_no[0][:80] if sig_no else 'N/A'}")
    print(f"       → rerank=True  top-1: {sig_yes[0][:80] if sig_yes else 'N/A'}")

except Exception as e:
    check("BM25 + 向量 + 融合 + rerank 全链路执行成功", False, str(e))
    import traceback
    traceback.print_exc()
    _summary_exit()


# ---------------------------------------------------------------------------
# 4. CLI 入口
# ---------------------------------------------------------------------------
print("\n▶️  [4] CLI 入口可执行")

try:
    proc = subprocess.run(
        ["uv", "run", "python", "rag/B11_16/hybrid_retrieve.py",
         "--pdf", str(demo_pdf), "--query", "what is RAG", "--top-k", "4"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=30,
    )
    combined = proc.stdout + proc.stderr
    check("hybrid_retrieve.py CLI 执行无崩溃", proc.returncode == 0,
          f"exit={proc.returncode}, stderr={proc.stderr[:200]}")
    check("CLI 输出包含 BM25/融合/rerank 关键词",
          bool(re.search(r'(BM25|bm25|RRF|rrf|rerank|融合|hybrid)', combined, re.IGNORECASE)),
          f"输出 {len(combined)} 字符，未见关键词")
except subprocess.TimeoutExpired:
    check("CLI 30s 内完成", False, "超时")
except Exception as e:
    check("CLI 可执行", False, str(e))


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()
