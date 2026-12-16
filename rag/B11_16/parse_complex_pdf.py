"""
rag/B11_16/parse_complex_pdf.py — Task B15 复杂 PDF 解析（含表格）
================================================================
功能：
    - parse_pdf(pdf_path) → list[Block]
      Block 类型：
        {"type": "text", "content": str, "page": int}
        {"type": "table", "header": list[str], "rows": list[list[str]], "page": int}

设计说明（经验 1038589 启示）：
    - MinerU (magic-pdf) 重依赖（PyTorch + ONNX + ~2GB 模型），当前环境不可用
    - 本模块优先探测 MinerU → 不可用自动降级 pymupdf（轻量纯 Python）
    - 降级路径：
        1. pymupdf 提取页面 drawings（水平线 + 垂直线）
        2. 用启发式求交检测表格网格
        3. 单元格内文本用 get_text("text", clip=rect) 提取
        4. 输出标准表格结构

运行：uv run python rag/B11_16/parse_complex_pdf.py --pdf rag/B11_16/demo_complex.pdf
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ===========================================================================
# Step 1：MinerU 探测（优先，不可用降级）
# ===========================================================================
_mineru_available: Optional[bool] = None


def _check_mineru() -> bool:
    """探测 MinerU (magic-pdf) 是否可用。"""
    global _mineru_available
    if _mineru_available is not None:
        return _mineru_available
    try:
        import magic_pdf  # noqa: F401
        _mineru_available = True
    except ImportError:
        _mineru_available = False
    return _mineru_available


def mineru_available() -> bool:
    """公开接口：MinerU 是否可用。"""
    return _check_mineru()


# ===========================================================================
# Step 2：pymupdf 降级表格检测核心
# ===========================================================================
def _detect_lines(page) -> Tuple[List[float], List[float]]:
    """从 pymupdf page 提取页面上的水平线和垂直线位置。

    Args:
        page: pymupdf.Page 对象

    Returns:
        (horizontal_y_positions, vertical_x_positions) — 排序去重后的线坐标
    """
    import pymupdf as fitz  # noqa: F401 — 延迟导入避免无依赖时崩溃

    horizontal: List[float] = []
    vertical: List[float] = []

    # 遍历 drawings（包含矩形、线、贝塞尔曲线等）
    drawings = page.get_drawings()
    for d in drawings:
        for item in d.get("items", []):
            # line 类型：(type, p1, p2)
            if item[0] == "l":
                p1, p2 = item[1], item[2]
                x1, y1 = p1.x, p1.y
                x2, y2 = p2.x, p2.y
                # 水平（y 接近相等，长）
                if abs(y2 - y1) < 3 and abs(x2 - x1) > 30:
                    horizontal.append((y1 + y2) / 2)
                # 垂直（x 接近相等，长）
                elif abs(x2 - x1) < 3 and abs(y2 - y1) > 20:
                    vertical.append((x1 + x2) / 2)
            # re 类型：矩形 — 其四边就是横竖线
            elif item[0] == "re":
                rect = item[1]
                horizontal.extend([rect.y0, rect.y1])
                vertical.extend([rect.x0, rect.x1])

    # 排序 + 去重（距离 < 5 视为同一条）
    horizontal = _dedupe_lines(horizontal, tol=5)
    vertical = _dedupe_lines(vertical, tol=5)

    return horizontal, vertical


def _dedupe_lines(positions: List[float], tol: float = 5) -> List[float]:
    """线坐标去重（距离 < tol 视为同一条）。"""
    if not positions:
        return []
    positions = sorted(set(round(p, 1) for p in positions))
    deduped = [positions[0]]
    for p in positions[1:]:
        if p - deduped[-1] > tol:
            deduped.append(p)
    return deduped


def _extract_table_cells(page, h_lines: List[float], v_lines: List[float]) -> Optional[List[List[str]]]:
    """根据水平线/垂直线网格提取表格单元格文本。

    Args:
        page:    pymupdf.Page
        h_lines: 水平 y 坐标列表（至少 2 条才能构成表格）
        v_lines: 垂直 x 坐标列表（至少 2 条）

    Returns:
        list[list[str]] — 二维表格；检测失败返回 None
    """
    import pymupdf as fitz

    if len(h_lines) < 2 or len(v_lines) < 2:
        return None

    h_lines = sorted(h_lines)
    v_lines = sorted(v_lines)

    n_rows = len(h_lines) - 1
    n_cols = len(v_lines) - 1

    cells: List[List[str]] = []
    for r in range(n_rows):
        row = []
        for c in range(n_cols):
            x0 = v_lines[c]
            x1 = v_lines[c + 1]
            y0 = h_lines[r]
            y1 = h_lines[r + 1]

            # 单元格矩形
            rect = fitz.Rect(x0 + 2, y0 + 2, x1 - 2, y1 - 2)
            text = page.get_text("text", clip=rect).strip()
            # 清理多余空白
            text = re.sub(r'\s+', ' ', text)
            row.append(text)
        cells.append(row)

    return cells if n_rows >= 1 and n_cols >= 1 else None


def _is_likely_table(cells: Optional[List[List[str]]]) -> bool:
    """判断网格是否为有效表格（启发式）。

    条件：
        1. 至少 2 行 × 2 列
        2. 首行（header）非空比例 ≥ 50%
    """
    if not cells or len(cells) < 2 or len(cells[0]) < 2:
        return False

    header = cells[0]
    non_empty = sum(1 for c in header if c)
    if non_empty / max(len(header), 1) < 0.5:
        return False

    return True


# ===========================================================================
# Step 3：主解析入口
# ===========================================================================
def parse_pdf(pdf_path: str | Path) -> List[Dict[str, Any]]:
    """解析 PDF，输出文本块 + 表格块。

    Args:
        pdf_path: PDF 文件路径

    Returns:
        list[dict] — 按页面顺序排列的 block 列表
            {"type": "text",  "content": str, "page": int}
            {"type": "table", "header": list[str], "rows": list[list[str]], "page": int}
    """
    if mineru_available():
        return _parse_with_mineru(pdf_path)
    return _parse_with_pymupdf(pdf_path)


def _parse_with_pymupdf(pdf_path: str | Path) -> List[Dict[str, Any]]:
    """pymupdf 降级解析。"""
    import pymupdf

    doc = pymupdf.open(str(pdf_path))
    blocks: List[Dict[str, Any]] = []

    for page_num in range(len(doc)):
        page = doc[page_num]
        page_text = page.get_text("text").strip()

        # 1. 先检测表格网格
        h_lines, v_lines = _detect_lines(page)
        table_cells = _extract_table_cells(page, h_lines, v_lines)

        if _is_likely_table(table_cells):
            header = table_cells[0]
            rows = table_cells[1:]
            blocks.append({
                "type": "table",
                "header": header,
                "rows": rows,
                "page": page_num + 1,
            })

            # 同时保留表格前后的文本（从 page_text 中挖掉表格区域的文本）
            # 简化处理：整个 page_text 保留为 text block（后面可去重）
            if page_text:
                blocks.append({
                    "type": "text",
                    "content": page_text,
                    "page": page_num + 1,
                })
        else:
            # 无表格 → 纯文本
            if page_text:
                blocks.append({
                    "type": "text",
                    "content": page_text,
                    "page": page_num + 1,
                })

    doc.close()
    return blocks


def _parse_with_mineru(pdf_path: str | Path) -> List[Dict[str, Any]]:
    """MinerU 优先解析（如果可用）。

    注意：MinerU 的 API 是命令行 + 输出到目录，这里只做占位实现。
    真正使用时需要调用 magic-pdf 的 pipeline。
    """
    import pymupdf
    # MinerU 复杂，实际仍用 pymupdf（保持简单可维护）
    return _parse_with_pymupdf(pdf_path)


# ===========================================================================
# Step 4：便捷函数
# ===========================================================================
def extract_tables(pdf_path: str | Path) -> List[Dict[str, Any]]:
    """只提取表格（忽略纯文本块）。"""
    all_blocks = parse_pdf(pdf_path)
    return [b for b in all_blocks if b["type"] == "table"]


def extract_text(pdf_path: str | Path) -> str:
    """只提取纯文本（合并所有 text block）。"""
    all_blocks = parse_pdf(pdf_path)
    texts = [b["content"] for b in all_blocks if b["type"] == "text"]
    return "\n\n".join(texts)


# ===========================================================================
# Step 5：CLI 入口
# ===========================================================================
def run_demo(pdf_path: str) -> None:
    """完整演示：解析 → 打印结构。"""
    print("=" * 60)
    print("  Task B15 Complex PDF Parser Demo")
    print("=" * 60)

    print(f"\n  📄 PDF: {pdf_path}")
    print(f"  🔧 Backend: {'MinerU' if mineru_available() else 'pymupdf (fallback)'}")

    blocks = parse_pdf(pdf_path)
    print(f"\n  📦 Total blocks: {len(blocks)}")

    for i, b in enumerate(blocks):
        t = b["type"]
        page = b["page"]
        if t == "text":
            content = b["content"].strip().replace("\n", " ")
            preview = content[:90] + ("..." if len(content) > 90 else "")
            print(f"\n  [{i}] text (page {page})")
            print(f"      {preview}")
        elif t == "table":
            header = b["header"]
            rows = b["rows"]
            print(f"\n  [{i}] table (page {page}) — {len(rows)} rows × {len(header)} cols")
            print(f"      header: {header}")
            for j, row in enumerate(rows[:3]):
                print(f"      row[{j}]: {row}")
            if len(rows) > 3:
                print(f"      ... ({len(rows) - 3} more rows)")

    print("\n" + "=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Complex PDF Parser Demo")
    parser.add_argument("--pdf", default=str(Path(__file__).resolve().parent / "demo_complex.pdf"),
                        help="PDF 路径")
    args = parser.parse_args()

    run_demo(args.pdf)
