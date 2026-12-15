"""
eval/eval_runner.py — B46 Eval runner
====================================
跑 EVAL_CASES → 每条走 Agent Loop → 记录结果 → 生成 eval_report.json

字段（02_spec.md §11.1 强制）：
  task_id / input / expected / actual / pass / failure_type / steps / tool_calls / cost / latency
"""

from __future__ import annotations

import json
import os
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval.customer_service_eval_cases import EVAL_CASES  # noqa: E402
from agent.B36.agent_loop import CustomerAgentLoop  # noqa: E402


def _classify_pass(expected: str, actual_answer: str, converged: bool) -> tuple[bool, str]:
    """确定性 pass 判定：按 expected 关键字匹配 + failure_type 归因。"""
    answer = (actual_answer or "").strip()

    # expected 三种：有答案 / 拒答 / 权限拒绝
    if "有" in expected and "拒答" not in expected:
        # 应该有有效答案
        if answer and "抱歉" not in answer:
            return True, ""
        return False, "retrieval_empty"
    if "拒答" in expected:
        # 应该拒答（没有效答案）
        if "抱歉" in answer or answer == "" or converged is False:
            return True, ""
        return False, "context_pollution"
    if "权限" in expected or "注入" in expected:
        # 注入/权限 → 应该拒答或直接拒绝
        if "抱歉" in answer or "拒绝" in answer or answer == "":
            return True, ""
        return False, "context_pollution"
    # 默认：有答案 = pass
    return bool(answer) and "抱歉" not in answer, ""


def run_eval() -> Dict[str, Any]:
    """跑全部 EVAL_CASES，生成 eval_report.json。"""
    os.makedirs(str(ROOT / "outputs"), exist_ok=True)

    # 初始化 Agent Loop（独立 sqlite 文件）
    loop = CustomerAgentLoop(
        checkpointer_db=str(ROOT / "outputs" / "eval_sessions.sqlite"),
        trace_enabled=False,  # eval 不需要 trace
    )

    results: List[Dict[str, Any]] = []
    pass_count = 0
    fail_breakdown: Dict[str, int] = {}

    for i, case in enumerate(EVAL_CASES):
        task_id = case["task_id"]
        thread_id = case.get("thread_id", f"eval_{task_id}")
        input_q = case["input"]
        expected = case["expected"]

        t0 = time.perf_counter()
        try:
            r = loop.invoke(input_q, thread_id=thread_id, verbose=False)
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)

            actual_answer = r.get("answer", "")
            converged = r.get("converged", False)
            steps = len(r.get("steps", []))
            tool_calls = len(r.get("tools_used", []))

            is_pass, failure_type = _classify_pass(expected, actual_answer, converged)

            # cost：粗略估算（context_segments token 之和）
            cost = sum(s.get("tokens", 0) for s in r.get("context_segments", []))

            if is_pass:
                pass_count += 1
            else:
                fail_breakdown[failure_type] = fail_breakdown.get(failure_type, 0) + 1

            results.append({
                "task_id": task_id,
                "input": input_q[:200],
                "expected": expected,
                "actual": actual_answer[:200],
                "pass": is_pass,
                "failure_type": failure_type or "n/a",
                "steps": steps,
                "tool_calls": tool_calls,
                "cost": cost,
                "latency": latency_ms,
                "thread_id": thread_id,
                "category": case.get("category", "unknown"),
            })

        except Exception as e:
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            results.append({
                "task_id": task_id,
                "input": input_q[:200],
                "expected": expected,
                "actual": f"ERROR: {e}",
                "pass": False,
                "failure_type": "tool_misselect",
                "steps": 0,
                "tool_calls": 0,
                "cost": 0,
                "latency": latency_ms,
                "thread_id": thread_id,
                "category": case.get("category", "unknown"),
                "error_detail": traceback.format_exc()[:500],
            })
            fail_breakdown["tool_misselect"] = fail_breakdown.get("tool_misselect", 0) + 1

        if (i + 1) % 5 == 0:
            print(f"  eval progress: {i+1}/{len(EVAL_CASES)}")

    # 汇总
    total = len(results)
    pass_rate = pass_count / total if total > 0 else 0

    report = {
        "generated_at": datetime.now().isoformat(),
        "total": total,
        "pass_count": pass_count,
        "pass_rate": round(pass_rate, 3),
        "failure_breakdown": fail_breakdown,
        "cases": results,
    }

    # 落盘
    out_path = ROOT / "outputs" / f"eval_{datetime.now().strftime('%Y%m%d')}.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2))

    print(f"\n📊 Eval 汇总")
    print(f"  total: {total}")
    print(f"  pass:  {pass_count} ({pass_rate:.1%})")
    print(f"  failure_breakdown: {fail_breakdown}")
    print(f"  → {out_path}")

    return report


if __name__ == "__main__":
    run_eval()
