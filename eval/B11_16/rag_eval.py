"""
rag/B11_16/rag_eval.py — Task B13 RAGAs 评估脚本
================================================
功能：
    - 加载 eval_dataset.json 测试数据集
    - 对每条 question 执行 week01.rag_core RAG 链路
    - 计算两个 RAGAs 核心指标：
        1. Faithfulness（忠实度）
           = 回答中的 claims 有多少是基于检索到的 context（不编造）
        2. Answer Relevancy（答案相关性）
           = 回答是否真正回答了 question（token overlap + IDF 加权）
    - 输出 per-item + overall 汇总

设计说明：
    - 两个指标都用启发式计算，**无额外 pip 依赖**（纯 Python + re）
    - eval_dataset.json 里的 expected_grounded=False 条目应触发 RAGCore 拒答，
      此时 faithfulness 应该 ≈ 1.0（拒答 = 没编造）
    - Faithfulness 计算：
        faithfulness = (支持的 claims 数) / (总 claims 数)
        claim 定义：句号/换行分隔的短句
        支持判定：claim 中的核心 token 出现在某个 context chunk 里
    - Answer Relevancy 计算：
        先算 token overlap ratio（answer tokens ∩ question tokens / question tokens）
        再加 IDF 加权（稀有词命中权重更高）
        relevancy = overlap_ratio * 0.5 + idf_score * 0.5

运行：uv run python rag/B11_16/rag_eval.py
"""

from __future__ import annotations

import argparse
import json
import math
import re
import uuid
from collections import Counter
from pathlib import Path
from typing import Dict, List


# ===========================================================================
# Step 1：Tokenizer（和 hybrid_retrieve.py 一致）
# ===========================================================================
def _tokenize(text: str) -> List[str]:
    """简单分词：小写 + 按非字母数字切 + 过滤单字。"""
    if not text:
        return []
    text = text.lower()
    tokens = re.findall(r"[a-z0-9]+", text)
    return [t for t in tokens if len(t) > 1]


def _split_claims(text: str) -> List[str]:
    """把 answer 拆成短句（claims）。"""
    if not text:
        return []
    # 按句号、分号、感叹号、换行、数字编号拆
    claims = re.split(r'[.。!！;；\n]+|\d+\.\s+', text)
    claims = [c.strip() for c in claims if len(c.strip()) > 10]  # 太短的忽略
    return claims


# ===========================================================================
# Step 2：Faithfulness 计算
# ===========================================================================
def compute_faithfulness(answer: str, contexts: List[Dict]) -> float:
    """计算 Faithfulness（忠实度）。

    启发式：把 answer 拆成 claims，检查每个 claim 是否"被 contexts 支持"。

    claim 支持判定：
        - claim 中的核心 token（长度 > 3）有 ≥ 1 个出现在某个 context chunk 中
        - 且 claim 中有 ≥ 30% 的 token 出现在 contexts 中

    Args:
        answer:   LLM 生成的回答
        contexts: 检索到的 chunk 列表（{content, ...}）

    Returns:
        0.0 ~ 1.0 — 越接近 1 越忠实（没编造）
    """
    if not answer or not contexts:
        return 0.0

    # 把 contexts 拼成一个大字符串（方便 tokenize）
    context_text = "\n".join(c.get("content", "") for c in contexts)
    context_tokens = set(_tokenize(context_text))

    claims = _split_claims(answer)
    if not claims:
        return 0.0  # answer 没有有效 claims → 不算忠实

    supported = 0
    for claim in claims:
        claim_tokens = set(_tokenize(claim))
        if not claim_tokens:
            continue

        # 核心 token（长度 > 3）
        core_tokens = {t for t in claim_tokens if len(t) > 3}
        if not core_tokens:
            core_tokens = claim_tokens  # 退而用所有 token

        # 条件 1：核心 token 命中
        core_hit = core_tokens & context_tokens

        # 条件 2：总 token 重叠比例
        overlap_ratio = len(claim_tokens & context_tokens) / max(len(claim_tokens), 1)

        if core_hit and overlap_ratio >= 0.3:
            supported += 1

    return supported / max(len(claims), 1)


# ===========================================================================
# Step 3：Answer Relevancy 计算
# ===========================================================================
def compute_answer_relevancy(question: str, answer: str) -> float:
    """计算 Answer Relevancy（答案相关性）。

    启发式：
        1. token overlap ratio（answer tokens ∩ question tokens / question tokens）
        2. IDF 加权的 overlap score（稀有词命中权重更高）
        3. answer 长度惩罚：太短（<20 字符）→ relevancy 上限 0.3

    Args:
        question: 用户原始问题
        answer:   LLM 生成的回答

    Returns:
        0.0 ~ 1.0 — 越接近 1 越相关
    """
    if not question or not answer:
        return 0.0

    q_tokens = set(_tokenize(question))
    a_tokens = set(_tokenize(answer))

    if not q_tokens:
        return 0.0

    # 1. token overlap ratio
    overlap = q_tokens & a_tokens
    overlap_ratio = len(overlap) / max(len(q_tokens), 1)

    # 2. IDF 加权 score（基于 answer 里所有 token 的 idf）
    # 模拟：answer 里出现的 token 在 answer 内部的 df（token 越稀有 idf 越高）
    all_answer_tokens = _tokenize(answer)
    if len(all_answer_tokens) > 3:
        df_ans = Counter(all_answer_tokens)
        N_ans = len(all_answer_tokens)
        idf_score = 0.0
        for t in overlap:
            # 用在 answer 内部的 idf 近似：在 answer 里越稀有权重越高
            df = df_ans.get(t, 0)
            if df > 0:
                idf = math.log((N_ans - df + 0.5) / (df + 0.5) + 1)
                idf_score += idf
        # 归一化（理论上 idf_score 最大约 ln(N_ans+1) * len(overlap)）
        idf_score = idf_score / max(len(q_tokens), 1) / math.log(max(N_ans + 1, 2))
        idf_score = min(idf_score, 1.0)
    else:
        idf_score = 0.0

    relevancy = overlap_ratio * 0.5 + idf_score * 0.5

    # 3. 太短惩罚
    if len(answer.strip()) < 20:
        relevancy = min(relevancy, 0.3)

    return min(relevancy, 1.0)


