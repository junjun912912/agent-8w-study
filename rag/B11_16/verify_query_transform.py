"""
rag/B11_16/verify_query_transform.py — Task B11 HyDE + MultiQuery 验收
=====================================================================
验收项（来自 03_task_backlog.md B11）：
  1. query_transform.py 存在且能 import
  2. 暴露 hyde_transform(query) → 返回假设文档字符串
  3. 暴露 multi_query_transform(query) → 返回 list[str]（多条改写 query）
  4. 输出包含原始 query + 改写后的多条 query
  5. 无硬编码密钥；函数有 docstring
运行：uv run python rag/B11_16/verify_query_transform.py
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
# 1. 文件 & 结构
# ---------------------------------------------------------------------------
print("\n📄 [1] query_transform.py 文件与结构")

qt_py = WEEK02 / "query_transform.py"
check("rag/B11_16/query_transform.py 存在", qt_py.is_file(), "文件缺失")

if not qt_py.exists():
    _summary_exit()

txt = qt_py.read_text()

check("query_transform.py 有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")
check("query_transform.py 有 hyde_transform 函数",
      "hyde_transform" in txt or "HyDE" in txt, "未发现 hyde_transform / HyDE")
check("query_transform.py 有 multi_query_transform 函数",
      "multi_query_transform" in txt or "MultiQuery" in txt,
      "未发现 multi_query_transform / MultiQuery")
check("query_transform.py 有 Fake LLM（无真实 API Key）",
      any(kw in txt for kw in ["Fake", "fake", "preset", "mock"]),
      "未发现 Fake LLM（week02 仍不需要真实 API Key）")
check("query_transform.py 无硬编码密钥",
      not any(kw in txt.lower() for kw in ["api_key=", "sk-xxxxxxxx", "password="]),
      "疑似硬编码密钥")
check("query_transform.py 关键函数有 docstring",
      bool(re.search(r'def\s+\w+.*:\s*\n\s*"""', txt, re.MULTILINE)),
      "未发现 def ... : 后跟 \"\"\" 的 docstring")


# ---------------------------------------------------------------------------
# 2. import + 暴露符号
# ---------------------------------------------------------------------------
print("\n🔗 [2] import + 暴露符号")

sys.path.insert(0, str(ROOT))
try:
    import rag.B11_16.query_transform as qt  # noqa: F401
    check("import rag.B11_16.query_transform 成功", True)
except Exception as e:
    check("import rag.B11_16.query_transform 成功", False, str(e))
    _summary_exit()

has_hyde = hasattr(qt, "hyde_transform") and callable(qt.hyde_transform)
has_multi = (hasattr(qt, "multi_query_transform") and callable(qt.multi_query_transform)) or \
            (hasattr(qt, "multi_query") and callable(qt.multi_query))
check("暴露 hyde_transform(query) 函数", has_hyde, "未找到 callable hyde_transform")
check("暴露 multi_query_transform(query) 函数", has_multi, "未找到 callable multi_query_transform")

if not (has_hyde and has_multi):
    _summary_exit()


# ---------------------------------------------------------------------------
# 3. HyDE：原始 query → 假设文档（RAG 领域内容）
# ---------------------------------------------------------------------------
print("\n📐 [3] HyDE — 假设文档生成")

query = "what is retrieval augmented generation"

try:
    hyde_result = qt.hyde_transform(query)
    check("hyde_transform 返回 str", isinstance(hyde_result, str), f"type={type(hyde_result).__name__}")
    check("HyDE 假设文档非空且 ≥ 50 字符",
          isinstance(hyde_result, str) and len(hyde_result) >= 50,
          f"len={len(hyde_result) if isinstance(hyde_result, str) else 'N/A'}")
    # HyDE 假设文档应该"像"是一篇回答 query 的文档 → 含 RAG / retrieval 等关键词
    check("HyDE 假设文档包含 'RAG' 或 'retrieval' 等领域关键词",
          bool(re.search(r'(RAG|retrieval|augmented|generation|向量|检索)', hyde_result, re.IGNORECASE)),
          f"hyde 预览: {hyde_result[:120]}")

    print(f"       → 原始 query: '{query}'")
    print(f"       → HyDE 假设文档预览: {hyde_result[:140]}...")
except Exception as e:
    check("hyde_transform 正常执行", False, str(e))
    _summary_exit()


# ---------------------------------------------------------------------------
# 4. MultiQuery：原始 query → 多条改写 query（≥ 3 条，角度多样化）
# ---------------------------------------------------------------------------
print("\n🔢 [4] MultiQuery — 多条改写 query")

try:
    multi_func = getattr(qt, "multi_query_transform", None) or getattr(qt, "multi_query", None)
    multi_result = multi_func(query)

    # 可能返回 list[str] 或 dict{original, queries}
    if isinstance(multi_result, list):
        queries = multi_result
    elif isinstance(multi_result, dict):
        queries = multi_result.get("queries", multi_result.get("expanded", []))
    else:
        queries = []

    check("multi_query 返回 list[str]", isinstance(queries, list), f"type={type(multi_result).__name__}")
    check(f"返回 ≥ 3 条改写 query（实际 {len(queries)}）", len(queries) >= 3,
          f"len={len(queries)}")

    # 每条都应是非空 str
    all_strings = all(isinstance(q, str) and q.strip() for q in queries)
    check("所有改写 query 都是非空 str", all_strings, "发现空串或非 str")

    # 原始 query 应该在输出里（backlog 验收项：输出原始 query）
    flat_queries = [q.lower() for q in queries]
    original_in_output = any(query.lower() in q for q in flat_queries) or \
                         (isinstance(multi_result, dict) and multi_result.get("original") is not None)
    check("输出包含原始 query（backlog 验收项）", original_in_output,
          f"原始 '{query}' 未在输出中；queries={queries}")

    # 打印预览
    print(f"       → 原始 query: '{query}'")
    for i, q in enumerate(queries[:4]):
        print(f"       → rewrite[{i}]: {q}")

except Exception as e:
    check("multi_query_transform 正常执行", False, str(e))
    _summary_exit()


# ---------------------------------------------------------------------------
# 5. CLI 入口
# ---------------------------------------------------------------------------
print("\n▶️  [5] CLI 入口（__main__）可执行")

try:
    proc = subprocess.run(
        ["uv", "run", "python", "rag/B11_16/query_transform.py",
         "--query", "what is RAG retrieval augmented generation"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=15,
    )
    combined = proc.stdout + proc.stderr
    check("query_transform.py CLI 执行无崩溃", proc.returncode == 0,
          f"exit={proc.returncode}, stderr={proc.stderr[:200]}")
    check("CLI 输出包含 HyDE 或 MultiQuery 关键词",
          bool(re.search(r'(HyDE|hyde|MultiQuery|rewrite|改写|假设)', combined, re.IGNORECASE)),
          f"输出 {len(combined)} 字符，未见 HyDE/MultiQuery 关键词")
except subprocess.TimeoutExpired:
    check("CLI 15s 内完成", False, "超时")
except Exception as e:
    check("CLI 可执行", False, str(e))


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()
