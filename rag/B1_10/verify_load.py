"""
rag/B1_10/verify_load.py — Task B6 PDF 加载 + 递归切分 验收脚本
============================================================
验收项：
  1. load_split.py 存在且有 docstring
  2. import load_split 不崩溃，暴露 load_pdf / recursive_split 函数
  3. 运行 load_split.py demo（自动生成 demo.pdf 或读取现成的）
  4. PDF 至少读出 1 页文本，递归切分出多个 chunk
  5. chunk 重叠 / 尺寸合理，文本预览输出

运行：uv run python rag/B1_10/verify_load.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WEEK01 = ROOT / "rag/B1_10"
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


def _make_demo_pdf(path: Path) -> None:
    """用 fpdf2 生成一个简单的中文 demo PDF（多页 + 长文本）。"""
    from fpdf import FPDF

    pdf = FPDF()
    # fpdf2 默认不支持中文，用内置字体 + 英文足够做验证
    chapters = [
        (
            "Chapter 1: Introduction to RAG",
            "Retrieval-Augmented Generation (RAG) is a technique that combines "
            "information retrieval with text generation. The core idea is simple: "
            "when a user asks a question, instead of relying solely on the language "
            "model's parametric knowledge, we first retrieve relevant documents from "
            "a vector database, then feed those documents as context to the LLM.\n\n"
            "This approach significantly reduces hallucination because the model is "
            "grounded in actual retrieved content rather than guessing based on its "
            "training distribution. A typical RAG pipeline consists of five stages: "
            "Document Loading, Text Splitting, Embedding & Vector Store Indexing, "
            "Retrieval, and Generation. Each stage can be independently optimized."
        ),
        (
            "Chapter 2: Document Loading Strategies",
            "Loading documents into a RAG system is the first critical step. "
            "Common document types include PDF, Markdown, HTML, Word DOCX, "
            "and plain text. For PDFs, libraries like pypdf or pdfplumber can extract "
            "text page by page. It is important to preserve page boundaries because "
            "they are useful metadata during retrieval.\n\n"
            "Loading pipelines often involve multiple formats, so a robust system "
            "should have a strategy pattern: detect file extension, route to the "
            "appropriate loader, and return a unified document structure with "
            "page number, source path, and raw text fields."
        ),
        (
            "Chapter 3: Text Splitting and Chunking",
            "After loading, documents must be split into manageable chunks before "
            "embedding. The most common strategy is recursive character splitting: "
            "start with a large chunk size, split by paragraph boundaries first, "
            "then by sentences, then by words, until each chunk is within the target "
            "size. Overlap between consecutive chunks ensures contextual continuity "
            "at boundaries.\n\n"
            "A good chunk size depends on the embedding model's context window and "
            "the downstream use case. Typical ranges are 300-1000 characters. "
            "Overlap is usually 10-20 percent of chunk size."
        ),
        (
            "Chapter 4: Embeddings and Vector Stores",
            "Embeddings convert text chunks into dense vectors of fixed dimension. "
            "Popular models include text-embedding-v3, bge-m3, and all-MiniLM-L6-v2. "
            "Once embedded, vectors are stored in a vector database. For lightweight "
            "local development, Chroma is an excellent choice. For production workloads, "
            "Milvus, Qdrant, or Weaviate offer better scalability.\n\n"
            "Vector similarity search uses cosine distance to find the top K most "
            "relevant chunks for a given query. The retrieved chunks become the "
            "context window for the LLM generation step."
        ),
        (
            "Chapter 5: Generation and Evaluation",
            "The final stage combines retrieved context with the original user question "
            "into a structured prompt. Modern RAG systems include custom instructions "
            "that guide the LLM to answer only from the provided context and to cite "
            "sources where possible.\n\n"
            "Evaluation is crucial for RAG quality. Metrics like faithfulness ensure "
            "the LLM does not invent information beyond the retrieved context. "
            "Answer relevancy measures how well the generated answer matches the "
            "intent of the original question. RAGAs is a popular evaluation framework "
            "that computes these metrics automatically."
        ),
    ]

    for title, body in chapters:
        pdf.add_page()
        pdf.set_font("Helvetica", size=16)
        pdf.multi_cell(0, 10, title)
        pdf.ln(4)
        pdf.set_font("Helvetica", size=11)
        # 把 body 拆成小段写进去，fpdf 对长文本要多调 multi_cell
        for para in body.split("\n\n"):
            pdf.multi_cell(0, 6, para)
            pdf.ln(2)

    path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(path))


# ---------------------------------------------------------------------------
# 0. 确保 demo.pdf 存在
# ---------------------------------------------------------------------------
print("\n📂 [0] 准备 demo.pdf")

demo_pdf = WEEK01 / "demo.pdf"
if not demo_pdf.exists():
    print(f"       → demo.pdf 不存在，用 fpdf2 动态生成: {demo_pdf}")
    try:
        _make_demo_pdf(demo_pdf)
        check("动态生成 demo.pdf 成功", demo_pdf.exists(), "生成后文件仍不存在")
    except Exception as e:
        check("动态生成 demo.pdf 成功", False, str(e))
        _summary_exit()
else:
    print(f"       → 复用已有 demo.pdf: {demo_pdf}")
    check("demo.pdf 存在", True)


# ---------------------------------------------------------------------------
# 1. 文件 & 结构
# ---------------------------------------------------------------------------
print("\n📄 [1] load_split.py 文件与结构")

load_py = WEEK01 / "load_split.py"
check("rag/B1_10/load_split.py 存在", load_py.is_file(), "文件缺失")

if not load_py.exists():
    _summary_exit()

txt = load_py.read_text()

check("load_split.py 有模块级 docstring",
      txt.strip().startswith('"""'),
      "文件头部缺 docstring")

