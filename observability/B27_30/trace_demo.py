"""
observability/B27_30/trace_demo.py — Task B27 LangSmith 链路埋点
=====================================================
核心验收：LangSmith 后台可看到完整 trace 链路

设计：
    1. 从 .env.local 读 LANGSMITH_TRACING_V2 / LANGSMITH_API_KEY / LANGSMITH_PROJECT
    2. 如果有 API_KEY → 推到 LangSmith 云端（https://smith.langchain.com）
    3. 如果没 Key       → 本地保存 trace JSON（离线模式）

    串联组件（每个子组件作为一个 "run" 记录）：
        Week01 RAGCore.ask()        → run 1: "rag_core.ask"
        Week02 hybrid_retrieve      → run 2: "hybrid.search"
        Week02 query_transform      → run 3: "hyde.transform"
        Week03 ResearchAgent.ask()  → run 4: "research.agent.ask"

    用 langsmith.Client 手动创建 run（不依赖 LangChain 自动 trace）。

运行：
    # 在线模式（需要 LANGSMITH_API_KEY 在 .env.local）
    uv run python observability/B27_30/trace_demo.py --query "retrieval augmented generation 是什么？"

    # 离线模式（没 Key 也能跑，trace 存本地）
    uv run python observability/B27_30/trace_demo.py --query "..." --offline
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ===========================================================================
# Step 0：加载 .env
# ===========================================================================
def _load_env() -> Dict[str, str]:
    """从 .env.local 读取 LangSmith 相关配置（有 fallback 到 .env.example）。"""
    root = Path(__file__).resolve().parent.parent
    env_local = root / ".env.local"
    env_example = root / ".env.example"

    config: Dict[str, str] = {}
    for f in [env_example, env_local]:  # .env.local 覆盖 .env.example
        if f.exists():
            for line in f.read_text().splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                config[k.strip()] = v.strip().strip('"').strip("'")

    return config


# ===========================================================================
# Step 1：LangSmith Client 封装（在线 + 离线双模）
# ===========================================================================
class TraceRecorder:
    """统一 trace 记录器（在线 LangSmith + 离线 JSON dump）。

    设计：
        - 在线模式：langsmith.Client.create_run() → 推到 LangSmith 云端
        - 离线模式：append 到本地 _local_traces list → dump 到文件

    这样不管有没有 API Key，代码都能跑、trace 都能被记录。
    """

    def __init__(self, api_key: Optional[str] = None, project: str = "agent-8w-study",
                 offline: bool = False):
        self.api_key = api_key
        self.project = project
        self.offline = offline or not api_key  # 没 Key 自动离线
        self._client = None
        self._local_traces: List[Dict[str, Any]] = []
        self._run_ids: List[str] = []

        if not self.offline:
            try:
                from langsmith import Client
                self._client = Client(api_key=api_key, project_name=project)
                print(f"  🟢 LangSmith 在线模式（project={project}）")
            except Exception as e:
                print(f"  🟡 LangSmith Client 初始化失败（{e}），降级离线")
                self.offline = True
        else:
            print(f"  🟡 LangSmith 离线模式（trace 存本地 JSON）")

    # ---- 创建 run（手动） ----
    def start_run(self, name: str, run_type: str = "chain",
                  inputs: Optional[Dict] = None,
                  extra: Optional[Dict] = None) -> Optional[str]:
        """创建一个子 run。返回 run_id（离线模式是 UUID-like 字符串）。"""
        inputs = inputs or {}
        extra = extra or {}
        timestamp = datetime.now(timezone.utc).isoformat()

        if self.offline:
            import uuid
            run_id = f"local-{uuid.uuid4().hex[:12]}"
            self._local_traces.append({
                "run_id": run_id,
                "name": name,
                "run_type": run_type,
                "inputs": inputs,
                "start_time": timestamp,
                "extra": extra,
                "outputs": None,
                "end_time": None,
                "status": "running",
            })
            self._run_ids.append(run_id)
            return run_id

        # 在线模式
        try:
            run = self._client.create_run(
                name=name,
                run_type=run_type,
                inputs=inputs,
                extra={**extra, "project": self.project},
            )
            self._run_ids.append(str(run.id) if hasattr(run, "id") else run)
            return run_id
        except Exception as e:
            print(f"  ⚠️ start_run 失败（{e}），标记离线")
            self.offline = True
            return self.start_run(name, run_type, inputs, extra)  # 递归到离线

    def end_run(self, run_id: Optional[str],
                outputs: Optional[Dict] = None,
                error: Optional[str] = None) -> None:
        """结束一个 run。"""
        if run_id is None:
            return

        outputs = outputs or {}
        end_time = datetime.now(timezone.utc).isoformat()

        if self.offline:
            for t in reversed(self._local_traces):
                if t["run_id"] == run_id:
                    t["outputs"] = outputs
                    t["end_time"] = end_time
                    t["status"] = "error" if error else "success"
                    if error:
                        t["error"] = error
                    break
            return

        try:
            self._client.end_run(
                run_id,
                outputs=outputs,
                error=error,
            )
        except Exception as e:
            print(f"  ⚠️ end_run 失败（{e}）")

    # ---- 根 run（整个链路） ----
    def start_root(self, question: str) -> Optional[str]:
        """创建根 run（整条链路挂在它下面）。"""
        return self.start_run(
            name="trace_demo.full_pipeline",
            run_type="chain",
            inputs={"question": question},
            extra={"source": "observability/B27_30/trace_demo.py", "version": "0.1.0"},
        )

    def end_root(self, run_id: Optional[str], final_answer: str,
                 success: bool = True) -> None:
        """结束根 run。"""
        self.end_run(
            run_id,
            outputs={"final_answer": final_answer, "success": success},
            error=None if success else "pipeline_failed",
        )

    # ---- dump 本地 trace ----
    def dump_local(self, output_path: Optional[Path] = None) -> Optional[Path]:
        """离线模式下把 trace 存成 JSON 文件。"""
        if not self._local_traces:
            return None

        if output_path is None:
            root = Path(__file__).resolve().parent.parent
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_path = root / "week05" / f"trace_{ts}.json"

        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps({
            "project": self.project,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "offline": True,
            "traces": self._local_traces,
        }, indent=2, ensure_ascii=False))

        print(f"  💾 离线 trace 已存: {output_path}")
        return output_path

    # ---- 汇总 ----
    def summary(self) -> None:
        """打印 trace 汇总。"""
        if self.offline:
            total = len(self._local_traces)
            success = sum(1 for t in self._local_traces if t.get("status") == "success")
            print(f"\n  📊 离线 trace 汇总: {total} runs, {success} success")
            for t in self._local_traces:
                print(f"     [{t['status']:7s}] {t['name']}")
        else:
            print(f"\n  📊 在线 trace 已推送到 LangSmith: {len(self._run_ids)} runs")
            print(f"     🔗 https://smith.langchain.com/o/.../{self.project}")


# ===========================================================================
# Step 2：完整 pipeline（串联 Week01→Week02→Week03）
# ===========================================================================
def run_full_pipeline(question: str, recorder: TraceRecorder) -> Dict[str, Any]:
    """完整链路：HyDE 改写 → Week01 RAGCore → Week03 ResearchAgent → 返回。

    每个子步骤用 recorder.start_run/end_run 记录。
    """
    results: Dict[str, Any] = {}

    # --- Step 1: HyDE 改写（Week02 query_transform）---
    run1 = recorder.start_run(
        name="step.hyde_transform",
        run_type="tool",
        inputs={"query": question},
    )
    try:
        # MIGRATED: removed old week path: sys.path.insert(0, str(Path(__file__).resolve().parent.paren
        from query_transform import hyde_transform  # type: ignore
        hyde_doc = hyde_transform(question)
        results["hyde_doc"] = hyde_doc
        recorder.end_run(run1, outputs={"hyde_doc": hyde_doc[:100]})
    except Exception as e:
        recorder.end_run(run1, error=str(e))
        results["hyde_doc"] = None

    # --- Step 2: Week01 RAGCore.ask() ---
    run2 = recorder.start_run(
        name="step.rag_core.ask",
        run_type="chain",
        inputs={"question": question, "hyde_doc": (results.get("hyde_doc") or "")[:50]},
    )
    try:
        # MIGRATED: removed old week path: sys.path.insert(0, str(Path(__file__).resolve().parent.paren
        from rag_core import RAGCore  # type: ignore
        from pathlib import Path as P
        rag = RAGCore(pdf_path=str(P(__file__).resolve().parent.parent / "week01" / "demo.pdf"))
        rag_result = rag.ask(question)
        results["rag_answer"] = rag_result.get("answer", "")
        results["grounded"] = rag_result.get("grounded", False)
        recorder.end_run(run2, outputs={
            "grounded": results["grounded"],
            "answer": results["rag_answer"][:200],
        })
    except Exception as e:
        recorder.end_run(run2, error=str(e))
        results["rag_answer"] = f"[RAGCore 异常: {e}]"
        results["grounded"] = False

    # --- Step 3: Week03 ResearchAgent 路由 ---
    run3 = recorder.start_run(
        name="step.research_agent.route",
        run_type="agent",
        inputs={"question": question},
    )
    try:
        # MIGRATED: removed old week path: sys.path.insert(0, str(Path(__file__).resolve().parent.paren
        from research_agent import ResearchAgent  # type: ignore
        agent = ResearchAgent()
        r3 = agent.ask(question)
        results["research_answer"] = r3.get("answer", "")
        results["source"] = r3.get("source", "unknown")
        recorder.end_run(run3, outputs={
            "source": results["source"],
            "answer": results["research_answer"][:200],
        })
    except Exception as e:
        recorder.end_run(run3, error=str(e))
        results["research_answer"] = f"[ResearchAgent 异常: {e}]"
        results["source"] = "error"

    # --- Step 4: 最终融合 ---
    run4 = recorder.start_run(
        name="step.final_fusion",
        run_type="chain",
        inputs={"results_keys": list(results.keys())},
    )
    try:
        # 优先用 ResearchAgent 的结果（它能路由 vector/search）
        final = results.get("research_answer") or results.get("rag_answer") or ""
        recorder.end_run(run4, outputs={"final_answer": final[:200]})
        results["final_answer"] = final
    except Exception as e:
        recorder.end_run(run4, error=str(e))
        results["final_answer"] = ""

    return results


# ===========================================================================
# Step 3：CLI 入口
# ===========================================================================
def run_demo(question: str, offline: bool = False) -> None:
    """完整演示：串联多个组件 + 全链路 trace。"""
    print("=" * 60)
    print("  🔍 Task B27 LangSmith 链路埋点 Demo")
    print("=" * 60)

    # 1. 加载配置
    env = _load_env()
    api_key = env.get("LANGSMITH_API_KEY") or os.environ.get("LANGSMITH_API_KEY")
    tracing_v2 = env.get("LANGSMITH_TRACING_V2", "false").lower()
    project = env.get("LANGSMITH_PROJECT", "agent-8w-study")

    print(f"\n  ⚙️  配置:")
    print(f"     LANGSMITH_TRACING_V2 = {tracing_v2}")
    print(f"     LANGSMITH_API_KEY    = {'*' * 8 + '...' if api_key else '(未设置)'}")
    print(f"     LANGSMITH_PROJECT    = {project}")
    print(f"     offline              = {offline or not bool(api_key)}")

    # 2. 创建 recorder
    recorder = TraceRecorder(
        api_key=api_key if (tracing_v2 == "true" and api_key) else None,
        project=project,
        offline=offline or not api_key,
    )

    # 3. 根 run → 完整 pipeline
    print(f"\n  🧑 Question: {question}")
    print(f"  🚀 启动完整 pipeline（4 个子 run）...")

    root_run_id = recorder.start_root(question)
    success = True
    try:
        results = run_full_pipeline(question, recorder)
    except Exception as e:
        success = False
        results = {"final_answer": f"[pipeline 异常: {e}]"}

    recorder.end_root(root_run_id, results.get("final_answer", ""), success)

    # 4. 汇总
    print(f"\n  📝 Final Answer:")
    print(f"     {results.get('final_answer', '')[:300]}")

    recorder.summary()

    # 5. 离线模式 dump
    if recorder.offline:
        recorder.dump_local()

    print("\n" + "=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="LangSmith Trace Demo")
    parser.add_argument("--query", default="retrieval augmented generation 是什么？",
                        help="测试问题")
    parser.add_argument("--offline", action="store_true",
                        help="强制离线模式（不推 LangSmith 云端）")
    args = parser.parse_args()

    run_demo(args.query, args.offline)
