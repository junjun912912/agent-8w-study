"""
rag/B11_16/make_complex_pdf.py — 生成带表格的 demo_complex.pdf
=============================================================
用于 Task B15 parse_complex_pdf.py 测试 fixture。
包含：1 段正文 + 2 张表格（简易数据表）。
运行：uv run python rag/B11_16/make_complex_pdf.py
"""

from __future__ import annotations

from fpdf import FPDF
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "demo_complex.pdf"


class ComplexPDF(FPDF):
    def header(self):
        self.set_font("Helvetica", size=9)
        self.cell(0, 8, "Complex PDF with Tables -- Task B15 Test Fixture", align="C")
        self.ln(10)

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", size=8)
        self.cell(0, 10, f"Page {self.page_no()}", align="C")


def _draw_table(pdf: FPDF, headers: list[str], rows: list[list[str]], col_widths: list[float]) -> None:
    """手工画表格（线框 + 文本）。"""
    # Header row
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_fill_color(230, 230, 230)
    for i, h in enumerate(headers):
        pdf.cell(col_widths[i], 8, h, border=1, fill=True)
    pdf.ln()

    # Data rows
    pdf.set_font("Helvetica", size=9)
    for row in rows:
        for i, cell in enumerate(row):
            text = str(cell)[:40]  # 截断
            pdf.cell(col_widths[i], 7, text, border=1)
        pdf.ln()


def main() -> Path:
    pdf = ComplexPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=20)

    # ========== Section 1: 正文 ==========
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 10, "Chapter 6: Retrieval Optimization Techniques", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    pdf.set_font("Helvetica", size=11)
    body = (
        "Retrieval optimization is critical for production RAG systems. "
        "The following factors directly impact retrieval quality: "
        "chunk size selection, embedding model choice, vector index type, "
        "and hybrid search strategies. Table 6.1 summarizes recommended "
        "chunk sizes for different use cases, while Table 6.2 compares "
        "popular vector databases for local development scenarios."
    )
    pdf.multi_cell(0, 6, body)
    pdf.ln(4)

    # ========== Table 6.1: 推荐 Chunk Size ==========
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Table 6.1: Recommended Chunk Sizes", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    headers_1 = ["Use Case", "Chunk Size", "Overlap", "Model Dimension"]
    rows_1 = [
        ["General Q&A", "400-600 tokens", "50 tokens", "300-768"],
        ["Long Document Summarization", "800-1200 tokens", "100 tokens", "768-1024"],
        ["Code Repository", "200-400 tokens", "30 tokens", "300-768"],
        ["Legal / Contracts", "600-1000 tokens", "80 tokens", "768-1024"],
        ["Knowledge Base", "300-500 tokens", "40 tokens", "384-768"],
    ]
    _draw_table(pdf, headers_1, rows_1, [55, 55, 40, 50])
    pdf.ln(6)

    # ========== Table 6.2: 向量数据库对比 ==========
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Table 6.2: Vector Database Comparison", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    headers_2 = ["Database", "Type", "Local/Cloud", "Best For"]
    rows_2 = [
        ["ChromaDB", "Persistent", "Local", "Prototyping & Small Projects"],
        ["Milvus", "Distributed", "Both", "Production Scale RAG"],
        ["FAISS", "Library", "Local", "Research & Custom Indexing"],
        ["Qdrant", "Distributed", "Both", "Production with Rich Filtering"],
        ["Pinecone", "Managed", "Cloud", "Fully Managed Production"],
    ]
    _draw_table(pdf, headers_2, rows_2, [40, 35, 35, 85])
    pdf.ln(4)

    # ========== Section 2: 总结 ==========
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "6.3 Summary", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    pdf.set_font("Helvetica", size=10)
    summary = (
        "This chapter covered retrieval optimization for RAG systems. "
        "Key takeaways: choose chunk size based on use case, use hybrid "
        "BM25 + vector retrieval for best results, and prefer local "
        "databases like ChromaDB for learning and prototyping."
    )
    pdf.multi_cell(0, 5, summary)

    pdf.output(str(OUT))
    print(f"✅ 生成: {OUT}  ({OUT.stat().st_size / 1024:.1f} KB)")
    return OUT


if __name__ == "__main__":
    main()