check("load_split.py 有 pypdf 导入",
      "pypdf" in txt or "PdfReader" in txt,
      "未发现 pypdf/PdfReader")

check("load_split.py 有递归切分逻辑",
      any(kw in txt for kw in ["recursive", "split", "chunk", "overlap", "paragraph", "sentence"]),
      "未发现 recursive_split / chunk / overlap 等关键词")

check("load_split.py 无硬编码密钥",
      not any(kw in txt.lower() for kw in ["api_key=", "sk-xxxxxxxx", "password="]),
      "疑似硬编码密钥")

# 函数有 docstring
check("load_split.py 关键函数有 docstring",
      bool(re.search(r'def\s+\w+.*:\s*\n\s*"""', txt, re.MULTILINE)),
      "未发现 def ... : 后跟 \"\"\" 的 docstring")


# ---------------------------------------------------------------------------
# 2. import 链
# ---------------------------------------------------------------------------
print("\n🔗 [2] import load_split 不崩溃")

sys.path.insert(0, str(ROOT))
try:
    import rag.B1_10.load_split as ls  # noqa: F401
    check("import rag.B1_10.load_split 成功", True)
except Exception as e:
    check("import rag.B1_10.load_split 成功", False, str(e))
    _summary_exit()

# 必须有 load_pdf 和 recursive_split
has_load_pdf = hasattr(ls, "load_pdf") and callable(ls.load_pdf)
has_rec_split = hasattr(ls, "recursive_split") and callable(ls.recursive_split)
check("暴露 load_pdf(pdf_path) 函数", has_load_pdf, "未找到 callable load_pdf")
check("暴露 recursive_split(text) 函数", has_rec_split, "未找到 callable recursive_split")

if not (has_load_pdf and has_rec_split):
    _summary_exit()


# ---------------------------------------------------------------------------
# 3. 功能性测试：PDF 加载
# ---------------------------------------------------------------------------
print("\n📚 [3] PDF 加载测试")

try:
    pages = ls.load_pdf(str(demo_pdf))
    check(f"load_pdf 成功读取 PDF", True)
    check(f"至少读出 1 页文本（实际 {len(pages)} 页）", len(pages) >= 1, f"读出 {len(pages)} 页")

    # 每页应该有文字
    non_empty = [p for p in pages if p.strip()]
    check(f"有文本内容的页数 ≥ 1（实际 {len(non_empty)}）", len(non_empty) >= 1,
          f"所有页都是空文本")

    total_chars = sum(len(p) for p in non_empty)
    check(f"总文本量 ≥ 500 字符（实际 {total_chars}）", total_chars >= 500,
          f"仅 {total_chars} 字符，内容太少")

except Exception as e:
    check(f"load_pdf 成功读取 PDF", False, str(e))
    _summary_exit()


# ---------------------------------------------------------------------------
# 4. 递归切分测试
# ---------------------------------------------------------------------------
print("\n✂️  [4] 递归切分测试")

all_text = "\n\n".join(non_empty)

try:
    chunks = ls.recursive_split(all_text, chunk_size=400, overlap=50)
    check(f"recursive_split 返回 list[str]", isinstance(chunks, list), f"返回类型: {type(chunks).__name__}")
    check(f"切分出 ≥ 2 个 chunk（实际 {len(chunks)}）", len(chunks) >= 2, f"仅 {len(chunks)} 个 chunk")

    # 每个 chunk 都应该是非空字符串
    all_strings = all(isinstance(c, str) and c.strip() for c in chunks)
    check(f"所有 chunk 都是非空 str", all_strings, f"发现类型/空串异常")

    # chunk 长度大致符合 chunk_size（允许 +20% 因为切到边界）
    oversized = [c for c in chunks if len(c) > 400 * 1.25]
    check(f"chunk 长度不过度（>500 字符的数量）≤ 10%",
          len(oversized) <= max(1, len(chunks) // 10),
          f"oversized chunk: {len(oversized)}/{len(chunks)}")

    # 打印前 3 个 chunk 预览（带字符数）
    print(f"       → 分块数量: {len(chunks)}")
    for i, c in enumerate(chunks[:3]):
        preview = c[:80].replace("\n", " ")
        print(f"       → chunk[{i}] ({len(c)} chars): {preview}...")

except Exception as e:
    check(f"recursive_split 执行成功", False, str(e))


# ---------------------------------------------------------------------------
# 5. CLI 入口（__main__）
# ---------------------------------------------------------------------------
print("\n▶️  [5] CLI 入口（__main__）可执行")

try:
    proc = subprocess.run(
        ["uv", "run", "python", "rag/B1_10/load_split.py", str(demo_pdf)],
        capture_output=True, text=True, cwd=str(ROOT), timeout=30,
    )
    combined = proc.stdout + proc.stderr
    check("load_split.py demo CLI 执行无崩溃", proc.returncode == 0,
          f"exit={proc.returncode}, stderr={proc.stderr[:300]}")
    check("CLI 输出包含 'chunk' 或 '页' 信息",
          "chunk" in combined.lower() or "页" in combined or "分块" in combined or "page" in combined.lower(),
          f"输出 {len(combined)} 字符，未见 chunk/page 关键词")
except subprocess.TimeoutExpired:
    check("load_split.py 30s 内执行完成", False, "超时")
except Exception as e:
    check("load_split.py CLI 可执行", False, str(e))


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()

