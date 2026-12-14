"""
rag_fallback.py — RAG 兜底检索
================================
Week01 RAGCore 的封装：数据库没命中时 → 向量检索 + 重排 → 生成答案。
降级策略：Chroma 不可用（无持久化数据）→ 返回空，让上层拒答。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Dict, Optional, Any
from loguru import logger

# 项目根 + week01
ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class RAGFallback:
    """RAG 兜底：优先 week01.RAGCore（Chroma），不可用时降级空结果。"""

    def __init__(self, chroma_path: Optional[Path] = None, collection_name: str = "customer_support"):
        self.chroma_path = Path(chroma_path) if chroma_path else ROOT / "chroma_data"
        self.collection_name = collection_name
        self._rag = None
        self._available = False
        self._init()

    def _init(self):
        try:
            # Week01 RAGCore
            from rag.B1_10.rag_core import RAGCore

            pdf_path = ROOT / "week01" / "demo.pdf"
            if not pdf_path.exists():
                logger.warning(f"demo.pdf 不存在 → RAG 不可用（降级）")
                return

            self._rag = RAGCore(pdf_path=str(pdf_path))
            self._available = True
            logger.info("RAGFallback 初始化成功（Chroma + RAGCore）")
        except ImportError as e:
            logger.warning(f"RAGCore import 失败 → RAG 不可用: {e}")
        except Exception as e:
            logger.warning(f"RAG 初始化失败 → 降级: {e}")

    @property
    def available(self) -> bool:
        return self._available

    def retrieve(self, question: str, top_k: int = 3) -> List[Dict[str, Any]]:
        """RAG 检索 → 上下文列表。"""
        if not self._available or not self._rag:
            return []
        try:
            result = self._rag.ask(question)
            contexts = result.get("contexts", [])
            logger.debug(f"RAG retrieved {len(contexts)} contexts for '{question[:30]}...'")
            return [{"content": c[:300]} for c in contexts[:top_k]]
        except Exception as e:
            logger.error(f"RAG retrieve 失败: {e}")
            return []

    def answer(self, question: str) -> Dict[str, Any]:
        """完整 RAG answer（Week01 RAGCore.ask() 结构）。"""
        if not self._available or not self._rag:
            return {"answer": "", "grounded": False, "contexts": []}
        try:
            return self._rag.ask(question)
        except Exception as e:
            logger.error(f"RAG answer 失败: {e}")
            return {"answer": "", "grounded": False, "contexts": []}