# ===========================================================================
# Step 4：数据集加载 + 评估运行
# ===========================================================================
def load_eval_dataset(dataset_path: str | Path) -> List[Dict]:
    """加载 eval_dataset.json。"""
    with open(dataset_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("items", [])


def run_evaluation(
    dataset_path: str | Path,
    pdf_path: str | Path,
    verbose: bool = True,
) -> Dict:
    """执行完整评估流程。

    Args:
        dataset_path: eval_dataset.json 路径
        pdf_path:     要评估的 PDF（week01 rag_core 用它构建 RAG）
        verbose:      每条打印详细结果

    Returns:
        dict — {overall: {faithfulness, relevancy}, items: [...]}
    """
    from rag.B1_10.rag_core import RAGCore

    # 1. 加载数据集
    items = load_eval_dataset(dataset_path)
    print(f"📚 加载评估数据集: {dataset_path}")
    print(f"   共 {len(items)} 条 question")

    # 2. 初始化 RAGCore
    print(f"\n🔧 初始化 RAGCore (pdf={pdf_path})...")
    rag = RAGCore(str(pdf_path), top_k=3)

    # 3. 逐条评估
    results: List[Dict] = []
    faithfulness_sum = 0.0
    relevancy_sum = 0.0
    n = 0

    for item in items:
        qid = item.get("id", "?")
        question = item.get("question", "")
        expected_grounded = item.get("expected_grounded", True)

        # 跑 RAG
        rag_result = rag.ask(question)
        answer = rag_result["answer"]
        grounded = rag_result["grounded"]
        contexts = rag_result.get("contexts", [])

        # 计算指标
        faithfulness = compute_faithfulness(answer, contexts)
        relevancy = compute_answer_relevancy(question, answer)

        # 判断预期 grounded 与实际是否一致
        grounded_match = (grounded == expected_grounded)

        per_item = {
            "id": qid,
            "question": question,
            "answer": answer[:120] + "..." if len(answer) > 120 else answer,
            "grounded": grounded,
            "expected_grounded": expected_grounded,
            "grounded_match": grounded_match,
            "faithfulness": round(faithfulness, 4),
            "answer_relevancy": round(relevancy, 4),
            "context_count": len(contexts),
        }
        results.append(per_item)

        faithfulness_sum += faithfulness
        relevancy_sum += relevancy
        n += 1

        if verbose:
            status = "✅" if grounded_match else "⚠️ "
            print(f"\n  {status} [{qid}] {question[:50]}...")
            print(f"      grounded={grounded} (expect={expected_grounded})  match={'✅' if grounded_match else '❌'}")
            print(f"      faithfulness={faithfulness:.3f}  answer_relevancy={relevancy:.3f}")

    # 4. 汇总
    overall_faithfulness = faithfulness_sum / max(n, 1)
    overall_relevancy = relevancy_sum / max(n, 1)

    report = {
        "dataset": str(dataset_path),
        "pdf": str(pdf_path),
        "total_questions": n,
        "overall": {
            "faithfulness": round(overall_faithfulness, 4),
            "answer_relevancy": round(overall_relevancy, 4),
            "grounded_accuracy": round(sum(1 for r in results if r["grounded_match"]) / max(n, 1), 4),
        },
        "items": results,
    }

    return report


# ===========================================================================
# Step 5：CLI 入口
# ===========================================================================
def print_report(report: Dict) -> None:
    """打印最终评估报告。"""
    print("\n" + "=" * 60)
    print("  📊 RAGAs 评估报告")
    print("=" * 60)

    ov = report["overall"]
    print(f"\n  Total questions: {report['total_questions']}")
    print(f"  🎯 Faithfulness    = {ov['faithfulness']:.4f}  (0→全编造, 1→全忠实)")
    print(f"  🎯 Answer Relevancy = {ov['answer_relevancy']:.4f}  (0→不相关, 1→完全相关)")
    print(f"  🎯 Grounded Accuracy = {ov['grounded_accuracy']:.4f}  (grounded=True 正确拒答)")

    print("\n  📈 Per-Item Summary:")
    for r in report["items"]:
        status = "✅" if r["grounded_match"] else "⚠️ "
        print(f"    {status} [{r['id']}] F={r['faithfulness']:.2f}  R={r['answer_relevancy']:.2f}  "
              f"grounded={r['grounded']}")

    print("\n" + "=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="RAGAs 评估脚本")
    parser.add_argument("--dataset", default=str(Path(__file__).resolve().parent / "eval_dataset.json"),
                        help="eval_dataset.json 路径")
    parser.add_argument("--pdf", default=str(Path(__file__).resolve().parent.parent / "week01" / "demo.pdf"),
                        help="要评估的 PDF 路径")
    parser.add_argument("--output", default=None, help="可选：输出 JSON 报告路径")
    args = parser.parse_args()

    report = run_evaluation(args.dataset, args.pdf)
    print_report(report)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"\n  💾 JSON 报告已保存: {args.output}")
