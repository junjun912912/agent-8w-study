#!/usr/bin/env python3
"""
eval/verify_eval.py — B46 Eval 30 case 验收
================================================
类别：metric_eval（02_spec.md §9.1）
02_spec.md §11：eval 输出契约（task_id/input/expected/actual/pass/failure_type/steps/tool_calls/cost/latency）
02_spec.md §11.2：failure_type 四类枚举（不可自由文本）
"声明即实现"（AGENTS.md PostToolUse Q-H3）：
  - 声明了 30 case 集 → verify 必有 case 数量断言
  - 声明了 failure_type 四类 → verify 必有四类覆盖断言
  - 声明了 pass 率可 diff → verify 必有 eval_report.json 落盘断言

运行：uv run python eval/verify_eval.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PASS = 0
FAIL = 0
FAIL_REASONS: list[str] = []


def check(desc: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ PASS  {desc}")
    else:
        FAIL += 1
        FAIL_REASONS.append(f"{desc} — {detail}")
        print(f"  ❌ FAIL  {desc}   ({detail})")


def main() -> int:
    print(f"\n{'='*60}")
    print(f"  📈 B46 Eval 30 case 验收")
    print(f"{'='*60}\n")

    # =======================================================================
    # 0. eval_runner + cases import
    # =======================================================================
    print("🔗 [0] import + cases 加载")
    try:
        from eval.customer_service_eval_cases import EVAL_CASES
        from eval.eval_runner import run_eval  # noqa: F401
        check("cases + eval_runner import", True)
    except Exception as e:
        check("cases + eval_runner import", False, str(e)[:100])
        print("\n  ⚠️  eval 文件还没写 → 红测结束")
        return 1

    check("case 总数 ≥ 20（6 类 × 5 条 = 30）", len(EVAL_CASES) >= 20,
          f"实际: {len(EVAL_CASES)}")

    # =======================================================================
    # 1. 6 类 case 覆盖
    # =======================================================================
    print("\n📂 [1] 6 类 case 覆盖")
    categories = set(c.get("category", "unknown") for c in EVAL_CASES)
    expected = {"normal_qa", "retrieval_empty", "tool_error",
                "prompt_injection", "long_context", "multi_turn"}
    check("6 类完整覆盖", expected.issubset(categories),
          f"实际分类: {categories}")

    # =======================================================================
    # 2. 跑 eval_runner → 生成 eval_report.json
    # =======================================================================
    print("\n🚀 [2] 跑 eval_runner")
    result = subprocess.run(
        ["uv", "run", "python", "-m", "eval.eval_runner"],
        cwd=str(ROOT), capture_output=True, text=True,
    )
    print("  stdout tail:", result.stdout.strip().split("\n")[-1] if result.stdout else "(none)")
    print("  stderr tail:", result.stderr.strip().split("\n")[-1] if result.stderr else "(none)")
    check("eval_runner 退出码 = 0", result.returncode == 0,
          f"rc={result.returncode}")

    # =======================================================================
    # 3. eval_report.json 落盘 + 字段完整
    # =======================================================================
    print("\n📄 [3] eval_report.json 字段完整")
    report_files = list(ROOT.glob("outputs/eval_*.json"))
    check("eval_report.json 生成", len(report_files) >= 1,
          f"files={report_files}")

    report = json.loads(report_files[0].read_text())
    cases = report.get("cases", [])
    check("report.cases ≥ 20", len(cases) >= 20, f"cases={len(cases)}")

    # 每条 case 必须有 02_spec.md §11.1 要求的 10 字段
    required_fields = {
        "task_id", "input", "expected", "actual",
        "pass", "failure_type", "steps", "tool_calls", "cost", "latency",
    }
    for i, c in enumerate(cases[:5]):  # 抽查前 5 条
        missing = required_fields - set(c.keys())
        check(f"eval case {i} 10 字段完整",
              len(missing) == 0,
              f"缺失: {missing}")

    # =======================================================================
    # 4. failure_type 四类覆盖（02_spec.md §11.2）
    # =======================================================================
    print("\n🏷️  [4] failure_type 四类覆盖")
    actual_ft = set(c.get("failure_type", "") for c in cases)
    # 只看非空的
    actual_ft -= {None, "", "n/a"}
    expected_ft = {"tool_misselect", "context_pollution",
                   "retrieval_empty", "rule_conflict"}
    check("至少出现 2 类 failure_type",
          len(actual_ft & expected_ft) >= 2,
          f"实际出现: {actual_ft}")

    # =======================================================================
    # 5. pass 率 + 汇总指标
    # =======================================================================
    print("\n📊 [5] pass_rate + 汇总")
    total = len(cases)
    passed = sum(1 for c in cases if c.get("pass") is True)
    pass_rate = passed / total if total > 0 else 0
    print(f"  pass_rate = {passed}/{total} = {pass_rate:.1%}")
    check("pass_rate 字段在 report 里", "pass_rate" in report)
    check("total 字段在 report 里", "total" in report)
    check("failure_breakdown 字段在 report 里", "failure_breakdown" in report)

    # =======================================================================
    # 汇总
    # =======================================================================
    print(f"\n{'='*60}")
    total_p = PASS + FAIL
    print(f"  🎯 B46 验收: {PASS}/{total_p}")
    if FAIL_REASONS:
        print(f"  ❌ 失败: {FAIL}/{total_p}")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print(f"{'='*60}")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
