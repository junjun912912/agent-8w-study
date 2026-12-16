"""
rag/B1_10/verify_vector.py — Task B7 Chroma + Embedding 入库 & 检索 验收
====================================================================
验收项：
  1. vector_store.py 存在且能被 import
  2. 能从 load_split.py 拿到 chunks
  3. 构建 Chroma 持久目录 + 入库
  4. 相似检索返回 ≥ 3 条 chunk
  5. 返回结果有 content + distance 字段
运行：uv run python rag/B1_10/verify_vector.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WEEK01 = ROOT / "rag/B1_10"
CHROMA_DIR = ROOT / "chroma_data"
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
    """打印汇总并 sys.exit。"""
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
# 0. 前置：确保 demo.pdf 存在（load_split 依赖）
# ---------------------------------------------------------------------------
print("\n📂 [0] 前置条件检查")

demo_pdf = WEEK01 / "demo.pdf"
if not demo_pdf.exists():
    # 复用 verify_load 的生成逻辑
    from verify_load import _make_demo_pdf  # noqa
    _make_demo_pdf(demo_pdf)
check("demo.pdf 存在", demo_pdf.exists(), "请先跑 verify_load.py 生成 demo.pdf")


# ---------------------------------------------------------------------------
# 1. 文件 & 结构
# ---------------------------------------------------------------------------
print("\n📄 [1] vector_store.py 文件与结构")

vs_py = WEEK01 / "vector_store.py"
check("rag/B1_10/vector_store.py 存在", vs_py.is_file(), "文件缺失")

if not vs_py.exists():
    _summary_exit()

txt = vs_py.read_text()

check("vector_store.py 有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")
check("vector_store.py 有 chromadb 导入", "chromadb" in txt, "未发现 chromadb 导入")
check("vector_store.py 有 embedding 相关代码",
      any(kw in txt for kw in ["embedding", "SentenceTransformer", "EmbeddingFunction"]),
      "未发现 embedding 代码")
check("vector_store.py 有 add / query 方法关键词",
      any(kw in txt for kw in ["add", "upsert", "query", "search", "retrieve"]),
      "未发现 add/query 相关方法")
check("vector_store.py 无硬编码密钥",
      not any(kw in txt.lower() for kw in ["api_key=", "sk-xxxxxxxx"]),
      "疑似硬编码密钥")

# 函数有 docstring
check("vector_store.py 关键函数有 docstring",
      bool(re.search(r'def\s+\w+.*:\s*\n\s*"""', txt, re.MULTILINE)),
      "未发现 def ... : 后跟 \"\"\" 的 docstring")


# ---------------------------------------------------------------------------
# 2. import 链
# ---------------------------------------------------------------------------
print("\n🔗 [2] import vector_store 不崩溃")

sys.path.insert(0, str(ROOT))
try:
    import rag.B1_10.vector_store as vs  # noqa: F401
    check("import rag.B1_10.vector_store 成功", True)
except Exception as e:
    check("import rag.B1_10.vector_store 成功", False, str(e))
    _summary_exit()

# 暴露关键函数
has_add = hasattr(vs, "build_vector_store") or hasattr(vs, "add_documents") or hasattr(vs, "build_index")
has_query = hasattr(vs, "query") or hasattr(vs, "retrieve") or hasattr(vs, "search")
check("暴露入库入口（build_vector_store / add_documents / build_index）", has_add,
      "未发现入库函数")
check("暴露检索入口（query / retrieve / search）", has_query, "未发现检索函数")

if not (has_add and has_query):
    _summary_exit()


# ---------------------------------------------------------------------------
# 3. 功能性：构建 + 入库
# ---------------------------------------------------------------------------
print("\n📦 [3] 构建 Chroma 向量库 + 入库")

# 每次验收用唯一持久目录，避免数据污染
import tempfile
import uuid
unique_id = uuid.uuid4().hex[:8]
chroma_path = ROOT / f"chroma_data" / f"verify_{unique_id}"
chroma_path.parent.mkdir(parents=True, exist_ok=True)

