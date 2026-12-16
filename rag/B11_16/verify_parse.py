"""
rag/B11_16/verify_parse.py — Task B15 复杂 PDF 解析（含表格）验收
================================================================
验收项（来自 03_task_backlog.md B15）：
  - [ ] 表格文本成功提取
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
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
# 0. 前置：demo_complex.pdf 存在
# ---------------------------------------------------------------------------
print("\n📂 [0] 前置条件检查")

complex_pdf = WEEK02 / "demo_complex.pdf"
make_script = WEEK02 / "make_complex_pdf.py"
if not complex_pdf.exists() and make_script.exists():
    subprocess.run(["uv", "run", "python", str(make_script)],
                   capture_output=True, cwd=str(ROOT), timeout=15)
check("demo_complex.pdf 存在", complex_pdf.exists(), "文件缺失")


# ---------------------------------------------------------------------------
# 1. parse_complex_pdf.py 文件 & 结构
# ---------------------------------------------------------------------------
print("\n📄 [1] parse_complex_pdf.py 文件与结构")

pc_py = WEEK02 / "parse_complex_pdf.py"
check("rag/B11_16/parse_complex_pdf.py 存在", pc_py.is_file(), "文件缺失")

if not pc_py.exists():
    _summary_exit()

txt = pc_py.read_text()

check("parse_complex_pdf.py 有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")
check("parse_complex_pdf.py 有 MinerU 探测逻辑",
      any(kw in txt for kw in ["mineru", "magic_pdf", "magic-pdf"]),
      "未发现 MinerU/magic-pdf 探测")
check("parse_complex_pdf.py 有 pymupdf 降级",
      any(kw in txt for kw in ["pymupdf", "fitz"]),
      "未发现 pymupdf/fitz 降级")
check("parse_complex_pdf.py 有表格检测（水平线/垂直线）",
      any(kw in txt for kw in ["_detect_lines", "h_lines", "v_lines", "horizontal", "vertical"]),
      "未发现水平线/垂直线检测")
check("parse_complex_pdf.py 有表格网格提取",
      any(kw in txt for kw in ["_extract_table_cells", "cells", "grid"]),
      "未发现 cells 提取")
check("parse_complex_pdf.py 暴露 parse_pdf 主函数",
      any(kw in txt for kw in ["def parse_pdf", "parse_pdf("]),
      "未发现 parse_pdf")
check("parse_complex_pdf.py 暴露 extract_tables 辅助函数",
      any(kw in txt for kw in ["def extract_tables"]),
      "未发现 extract_tables")
check("parse_complex_pdf.py 无硬编码密钥",
      not any(kw in txt.lower() for kw in ["api_key=", "sk-xxxxxxxx", "password="]),
      "疑似硬编码密钥")


# ---------------------------------------------------------------------------
# 2. import + parse_pdf 功能验证
# ---------------------------------------------------------------------------
print("\n🔗 [2] import + 功能验证")

sys.path.insert(0, str(ROOT))
try:
    import rag.B11_16.parse_complex_pdf as pc  # noqa: F401
    check("import rag.B11_16.parse_complex_pdf 成功", True)
except Exception as e:
    check("import rag.B11_16.parse_complex_pdf 成功", False, str(e))
    _summary_exit()

has_parse = callable(getattr(pc, "parse_pdf", None))
has_extract_tables = callable(getattr(pc, "extract_tables", None))
check("暴露 parse_pdf()", has_parse, "未找到 callable parse_pdf")
check("暴露 extract_tables()", has_extract_tables, "未找到 callable extract_tables")

if not (has_parse and has_extract_tables):
    _summary_exit()

# 运行 parse_pdf
blocks = pc.parse_pdf(str(complex_pdf))
check(f"parse_pdf 返回 {len(blocks)} 个 block", len(blocks) >= 3,
      f"len={len(blocks)}")

# 统计 table / text block 类型
tables = [b for b in blocks if b["type"] == "table"]
texts = [b for b in blocks if b["type"] == "text"]
check(f"检测到 ≥ 1 张表格（实际 {len(tables)}）", len(tables) >= 1,
      f"tables={len(tables)}")

# --- 核心验收项：表格文本成功提取 ---
print("\n  🎯 核心验收：表格文本成功提取")
for i, t in enumerate(tables):
    header = t.get("header", [])
    rows = t.get("rows", [])
    n_rows = len(rows)
    n_cols = len(header)
    print(f"     table[{i}] page={t['page']}: {n_rows} rows x {n_cols} cols")

# 对每张表格检查：header 非空 + rows 非空
all_good = True
for t in tables:
    header = t.get("header", [])
    rows = t.get("rows", [])
    if not header or not rows:
        all_good = False
        break
    # 检查 header 有预期关键词
    header_str = " ".join(header).lower()
    if not any(kw in header_str for kw in ["use case", "database", "chunk", "dimension", "best"]):
        all_good = False

check("表格 header + rows 非空且包含预期关键词", all_good,
      f"tables={tables}")

# 检查具体数据：chunk size 表格里有 "General Q&A"
found_qa = any(
    "general q&a" in " ".join(t.get("rows", [[]])[0] if t.get("rows") else []).lower() or
    "use case" in " ".join(t.get("header", [])).lower()
    for t in tables
)
check("表格包含 'General Q&A' 或 'Use Case' 预期数据", found_qa,
      "未找到预期数据（表格可能是空洞）")

# extract_tables 只返回 table
only_tables = pc.extract_tables(str(complex_pdf))
check(f"extract_tables 返回 {len(only_tables)} 张表（与全 parse_pdf 一致）",
      len(only_tables) == len(tables),
      f"extract_tables={len(only_tables)}, parse_pdf tables={len(tables)}")


# ---------------------------------------------------------------------------
# 3. CLI 入口
# ---------------------------------------------------------------------------
print("\n▶️  [3] CLI 入口可执行")

try:
    proc = subprocess.run(
        ["uv", "run", "python", "rag/B11_16/parse_complex_pdf.py",
         "--pdf", str(complex_pdf)],
        capture_output=True, text=True, cwd=str(ROOT), timeout=15,
    )
    combined = proc.stdout + proc.stderr
    check("parse_complex_pdf.py CLI 执行无崩溃", proc.returncode == 0,
          f"exit={proc.returncode}")
    # 输出必须包含 table 关键词
    check("CLI 输出包含 'table' 关键词（表格检测成功）",
          bool(re.search(r'table|表格|rows.*cols', combined, re.IGNORECASE)),
          f"输出 {len(combined)} 字符，未见 table 关键词")
except subprocess.TimeoutExpired:
    check("CLI 15s 内完成", False, "超时")
except Exception as e:
    check("CLI 可执行", False, str(e))


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()
