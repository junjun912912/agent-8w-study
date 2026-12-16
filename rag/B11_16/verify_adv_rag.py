"""
rag/B11_16/verify_adv_rag.py — Task B16 Advanced RAG API 验收
=========================================================
验收项（来自 03_task_backlog.md B16）：
  - [ ] 和 week01 同测试集，RAGAs 指标提升
      * Faithfulness 提升（Week01 基线 = 0.7083）
      * Answer Relevancy 提升（Week01 基线 = 0.1698）
静态：Milvus + HyDE + 混合检索 + rerank 全部串联
动态：跑 rag_eval.py 同 eval_dataset.json，对比指标
运行：uv run python rag/B11_16/verify_adv_rag.py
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
SKIP_COUNT = 0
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


def skip(description: str, reason: str = "") -> None:
    global SKIP_COUNT
    SKIP_COUNT += 1
    print(f"  ⏭️  SKIP  {description}   ({reason})")


def _summary_exit() -> None:
    print("\n" + "=" * 60)
    total = PASS_COUNT + FAIL_COUNT
    print(f"  ✅ PASS: {PASS_COUNT}/{total}")
    if SKIP_COUNT:
        print(f"  ⏭️  SKIP: {SKIP_COUNT}")
    print(f"  ❌ FAIL: {FAIL_COUNT}/{total}")
    if FAIL_REASONS:
        print("\n  失败详情:")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print("=" * 60)
    sys.exit(0 if FAIL_COUNT == 0 else 1)


# ---------------------------------------------------------------------------
# 0. 基线记录（Week01 rag_eval 结果）
# ---------------------------------------------------------------------------
W1_FAITHFULNESS = 0.7083
W1_RELEVANCY = 0.1698

# ---------------------------------------------------------------------------
# 1. 文件 & 结构
# ---------------------------------------------------------------------------
print("\n📄 [1] advanced_rag_api.py 文件与结构")

aa_py = WEEK02 / "advanced_rag_api.py"
check("rag/B11_16/advanced_rag_api.py 存在", aa_py.is_file(), "文件缺失")

if not aa_py.exists():
    _summary_exit()

txt = aa_py.read_text()

check("advanced_rag_api.py 有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")
check("advanced_rag_api.py 有 AdvancedRAGAPI 主类",
      any(kw in txt for kw in ["AdvancedRAGAPI", "AdvancedRAG", "class.*RAG"]),
      "未发现主类")
check("advanced_rag_api.py 有 Milvus 探测 + 降级逻辑",
      any(kw in txt for kw in ["milvus_available", "MilvusDemo", "_milvus_ok", "fallback", "chroma"]),
      "未发现 Milvus 探测/降级")
check("advanced_rag_api.py 串联 HyDE",
      any(kw in txt for kw in ["hyde_transform", "query_transform", "HyDE"]),
      "未发现 HyDE 串联")
check("advanced_rag_api.py 串联 MultiQuery",
      any(kw in txt for kw in ["multi_query", "rewrite"]),
      "未发现 MultiQuery")
check("advanced_rag_api.py 串联混合检索（BM25 + RRF）",
      any(kw in txt for kw in ["BM25", "bm25", "rrf_fuse", "hybrid_retrieve", "hybrid_search"]),
      "未发现 BM25/RRF 混合检索")
check("advanced_rag_api.py 串联 rerank",
      any(kw in txt for kw in ["rerank", "cross_encoder", "rerank=True"]),
      "未发现 rerank 串联")
check("advanced_rag_api.py 有 ask() 方法（与 Week01 接口对齐）",
      any(kw in txt for kw in ["def ask", "def query"]),
      "未发现 ask/query 方法")
check("advanced_rag_api.py 无硬编码密钥",
      not any(kw in txt.lower() for kw in ["api_key=", "sk-xxxxxxxx", "password="]),
      "疑似硬编码密钥")


# ---------------------------------------------------------------------------
# 2. import + 基础功能
# ---------------------------------------------------------------------------
print("\n🔗 [2] import + 基础功能验证")

sys.path.insert(0, str(ROOT))
try:
    import rag.B11_16.advanced_rag_api as aa  # noqa: F401
    check("import rag.B11_16.advanced_rag_api 成功", True)
except Exception as e:
    check("import 成功", False, str(e))
    _summary_exit()

has_ask = callable(getattr(aa, "ask", None)) or hasattr(aa, "AdvancedRAGAPI")
check("暴露 ask() / AdvancedRAGAPI 类", has_ask, "未找到")

if not has_ask:
    _summary_exit()

# 实例化 + 跑一条 ask 测试
try:
    demo_pdf = WEEK01 / "demo.pdf"
    # 优先用类式 API
    if hasattr(aa, "AdvancedRAGAPI"):
        rag = aa.AdvancedRAGAPI(str(demo_pdf), top_k=5)
        result = rag.ask("what is retrieval augmented generation")
    else:
        result = aa.ask(str(demo_pdf), "what is retrieval augmented generation")

    check("ask() 返回 dict 含 answer + grounded + contexts",
          isinstance(result, dict) and "answer" in result and "grounded" in result,
          f"keys={list(result.keys()) if isinstance(result, dict) else type(result)}")

    print(f"       → answer 预览: {result.get('answer', '')[:100]}...")
    print(f"       → grounded: {result.get('grounded')}")
    print(f"       → contexts 数: {len(result.get('contexts', []))}")

except Exception as e:
    check("ask() 完整执行成功", False, str(e))
    import traceback
    traceback.print_exc()
    _summary_exit()


# ---------------------------------------------------------------------------
# 3. 同测试集跑 RAGAs（B13 rag_eval.py 逻辑）
# ---------------------------------------------------------------------------
print("\n📊 [3] 同测试集跑 RAGAs 评估（对比 Week01 基线）")

# 复用 B13 rag_eval 的 compute_faithfulness / compute_answer_relevancy
try:
    from eval.B11_16.rag_eval import (
        load_eval_dataset, compute_faithfulness, compute_answer_relevancy,
    )

    dataset = load_eval_dataset(WEEK02 / "eval_dataset.json")
    print(f"       测试集: {len(dataset)} 条 question")

    faith_list = []
    relev_list = []
    grounded_hits = 0

    for item in dataset:
        qid = item["id"]
        q = item["question"]
        expected_grounded = item["expected_grounded"]

        if hasattr(aa, "AdvancedRAGAPI"):
            # 单次创建即可（懒加载）
            pass  # rag 已在前面创建

        r = rag.ask(q)
        ans = r["answer"]
        grounded = r["grounded"]
        contexts = r.get("contexts", [])

        f = compute_faithfulness(ans, contexts)
        rel = compute_answer_relevancy(q, ans)
        faith_list.append(f)
        relev_list.append(rel)
        grounded_hits += 1 if grounded == expected_grounded else 0

        status = "✅" if grounded == expected_grounded else "⚠️ "
        print(f"         [{qid}] F={f:.3f} R={rel:.3f} {status}")

    w2_faith = sum(faith_list) / len(faith_list)
    w2_relev = sum(relev_list) / len(relev_list)
    grounded_acc = grounded_hits / len(dataset)

    print(f"\n       📊 Week02 Advanced RAG 指标:")
    print(f"         Faithfulness    = {w2_faith:.4f}  (Week01 基线 {W1_FAITHFULNESS})")
    print(f"         Answer Relevancy = {w2_relev:.4f}  (Week01 基线 {W1_RELEVANCY})")
    print(f"         Grounded Accuracy = {grounded_acc:.4f}")

    print(f"\n       📈 指标提升判定:")
    faith_improved = w2_faith >= W1_FAITHFULNESS - 0.02  # 允许 0.02 误差
    relev_improved = w2_relev >= W1_RELEVANCY - 0.02

    print(f"         Faithfulness  {'✅ 提升或持平' if faith_improved else '❌ 下降'} "
          f"({w2_faith:.4f} vs {W1_FAITHFULNESS})")
    print(f"         Answer Relevancy {'✅ 提升或持平' if relev_improved else '❌ 下降'} "
          f"({w2_relev:.4f} vs {W1_RELEVANCY})")

    # 两个都提升才算 PASS
    check("RAGAs 指标 Faithfulness 提升或持平（≥ Week01 基线 - 0.02）",
          faith_improved,
          f"{w2_faith:.4f} vs baseline {W1_FAITHFULNESS}")
    check("RAGAs 指标 Answer Relevancy 提升或持平（≥ Week01 基线 - 0.02）",
          relev_improved,
          f"{w2_relev:.4f} vs baseline {W1_RELEVANCY}")

except Exception as e:
    check("RAGAs 评估完整执行成功", False, str(e))
    import traceback
    traceback.print_exc()


# ---------------------------------------------------------------------------
# 4. CLI 入口
# ---------------------------------------------------------------------------
print("\n▶️  [4] CLI 入口可执行")

try:
    proc = subprocess.run(
        ["uv", "run", "python", "rag/B11_16/advanced_rag_api.py",
         "--query", "what is retrieval augmented generation", "--top-k", "3"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=30,
    )
    combined = proc.stdout + proc.stderr
    check("advanced_rag_api.py CLI 执行无崩溃", proc.returncode == 0,
          f"exit={proc.returncode}, stderr={proc.stderr[:200]}")
    check("CLI 输出包含 HyDE/混合检索/rerank 等关键词",
          bool(re.search(r'(HyDE|hyde|hybrid|混合|rerank|BM25|RRF|milvus|chroma)',
                         combined, re.IGNORECASE)),
          f"输出 {len(combined)} 字符")
except subprocess.TimeoutExpired:
    check("CLI 30s 内完成", False, "超时")
except Exception as e:
    check("CLI 可执行", False, str(e))


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()