try:
    # 先拿到 chunks（从 load_split 调用）
    from rag.B1_10.load_split import load_pdf, recursive_split  # noqa

    pages = load_pdf(str(demo_pdf))
    non_empty = [p for p in pages if p.strip()]
    all_text = "\n\n".join(non_empty)
    chunks = recursive_split(all_text, chunk_size=400, overlap=50)
    check(f"load_split 拿到 {len(chunks)} 个 chunk", len(chunks) >= 2, f"仅 {len(chunks)} 个 chunk")

    # 调 vector_store 构建索引
    if hasattr(vs, "build_vector_store"):
        store = vs.build_vector_store(chunks, str(chroma_path))
    elif hasattr(vs, "add_documents"):
        store = vs.add_documents(chunks, str(chroma_path))
    elif hasattr(vs, "build_index"):
        store = vs.build_index(chunks, str(chroma_path))
    else:
        check("构建入库成功", False, "未找到可用的入库函数")
        _summary_exit()

    check("build_vector_store / add_documents 返回了 store 对象", store is not None, "返回 None")

except Exception as e:
    check("构建入库成功", False, str(e))
    _summary_exit()


# ---------------------------------------------------------------------------
# 4. 功能性：检索（返回 ≥ 3 条）
# ---------------------------------------------------------------------------
print("\n🔍 [4] 相似检索测试")

try:
    query_func = getattr(vs, "query", None) or getattr(vs, "retrieve", None) or getattr(vs, "search", None)
    results = query_func(store, "what is RAG retrieval augmented generation", top_k=5)

    # results 应该是 list[dict] 或 list[tuple]
    check("query 返回 list", isinstance(results, list), f"返回类型: {type(results).__name__}")

    if isinstance(results, list):
        check(f"检索返回 ≥ 3 条结果（实际 {len(results)}）", len(results) >= 3, f"仅 {len(results)} 条")

        # 每条结果应有内容
        if results:
            first = results[0]
            # 可能是 dict（content + distance）或 tuple（content, score）
            if isinstance(first, dict):
                has_content = any(k in first for k in ["content", "text", "document", "chunk"])
                has_score = any(k in first for k in ["distance", "score", "similarity"])
                check("结果 dict 含 content 字段", has_content, f"keys={list(first.keys())}")
                check("结果 dict 含 distance/score 字段", has_score, f"keys={list(first.keys())}")
            elif isinstance(first, (tuple, list)):
                check("tuple 结果至少 2 元素（content, score）", len(first) >= 2, f"len={len(first)}")

        # 打印前 3 条预览
        print("       → 检索结果预览:")
        for i, r in enumerate(results[:3]):
            if isinstance(r, dict):
                content = r.get("content", r.get("text", r.get("document", "")))
                score = r.get("distance", r.get("score", r.get("similarity", "?")))
            else:
                content = r[0] if r else ""
                score = r[1] if len(r) > 1 else "?"
            preview = str(content)[:70].replace("\n", " ")
            print(f"       → [{i}] score={score} | {preview}...")

except Exception as e:
    check("检索成功返回结果", False, str(e))


# ---------------------------------------------------------------------------
# 5. Chroma 持久目录已生成
# ---------------------------------------------------------------------------
print("\n💾 [5] Chroma 持久目录")

check("chroma 持久化目录已创建（verify 用的临时目录）", chroma_path.exists() and chroma_path.is_dir(),
      f"路径不存在: {chroma_path}")

# .gitignore 已配置 chroma_data，确认没被破坏
gi = (ROOT / ".gitignore").read_text().lower()
check(".gitignore 仍包含 chroma 忽略规则",
      any(kw in gi for kw in ["chroma_data", ".chroma"]),
      ".gitignore 疑似被破坏")


# ---------------------------------------------------------------------------
# 6. CLI 入口
# ---------------------------------------------------------------------------
print("\n▶️  [6] CLI 入口（__main__）可执行")

try:
    proc = subprocess.run(
        ["uv", "run", "python", "rag/B1_10/vector_store.py",
         str(demo_pdf), "--top-k", "3"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=120,
    )
    combined = proc.stdout + proc.stderr
    check("vector_store.py CLI 执行无崩溃", proc.returncode == 0,
          f"exit={proc.returncode}, stderr={proc.stderr[:300]}")
    check("CLI 输出包含检索关键词（chunk / result / retrieval）",
          bool(re.search(r'(chunk|result|retriev|索引|向量)', combined, re.IGNORECASE)),
          f"输出 {len(combined)} 字符，未见检索关键词")
except subprocess.TimeoutExpired:
    check("CLI 120s 内完成", False, "超时（embedding 模型首次加载可能较慢）")
except Exception as e:
    check("CLI 可执行", False, str(e))


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()
