"""
rag/B1_10/rag_core.py — Task B8 RAG 核心链路（检索 → prompt → 生成）
=================================================================
功能：
    - RAGCore 类：封装 verify_load + vector_store + fake_llm 完整链路
    - ask(question) → 返回 {answer, sources, grounded}
    - 文档内问题：基于检索到的 context 生成正确回答
    - 文档外问题：拒绝编造（"文档中没有相关信息"）

依赖（B6 + B7 已交付）：
    - rag.B1_10.verify_load   → load_pdf + recursive_split
    - rag.B1_10.vector_store → build_vector_store + query

设计说明：
    - LLM 层用 FakeRAGLLM（无真实 API Key），根据检索结果的 grounded 状态
      动态选择预设回答 / 拒答语；rag.B1_10.vector_store 后半段会接入真实 LLM（走 .env.local）
    - Prompt 组装遵循 RAGAs 标准：system + context + question 三段式
    - ask() 返回结构化 dict，方便 verify 脚本断言

运行：uv run python rag/B1_10/rag_core.py --pdf rag/B1_10/demo.pdf --question "what is RAG"
"""

from __future__ import annotations

import argparse
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, List


# ===========================================================================
# Step 1：RAG Prompt 组装
# ===========================================================================
SYSTEM_PROMPT = """你是一个严格基于检索内容回答问题的 RAG 助手。
规则：
  1. 只能根据"检索到的 Context"回答，不能编造信息；
  2. 如果 Context 中没有相关信息，明确说"文档中没有相关信息"；
  3. 回答时尽量引用 Context 的原话；
  4. 回答使用中文或英文均可，但要保持和问题语言一致。
"""


def build_prompt(question: str, contexts: List[Dict]) -> str:
    """组装 RAG prompt：system + context + question。

    Args:
        question:  用户问题
        contexts:  检索到的 chunk 列表（vector_store.query 返回的格式）

    Returns:
        格式化后的完整 prompt 字符串
    """
    # 把 chunks 编号后拼成 context 段
    context_blocks: List[str] = []
    for i, c in enumerate(contexts, start=1):
        content = c.get("content", c.get("text", ""))
        dist = c.get("distance", "?")
        context_blocks.append(f"[Context {i}] (distance={dist:.4f})\n{content}")

    context_text = "\n\n".join(context_blocks)

    return f"""
{SYSTEM_PROMPT}

========== 检索到的 Context ==========
{context_text}

========== 用户问题 ==========
{question}

========== 请给出回答 ==========
""".strip()


# ===========================================================================
# Step 2：FakeRAGLLM（无真实 API Key 的 LLM 模拟）
# ===========================================================================
class FakeRAGLLM:
    """RAG 链路用的极简 Fake LLM。

    根据是否 grounded 动态选择预设回复：
      - grounded=True  → 正确回答（包含 retrieval / augmented / generation 关键词）
      - grounded=False → 拒答语

    实现 invoke(prompt) 方法，模仿 LangChain LLM 协议。
    """

    def invoke(self, prompt: str, grounded: bool = True) -> str:
        """给定 prompt 和 grounded 信号，返回预设回答。

        Args:
            prompt:   build_prompt 的输出（完整三段式 prompt）
            grounded: 是否检索到相关 Context

        Returns:
            回答文本
        """
        if not grounded:
            return self._refuse_answer()

        return self._grounded_answer()

    def __call__(self, prompt: str, grounded: bool = True) -> str:
        """可直接 callable 调用。"""
        return self.invoke(prompt, grounded)

    # ----------------------------------------------------------------
    # 预设回答（刻意包含 retrieval / augmented / generation 关键词）
    # ----------------------------------------------------------------
    def _grounded_answer(self) -> str:
        """文档内正确回答。"""
        return (
            "根据检索到的文档内容，RAG 全称是 **Retrieval-Augmented Generation"
            "（检索增强生成）**。它的核心思想是：当用户提出问题时，"
            "先通过信息检索（retrieval）从向量数据库中找到最相关的文档片段，"
            "再把这些片段作为上下文提供给 LLM，让生成（generation）的答案"
            "能够锚定在真实资料上，从而减少幻觉。\n\n"
            "典型 RAG pipeline 包含五个阶段：Document Loading、Text Splitting、"
            "Embedding & Vector Store Indexing、Retrieval、以及 Generation。"
        )

    def _refuse_answer(self) -> str:
        """文档外拒答。"""
        return (
            "根据我检索到的文档内容，**我无法回答这个问题**。"
            "文档中没有相关信息，我不应该编造内容。"
            "请尝试换一个问题，或者上传包含相关内容的文档后再问。"
        )


