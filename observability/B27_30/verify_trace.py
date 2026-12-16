"""
observability/B27_30/verify_trace.py — Task B27 LangSmith 链路埋点 验收
==========================================================
验收项（来自 03_task_backlog.md B27）：
  - [ ] LangSmith 后台可看到完整 trace 链路（无真实 Key → 离线 JSON trace 等价验收）
运行：uv run python observability/B27_30/verify_trace.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WEEK05 = ROOT / "observability/B27_30"
PASS_COUNT = 0
FAIL_COUNT = 0
FAIL_REASONS: list[str] = []
SKIP_COUNT = 0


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
    print(f"  验收通过: {PASS_COUNT}/{total}")
    if SKIP_COUNT:
        print(f"  ⏭️  SKIP: {SKIP_COUNT}")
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
print("\n📄 [1] trace_demo.py 文件与结构")

td_py = WEEK05 / "trace_demo.py"
check("observability/B27_30/trace_demo.py 存在", td_py.is_file(), "文件缺失")

if not td_py.exists():
    _summary_exit()

txt = td_py.read_text()

check("有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")
check("有 LangSmith Client 相关（langsmith.Client / create_run）",
      any(kw in txt for kw in ["langsmith", "Client", "create_run"]),
      "未发现 LangSmith")
check("有 TraceRecorder 类（封装在线+离线）",
      "TraceRecorder" in txt, "未发现 TraceRecorder")
check("有 start_run / end_run 方法",
      "start_run" in txt and "end_run" in txt, "未发现 run 方法")
check("有离线模式（dump_local / _local_traces）",
      any(kw in txt for kw in ["offline", "_local_traces", "dump_local", "离线"]),
      "未发现离线模式")
check("串联 Week01→Week02→Week03 组件",
      all(kw in txt for kw in ["RAGCore", "ResearchAgent", "hyde"]),
      "未发现 Week01/02/03 串联")
check("从 .env.local 读取 LANGSMITH_API_KEY",
      any(kw in txt for kw in [".env.local", "_load_env", "LANGSMITH_API_KEY"]),
      "未发现 env 加载")
check("无硬编码密钥",
      # 排除合法变量名/注释里的关键词
      not any(re.search(r'(?<!\w)(api_key\s*=\s*["\'][^"\']+["\']|sk-xxxxxxxx|password\s*=\s*["\'][^"\']+["\'])', line, re.IGNORECASE)
              for line in txt.splitlines() if not line.strip().startswith("#")),
      "疑似硬编码密钥（LANGSMITH_API_KEY 等变量名不算）")


# ---------------------------------------------------------------------------
# 2. import + 基础验证
# ---------------------------------------------------------------------------
print("\n🔗 [2] import + 基础验证")

sys.path.insert(0, str(ROOT))
try:
    import observability.B27_30.trace_demo as td  # noqa: F401
    check("import trace_demo 成功", True)
except Exception as e:
    check("import 成功", False, str(e))
    import traceback; traceback.print_exc()
    _summary_exit()

has_recorder = "TraceRecorder" in dir(td)
check("暴露 TraceRecorder 类", has_recorder, "未找到")

try:
    import langsmith
    check("langsmith 模块可 import", True)
except ImportError:
    check("langsmith 模块可 import", False, "langsmith 未安装")


# ---------------------------------------------------------------------------
# 3. 核心验收：离线模式完整 trace（无 API Key 也能看到完整链路）
# ---------------------------------------------------------------------------
print("\n🔍  [3] 核心验收：离线模式完整 trace JSON")

try:
    # 强制离线跑（不管有没有 API Key）
    recorder = td.TraceRecorder(api_key=None, offline=True)

    # 根 run
    root_id = recorder.start_root("test question: RAG 是什么？")
    check("start_root 返回 run_id（非 None）", root_id is not None, "root_id is None")

    # 子 run 1: step1
    r1 = recorder.start_run("step.hyde", run_type="tool", inputs={"q": "RAG 是什么？"})
    recorder.end_run(r1, outputs={"hyde_doc": "..."})

    # 子 run 2: step2
    r2 = recorder.start_run("step.rag", run_type="chain", inputs={"q": "RAG 是什么？"})
    recorder.end_run(r2, outputs={"answer": "RAG 是..."})

    # 子 run 3: step3
    r3 = recorder.start_run("step.research", run_type="agent", inputs={"q": "RAG 是什么？"})
    recorder.end_run(r3, outputs={"source": "vector"})

    # 子 run 4: step4
    r4 = recorder.start_run("step.fusion", run_type="chain", inputs={})
    recorder.end_run(r4, outputs={"final": "..."})

    # 根 run
    recorder.end_root(root_id, final_answer="RAG 是检索增强生成", success=True)

    check("4 个子 run + 1 个根 run（共 5 条 trace）",
          len(recorder._local_traces) == 5,
          f"traces={len(recorder._local_traces)}")

    # 验证每条 trace 字段完整
    for i, t in enumerate(recorder._local_traces):
        has_id = bool(t.get("run_id"))
        has_name = bool(t.get("name"))
        has_start = bool(t.get("start_time"))
        has_end = bool(t.get("end_time"))
        has_outputs = "outputs" in t
        has_status = t.get("status") in ("success", "error")
        all_good = has_id and has_name and has_start and has_end and has_outputs and has_status
        check(f"trace[{i}] 字段完整（id/name/start/end/outputs/status）",
              all_good,
              f"id={has_id},name={has_name},start={has_start},end={has_end},outputs={has_outputs},status={has_status}")

    # dump 到文件
    out_path = recorder.dump_local()
    check("dump_local 成功（返回 Path）", out_path is not None, "dump_local 返回 None")

    if out_path and out_path.exists():
        content = json.loads(out_path.read_text())
        check("dump 文件是合法 JSON", True)
        check("dump 文件包含 traces 数组", "traces" in content and len(content["traces"]) == 5,
              f"traces={len(content.get('traces', []))}")
        # 清理
        out_path.unlink()

except Exception as e:
    check("离线完整 trace 测试", False, str(e))
    import traceback; traceback.print_exc()
    _summary_exit()


# ---------------------------------------------------------------------------
# 4. 完整 pipeline 串跑（Week01→Week02→Week03）
# ---------------------------------------------------------------------------
print("\n🔗  [4] 完整 pipeline 串跑")

try:
    # 用 TraceRecorder 的离线模式
    recorder2 = td.TraceRecorder(api_key=None, offline=True)
    results = td.run_full_pipeline("RAG 是什么？", recorder2)

    # 至少有 research_answer（Week03）或 rag_answer（Week01）
    check("完整 pipeline 返回 answer",
          bool(results.get("research_answer")) or bool(results.get("rag_answer")) or bool(results.get("final_answer")),
          f"keys={list(results.keys())}")

    # 验证 trace 条数（至少 4 个子 run）
    n_traces = len(recorder2._local_traces)
    check(f"完整 pipeline trace 条数 ≥ 4（实际 {n_traces}）",
          n_traces >= 4, f"traces={n_traces}")

    # 验证每条 trace 的 status
    success_count = sum(1 for t in recorder2._local_traces if t.get("status") == "success")
    check(f"成功 trace 条数 ≥ 3（实际 {success_count}/{n_traces}）",
          success_count >= 3, f"success={success_count}, total={n_traces}")

    print(f"     trace 条数: {n_traces}, success: {success_count}")

except Exception as e:
    check("完整 pipeline 串跑不崩溃", False, str(e))
    import traceback; traceback.print_exc()


# ---------------------------------------------------------------------------
# 5. CLI 入口
# ---------------------------------------------------------------------------
print("\n▶️  [5] CLI 入口可执行")

try:
    proc = subprocess.run(
        ["uv", "run", "python", str(td_py),
         "--query", "retrieval augmented generation 是什么？", "--offline"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=60,
    )
    combined = proc.stdout + proc.stderr
    check("CLI 执行无崩溃", proc.returncode == 0, f"exit={proc.returncode}")
    check("CLI 输出包含 trace / run / pipeline 关键词",
          bool(re.search(r'trace|run|pipeline|链路|LangSmith|离线', combined, re.IGNORECASE)),
          f"输出 {len(combined)} 字符")
    # 最后清理可能残留的 trace_*.json
    import glob
    for f in glob.glob(str(WEEK05 / "trace_*.json")):
        Path(f).unlink()
except subprocess.TimeoutExpired:
    check("CLI 60s 内完成", False, "超时")
except Exception as e:
    check("CLI 可执行", False, str(e))


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()
