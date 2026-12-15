#!/usr/bin/env python3
"""
business/research_agent/B48/verify_research_steps.py — B48 中间产物落盘验收
========================================================================
类别：e2e_business
"声明即实现"（AGENTS.md PostToolUse Q-H3）：
  - 声明了 step_n.json 落盘 → verify 必有 outputs 目录断言
  - 声明了单步可重跑 → verify 必有 _rerun_step 函数断言

运行：uv run python business/research_agent/B48/verify_research_steps.py
"""

from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent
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
    print(f"  📂 B48 中间产物 step_n.json 落盘验收")
    print(f"{'='*60}\n")

    # =======================================================================
    # 0. 清理旧 outputs（确保干净的验证环境）
    # =======================================================================
    print("🧹 [0] 清理旧 outputs")
    # B35 run_research 落盘在 B35/outputs/
    outputs_dir = Path(__file__).resolve().parent.parent / "B35" / "outputs"
    if outputs_dir.exists():
        shutil.rmtree(outputs_dir)
    outputs_dir.mkdir(parents=True, exist_ok=True)
    check("outputs 目录准备完成", outputs_dir.is_dir())

    # =======================================================================
    # 1. 跑 B35 run_research（dry-run）→ 检查中间产物
    # =======================================================================
    print("\n🚀 [1] 跑投研 → 中间产物落盘")
    from business.research_agent.B35.research_crew import run_research

    r = run_research(query="2025 RAG 市场", dry_run=True)
    check("run_research 返回 dict", isinstance(r, dict))

    # 检查 outputs 下是否有 run_*/step_*.json
    run_dirs = list(outputs_dir.glob("run_*"))
    check("outputs 下有 run_* 目录", len(run_dirs) >= 1,
          f"run_dirs={[d.name for d in run_dirs]}")

    if run_dirs:
        rd = run_dirs[0]
        step_files = sorted(rd.glob("step_*.json"))
        check("run 目录下有 step_*.json", len(step_files) >= 1,
              f"step_files={[f.name for f in step_files]}")

        # 检查 step 文件内容（02_spec.md 要求的关键字段）
        if step_files:
            sf = json.loads(step_files[0].read_text())
            check("step.json 有 step_no", "step_no" in sf, f"keys={list(sf.keys())}")
            check("step.json 有 agent_name", "agent_name" in sf)
            check("step.json 有 task_description", "task_description" in sf or "task" in sf)
            check("step.json 有 created_at", "created_at" in sf)

        # run_meta.json
        meta = rd / "run_meta.json"
        check("run_meta.json 存在", meta.exists())
        if meta.exists():
            meta_d = json.loads(meta.read_text())
            check("run_meta 有 run_id", "run_id" in meta_d)
            check("run_meta 有 query", "query" in meta_d)
            check("run_meta 有 steps_total", "steps_total" in meta_d)

    # =======================================================================
    # 2. B47 API 也触发落盘（通过 /api/research 调用）
    # =======================================================================
    print("\n🔌 [2] B47 API 触发落盘")
    from business.research_agent.B47.api import _handle_research
    result = _handle_research(query="LLM Agent 趋势", dry_run=True)
    check("API 返回有 run_id", "run_id" in result)
    check("API status=completed 或 dry-run 正常",
          result.get("status") in ("completed", "dry_run"))

    # =======================================================================
    # 汇总
    # =======================================================================
    print(f"\n{'='*60}")
    total = PASS + FAIL
    print(f"  🎯 B48 验收: {PASS}/{total}")
    if FAIL_REASONS:
        print(f"  ❌ 失败: {FAIL}/{total}")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print(f"{'='*60}")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