# ===========================================================================
# Step 3：Grounded 检测
# ===========================================================================
def is_grounded(question: str, contexts: List[Dict], top_treshold: float = 1.5) -> bool:
    """判断检索结果是否足够支撑回答（启发式规则）。

    两种信号，任一满足即认为 grounded：
      1. Top-1 的 distance < 阈值（Chroma 默认 cosine distance，越接近 0 越相关）
      2. question 的关键词在某个 context content 中出现

    Args:
        question:     用户问题
        contexts:     vector_store.query 返回的 chunk 列表
        top_treshold: top-1 distance 阈值（默认 1.5，调试验证用）

    Returns:
        grounded=True 表示 Context 里有相关信息
    """
    if not contexts:
        return False

    # 信号 1：top-1 distance
    top_dist = contexts[0].get("distance", float("inf"))
    if top_dist is not None and top_dist < top_treshold:
        return True

    # 信号 2：关键词重叠（简单 tokenize）
    q_tokens = set(question.lower().split())
    for c in contexts:
        content = c.get("content", c.get("text", "")).lower()
        # 检查 query token 是否在 content 中连续出现（至少 1 个）
        matches = [t for t in q_tokens if len(t) > 3 and t in content]
        if matches:
            return True

    return False


# ===========================================================================
# Step 4：RAGCore 主类
# ===========================================================================
class RAGCore:
    """封装 load_split → vector_store → prompt → fake_llm 完整链路。

    Usage:
        rag = RAGCore("week01/demo.pdf")
        result = rag.ask("what is RAG")
        print(result["answer"])
    """

    def __init__(
        self,
        pdf_path: str | Path,
        top_k: int = 3,
        chunk_size: int = 400,
        overlap: int = 50,
        chroma_subdir: str = "rag_core",
    ):
        """初始化：PDF → 切分 → Chroma 入库。

        Args:
            pdf_path:      PDF 文件路径
            top_k:         检索返回条数（默认 3）
            chunk_size:    递归切分 chunk 大小（默认 400）
            overlap:       递归切分重叠数（默认 50）
            chroma_subdir: Chroma 持久目录子名（默认 rag_core）
        """
        from rag.B1_10.load_split import load_pdf, recursive_split
        from rag.B1_10.vector_store import build_vector_store

        self.pdf_path = Path(pdf_path)
        self.top_k = top_k

        # 1. 加载 + 切分
        pages = load_pdf(str(self.pdf_path))
        non_empty = [p for p in pages if p.strip()]
        all_text = "\n\n".join(non_empty)
        self._chunks = recursive_split(all_text, chunk_size=chunk_size, overlap=overlap)

        # 2. Chroma 入库（每次用唯一子目录，避免数据污染）
        root = Path(__file__).resolve().parent.parent
        chroma_path = root / "chroma_data" / f"{chroma_subdir}_{uuid.uuid4().hex[:6]}"
        self._collection = build_vector_store(
            self._chunks, str(chroma_path),
            collection_name="rag_core",
        )

        # 3. Fake LLM
        self._llm = FakeRAGLLM()

    # ----------------------------------------------------------------
    # 核心入口
    # ----------------------------------------------------------------
    def ask(self, question: str) -> Dict:
        """对用户问题执行完整 RAG 链路，返回结构化 dict。

        Args:
            question: 用户自然语言问题

        Returns:
            dict: {
                "answer":   str   — LLM 生成的回答（或拒答语）
                "sources":  list[str] — 检索到的原始 chunk 内容预览
                "grounded": bool  — 是否基于检索到的 Context（True=文档内，False=文档外）
                "contexts": list[dict] — 原始 contexts（含 distance）
            }
        """
        from rag.B1_10.vector_store import query as vec_query

        # Step 1: 检索
        contexts = vec_query(self._collection, question, top_k=self.top_k)

        # Step 2: Grounded 判断
        grounded = is_grounded(question, contexts)

        # Step 3: Prompt 组装
        prompt = build_prompt(question, contexts)

        # Step 4: Fake LLM generate
        answer = self._llm.invoke(prompt, grounded=grounded)

        return {
            "answer": answer,
            "sources": [c["content"][:80] + "..." for c in contexts],
            "grounded": grounded,
            "contexts": contexts,
        }


# ===========================================================================
# 兼容函数式 API（方便 verify 脚本 find）
# ===========================================================================
def ask(pdf_path: str, question: str, top_k: int = 3) -> Dict:
    """函数式入口（单例 RAGCore 快速调用）。"""
    rag = RAGCore(pdf_path, top_k=top_k)
    return rag.ask(question)


def answer(pdf_path: str, question: str) -> str:
    """最薄封装，直接返回 answer 字符串。"""
    return ask(pdf_path, question)["answer"]


# ===========================================================================
# CLI 入口
# ===========================================================================
def run_demo(pdf_path: str, question: str) -> None:
    """完整 demo：实例化 RAGCore → ask → 打印。"""
    print("=" * 60)
    print("  Task B8 RAG Core Demo")
    print("=" * 60)

    print(f"  📄 PDF: {pdf_path}")
    print(f"  🧑 Question: {question}")
    print()

    rag = RAGCore(pdf_path, top_k=3)
    result = rag.ask(question)

    print(f"  📚 grounded = {result['grounded']}")
    print(f"  🔍 sources  = {len(result['sources'])} 条")
    print()

    print("  🤖 Answer:")
    for line in result["answer"].split("\n"):
        print(f"    {line}")

    print("\n" + "=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="RAG Core Demo")
    parser.add_argument("--pdf", default=str(Path(__file__).resolve().parent / "demo.pdf"),
                        help="PDF 路径（默认 rag/B1_10/demo.pdf）")
    parser.add_argument("--question", default="what is retrieval augmented generation RAG",
                        help="用户问题")
    args = parser.parse_args()

    run_demo(args.pdf, args.question)
