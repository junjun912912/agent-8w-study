"""
rag/B1_10/load_split.py — Task B6 PDF 加载 + 递归文本切分
======================================================
功能：
    - load_pdf(pdf_path)       → 逐页读取 PDF，返回 list[str]
    - recursive_split(text)    → 递归字符切分，支持 chunk_size + overlap
    - CLI 入口：python load_split.py <pdf_path>

设计原则（后续 B7 要直接用这些 chunk 做 embedding 入库）：
    - 切分策略：段落 → 句子 → 字符，从粗到细递归
    - overlap 确保相邻 chunk 在边界处有语义连续性
    - 返回 list[str]，不带额外元数据（week02+ 再引入 Document 类）

运行：uv run python rag/B1_10/load_split.py rag/B1_10/demo.pdf
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import List


# ===========================================================================
# Step 1：PDF 加载
# ===========================================================================
def load_pdf(pdf_path: str | Path) -> List[str]:
    """读取 PDF 逐页文本。

    Args:
        pdf_path: PDF 文件路径

    Returns:
        每一页提取到的文本字符串，按页码顺序排列；空页会是空字符串
    """
    from pypdf import PdfReader

    path = Path(pdf_path)
    if not path.exists():
        raise FileNotFoundError(f"PDF 不存在: {path}")
    if path.suffix.lower() != ".pdf":
        raise ValueError(f"文件不是 PDF: {path}")

    reader = PdfReader(str(path))
    pages: List[str] = []
    for i, page in enumerate(reader.pages):
        try:
            text = page.extract_text() or ""
        except Exception as e:
            # 单页提取失败不影响整体，记录空串
            text = ""
        pages.append(text.strip())

    return pages


def load_markdown(md_path: str | Path) -> str:
    """读取 Markdown 文件，返回完整文本字符串。

    Markdown 结构（# / ## / --- / ``` 代码块）在 recursive_split 里
    会被 \n\n 分隔符自然切分，不需要单独解析 AST。

    Args:
        md_path: .md 文件路径

    Returns:
        完整文本（去掉 Markdown 标记后，纯文本）
    """
    path = Path(md_path)
    if not path.exists():
        raise FileNotFoundError(f"Markdown 不存在: {path}")
    if path.suffix.lower() not in (".md", ".markdown"):
        raise ValueError(f"文件不是 Markdown: {path}")

    text = path.read_text(encoding="utf-8")
    # 简单清理：去掉代码块围栏、图片语法（保留链接文本）
    text = re.sub(r"```[\s\S]*?```", "[代码块]", text)  # 代码块内容保留标记
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", text)     # 去掉图片
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text) # 链接只保留文字
    # 把标题降级：# 标题 → 标题（保留内容，让切分正常工作）
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.MULTILINE)
    return text.strip()


def load_document(file_path: str | Path) -> str | List[str]:
    """统一入口：按文件后缀自动选 load_pdf / load_markdown。

    Args:
        file_path: 支持 .pdf / .md / .markdown / .txt

    Returns:
        .pdf → List[str]（逐页）
        .md / .txt → str（完整文本）
    """
    path = Path(file_path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return load_pdf(str(path))
    if suffix in (".md", ".markdown"):
        return load_markdown(str(path))
    if suffix == ".txt":
        return path.read_text(encoding="utf-8")
    raise ValueError(f"不支持的文件类型: {suffix}")


# ===========================================================================
# Step 2：递归字符切分
# ===========================================================================
# 切分分隔符优先级（从粗到细）
_SEPARATORS = [
    "\n\n",           # 段落
    "\n",             # 换行（段落内自然换行）
    "。！？.!?",       # 句末标点（中英混合）
    "；;：:",          # 分句标点
    "，,、",          # 短语停顿
    " ",              # 单词/汉字间空格
    "",               # 最后兜底：无分隔符，硬切片
]


def recursive_split(
    text: str,
    chunk_size: int = 500,
    overlap: int = 50,
    separators: List[str] | None = None,
) -> List[str]:
    """递归字符切分：优先按最粗的分隔符切块，超过 chunk_size 就退一级。

    核心思想（来自 LangChain RecursiveCharacterTextSplitter）：
        1. 尝试用当前最粗分隔符 split 原文
        2. 每个子块若 ≤ chunk_size，直接收入结果
        3. 若子块仍 > chunk_size，递归用下一级更细的分隔符切
        4. 所有 chunk 收集完后，相邻 chunk 之间做 overlap 扩展

    Args:
        text:       要切分的长文本
        chunk_size: 单个 chunk 最大字符数（默认 500）
        overlap:    相邻 chunk 的重叠字符数（默认 50）
        separators: 自定义分隔符列表；None 则用默认优先级

    Returns:
        切分好的 chunk 列表
    """
    if not text or not text.strip():
        return []

    if separators is None:
        separators = list(_SEPARATORS)

    # ---------- 内部递归函数 ----------
    def _split_with_sep(content: str, sep_idx: int) -> List[str]:
        """用 separators[sep_idx] 切 content。"""
        if sep_idx >= len(separators):
            # 无分隔符，硬切片
            return [content[i:i + chunk_size] for i in range(0, len(content), chunk_size)]

        sep = separators[sep_idx]
        if sep == "":
            # 空分隔符 = 硬切片
            return [content[i:i + chunk_size] for i in range(0, len(content), chunk_size)]

        # 先 replace 统一换行，再 split
        pieces = content.split(sep)
        pieces = [p.strip() for p in pieces if p.strip()]

        # 递归处理每一块
        result: List[str] = []
        current_buffer = ""

        for piece in pieces:
            candidate = (current_buffer + sep + piece) if current_buffer else piece

            if len(candidate) <= chunk_size:
                # 还装得下，继续加
                current_buffer = candidate
            else:
                # 当前块装不下了
                if len(current_buffer) > 0:
                    # 先把已累积的 current_buffer 收进去
                    if len(current_buffer) <= chunk_size:
                        result.append(current_buffer)
                    else:
                        # current_buffer 本身就超了 → 下一级分隔符递归
                        result.extend(_split_with_sep(current_buffer, sep_idx + 1))

                # 然后处理 piece：本身是否超长
                if len(piece) <= chunk_size:
                    current_buffer = piece
                else:
                    # piece 也超长 → 递归下一级
                    result.extend(_split_with_sep(piece, sep_idx + 1))
                    current_buffer = ""  # 清空 buffer

        if current_buffer:
            result.append(current_buffer)

        return result

    # ---------- 第一步：用最粗分隔符开始 ----------
    chunks = _split_with_sep(text, 0)

    # ---------- 第二步：overlap 扩展 ----------
    if overlap > 0 and len(chunks) >= 2:
        overlapped: List[str] = [chunks[0]]
        for i in range(1, len(chunks)):
            prev = chunks[i - 1]
            curr = chunks[i]
            # 从上一个 chunk 尾部取 overlap 字符
            tail = prev[-overlap:] if len(prev) > overlap else prev
            overlapped.append(tail + curr)
        chunks = overlapped

    # ---------- 第三步：清空前导尾随空白 ----------
    chunks = [c.strip() for c in chunks if c.strip()]

    return chunks


# ===========================================================================
# Step 3：CLI 入口
# ===========================================================================
def main(pdf_path: str) -> None:
    """完整演示：读 PDF → 打印页数 → 递归切分 → 打印 chunk 预览。"""
    print("=" * 60)
    print("  Task B6 PDF Load + Recursive Split Demo")
    print("=" * 60)

    pdf = Path(pdf_path)
    print(f"  📄 输入 PDF: {pdf}")

    # 1. 加载
    pages = load_pdf(str(pdf))
    non_empty_pages = [p for p in pages if p.strip()]
    total_chars = sum(len(p) for p in non_empty_pages)
    print(f"  📚 总页数: {len(pages)}  (含文本页 {len(non_empty_pages)})")
    print(f"  🔤 总文本量: {total_chars} 字符")

    # 2. 打印前 2 页预览
    for i, page_text in enumerate(non_empty_pages[:2]):
        preview = page_text[:100].replace("\n", " ")
        print(f"  📝 page[{i}] 预览: {preview}...")

    # 3. 合并所有页做切分（RAG 实际会按页 + chunk 做 metadata，这里先演示核心逻辑）
    all_text = "\n\n".join(non_empty_pages)
    chunks = recursive_split(all_text, chunk_size=400, overlap=50)

    print(f"\n  ✂️  chunk_size=400, overlap=50")
    print(f"  📦 分块数量: {len(chunks)}")

    # 4. 打印前 3 个 chunk 预览
    for i, c in enumerate(chunks[:3]):
        preview = c[:120].replace("\n", " ")
        print(f"  🔹 chunk[{i}] ({len(c)} chars): {preview}...")

    print("=" * 60)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: uv run python rag/B1_10/load_split.py <pdf_path>")
        print("示例: uv run python rag/B1_10/load_split.py rag/B1_10/demo.pdf")
        sys.exit(1)

    main(sys.argv[1])
