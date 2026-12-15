"""
agent/B36/agent_loop.py — LangGraph Agent Loop 闭环升级
=======================================================
简历锚点 v2："Agent loop 与工具注册：意图识别 → 路由决策 → 工具执行 → 观察回写 → 判断是否继续"
02_spec.md §8.4：收敛判据至少覆盖一类（正常终态收敛 OR max_steps 截断）

架构：
  StateGraph(TypedDict) 闭环
    intent_analyze → route → tool_exec → observation
      → should_continue(条件边) → final(END) / intent_analyze(回环)

Fake LLM：关键词匹配做 intent 识别（无外部 API Key 依赖，双模降级）
B34 复用：database.KnowledgeDB + rag_fallback.RAGFallback 直接 import，不改 service.py
收敛判据：max_steps 强制截断（02_spec.md §8.4 降级要求至少覆盖一类）
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from loguru import logger
from typing_extensions import TypedDict
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.sqlite import SqliteSaver  # B39

ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# B34 复用（存量保留原则）
from business.customer_service.B34.app.database import KnowledgeDB  # noqa: E402
from business.customer_service.B34.app.rag_fallback import RAGFallback  # noqa: E402

# B37 新增：dispatch 单例 + 注册表（七字段 schema）
from core.dispatch import dispatch  # noqa: E402
from agent.B37.tools import register_all_tools  # noqa: E402

# B38/B39 新增：上下文裁剪 + 会话持久化
from core.context_builder import ContextBuilder  # noqa: E402

# B45 新增：Trace 埋点
from core.trace_logger import TraceLogger  # noqa: E402


# ===========================================================================
# Step 1：State 定义（完整闭环字段）
# ===========================================================================
class AgentState(TypedDict, total=False):
    """LangGraph State — intent → route → tool → observation → should_continue → final。"""
    query: str                                    # 用户原始问题
    intent: str                                   # Fake LLM 识别的 intent
    route: str                                    # dispatch 路由到哪个工具
    tool_result: Optional[Dict[str, Any]]         # 工具执行结果
    observation: str                              # 工具输出（给 LLM 看的摘要）
    should_continue: str                          # "continue" | "final"
    answer: str                                   # 最终答案
    converged: bool                               # True=正常收敛，False=max_steps 截断
    steps: List[Dict[str, Any]]                   # Thought/Action/Observation 完整链路
    tools_used: List[str]                         # 调用过的工具
    step_count: int                               # 当前步数
    max_steps: int                                # 步数上限
    # B39 新增
    history: List[Dict[str, str]]                 # [{role: "user"/"ai", content: "..."}]
    context_segments: List[Dict[str, Any]]        # B38 context_builder 输出的五段
    rag_contexts: List[str]                       # RAG 检索片段（B38 组装用）


# ===========================================================================
# Step 2：Fake LLM — intent 识别（关键词匹配）
# ===========================================================================
_INTENT_TRIGGERS: Dict[str, List[str]] = {
    "product_info": ["Pro", "Lite", "扫地机器人", "机器人", "价格", "多少钱", "规格", "参数"],
    "exact_faq": ["保修", "退换", "售后", "客服电话", "退货", "退款"],
    "keyword_faq": ["怎么用", "如何", "使用", "操作"],
    "rag_retrieve": ["介绍", "什么是", "推荐", "选购", "对比"],
}


def _identify_intent(query: str) -> str:
    """Fake LLM intent 识别（关键词匹配 → 不依赖外部 API）。"""
    for intent, triggers in _INTENT_TRIGGERS.items():
        if any(t.lower() in query.lower() for t in triggers):
            return intent
    return "rag_retrieve"  # 兜底走 RAG


# ===========================================================================
# Step 3：工具 handler（复用 B34 DB/RAG 逻辑）
# ===========================================================================
class _ToolHandlers:
    """B34 业务逻辑抽成工具（不改 service.py，复用底层 DB/RAG）。"""

    def __init__(self) -> None:
        self.db = KnowledgeDB()
        self.rag = RAGFallback()

    def product_info(self, query: str) -> Dict[str, Any]:
        """查产品规格/价格（复用 service._try_product_info 逻辑）。"""
        for hint in ["Pro", "Lite", "扫地机器人", "机器人"]:
            infos = self.db.lookup_product(hint)
            if infos:
                parts = [f"【{p['product']}】{p['attribute']}：{p['value']}"
                         for p in infos[:5]]
                return {"answer": "；".join(parts), "source": "product",
                        "grounded": True, "raw": infos}
        return {"answer": None, "source": "empty", "grounded": False}

    def exact_faq(self, query: str) -> Dict[str, Any]:
        """FAQ 精确匹配（复用 service.db.lookup_exact）。"""
        exact = self.db.lookup_exact(query)
        if exact:
            return {"answer": exact["answer"], "source": "exact",
                    "grounded": True, "raw": exact}
        return {"answer": None, "source": "empty", "grounded": False}

    def keyword_faq(self, query: str) -> Dict[str, Any]:
        """FAQ 关键词模糊匹配（置信度 ≥4 才接受）。"""
        fuzzy = self.db.lookup_by_keywords(query, top_k=1)
        if fuzzy and fuzzy[0].get("match_score", 0) >= 4.0:
            return {"answer": fuzzy[0]["answer"], "source": "keyword",
                    "grounded": True, "raw": fuzzy[0]}
        return {"answer": None, "source": "empty", "grounded": False}

    def rag_retrieve(self, query: str) -> Dict[str, Any]:
        """RAG 兜底（复用 service.rag.answer）。"""
        r = self.rag.answer(query)
        if r.get("grounded") and r.get("answer"):
            return {"answer": r["answer"], "source": "rag",
                    "grounded": True, "contexts": r.get("contexts", [])}
        return {"answer": None, "source": "empty", "grounded": False}


# ===========================================================================
# Step 4：LangGraph 闭环节点
# ===========================================================================
class CustomerAgentLoop:
    """LangGraph StateGraph 闭环 Agent（简历锚点 v2 核心实现）。

    节点链路：
      intent_analyze → route → tool_exec → observation
        → should_continue(条件边) → final(END) / intent_analyze(回环)

    收敛判据（02_spec.md §8.4 降级：至少覆盖一类）：
      - max_steps 强制截断（默认 5 步）
    """

    def __init__(self, checkpointer_db: str = ":memory:",
                 trace_enabled: bool = False) -> None:
        """初始化 Agent Loop。

        Args:
            checkpointer_db: sqlite 路径（":memory:" = 降级内存，双模降级）
            trace_enabled: 是否启用 JSONL trace（B45：默认关闭，按需开启）
        """
        # B37：注册 4 个工具 + 七字段 schema（dispatch 单例）
        register_all_tools()
        # B38：上下文裁剪器
        self._cb = ContextBuilder()
        # B45：trace 开关 + 全局 trace_logger（invoke 时按 thread_id 创建实例）
        self._trace_enabled = trace_enabled
        self._tl: Optional[TraceLogger] = None
        # B39：SqliteSaver（with ... as 上下文管理器 → 拿到真实 saver）
        self._saver_ctx = SqliteSaver.from_conn_string(checkpointer_db)
        self._saver = self._saver_ctx.__enter__()
        self.graph = self._build_graph()

    # ---- Graph 构建 ----
    def _build_graph(self):
        sg = StateGraph(AgentState)
        sg.add_node("intent_analyze", self._node_intent_analyze)
        sg.add_node("route", self._node_route)
        sg.add_node("tool_exec", self._node_tool_exec)
        sg.add_node("observation", self._node_observation)
        sg.add_node("should_continue", self._node_should_continue)
        sg.add_node("final", self._node_final)

        # 主链：intent → route → tool → obs → should_continue
        sg.set_entry_point("intent_analyze")
        sg.add_edge("intent_analyze", "route")
        sg.add_edge("route", "tool_exec")
        sg.add_edge("tool_exec", "observation")
        sg.add_edge("observation", "should_continue")

        # 条件边：should_continue → final(END) 或 → intent_analyze(回环)
        sg.add_conditional_edges(
            "should_continue",
            self._route_after_continue,
            {"final": "final", "continue": "intent_analyze"},
        )
        sg.add_edge("final", END)

        # B39：编译时注入 checkpointer（thread_id 隔离会话 + 重启恢复）
        return sg.compile(checkpointer=self._saver)

    def _route_after_continue(self, state: AgentState) -> str:
        return state.get("should_continue", "final")

    # ---- 节点实现 ----
    def _node_intent_analyze(self, state: AgentState) -> Dict[str, Any]:
        """Thought：Fake LLM 识别 intent → 记录 steps。"""
        query = state["query"]
        intent = _identify_intent(query)
        steps = list(state.get("steps", []))
        steps.append({
            "step": state.get("step_count", 0) + 1,
            "type": "thought",
            "content": f"我需要分析用户意图。query='{query[:50]}'，识别 intent='{intent}'",
        })
        logger.info(f"🤔 [intent_analyze] intent={intent} q='{query[:30]}'")
        self._trace(step=state.get("step_count", 0) + 1, tool="intent_analyze",
                    args={"query": query[:80]}, result={"intent": intent})
        return {"intent": intent, "steps": steps}

    def _node_route(self, state: AgentState) -> Dict[str, Any]:
        """Action：intent → route（通过 dispatch 注册表动态查，开闭原则）。"""
        query = state["query"]
        intent = state["intent"]

        # 动态匹配：先试 dispatch.match_intent（工具自声明的 intent_match 函数）
        tool_from_dispatch = dispatch.match_intent(query)
        # fallback：intent 名就是工具名
        tool_names = {t["name"] for t in dispatch.list_tools()}
        route = tool_from_dispatch or (intent if intent in tool_names else "rag_retrieve")

        steps = list(state.get("steps", []))
        steps.append({
            "step": state.get("step_count", 0) + 1,
            "type": "action",
            "tool": route,
            "args": {"query": query},
        })
        logger.info(f"🔧 [route] intent={intent} → tool={route} (dispatch match={tool_from_dispatch})")
        self._trace(step=state.get("step_count", 0) + 1, tool="route",
                    args={"intent": intent}, result={"route": route})
        return {"route": route, "steps": steps}

    def _node_tool_exec(self, state: AgentState) -> Dict[str, Any]:
        """Action 续：通过 dispatch 执行工具（B37：七字段 schema 统一入口）。"""
        route = state["route"]
        # B37：dispatch.dispatch → SafeReturn（含权限拦截 + cost guard + 错误包装）
        ret = dispatch.dispatch(route, {"query": state["query"]})
        if not ret.ok:
            # 工具不存在 / 权限拦截 / 执行异常 → 返回空结果，让 should_continue 判断
            tool_result = {"answer": None, "source": ret.error_type or "dispatch_error"}
        else:
            tool_result = ret.result or {"answer": None, "source": "empty"}
        tools_used = list(state.get("tools_used", []))
        tools_used.append(route)
        self._trace(step=state.get("step_count", 0) + 1, tool=route,
                    args={"query": state["query"][:80]},
                    result=tool_result,
                    latency_ms=getattr(ret, "latency_ms", 0),
                    permission_tier="auto_read",
                    error=ret.error if not ret.ok else None,
                    failure_type=ret.failure_type.value if ret.failure_type else None)
        return {"tool_result": tool_result, "tools_used": tools_used}

    def _node_observation(self, state: AgentState) -> Dict[str, Any]:
        """Observation：工具结果 → 给 LLM 看的摘要。"""
        tr = state.get("tool_result") or {}
        answer = tr.get("answer")
        source = tr.get("source", "unknown")
        if answer:
            obs = f"工具 {state['route']} 返回 [{source}]: {answer[:150]}"
        else:
            obs = f"工具 {state['route']} 未命中 [{source}]"
        steps = list(state.get("steps", []))
        steps.append({
            "step": state.get("step_count", 0) + 1,
            "type": "observation",
            "content": obs,
        })
        logger.info(f"👁️  [observation] {obs[:80]}")
        self._trace(step=state.get("step_count", 0) + 1, tool="observation",
                    args=None, result={"obs": obs[:100]})
        return {"observation": obs, "steps": steps,
                "step_count": state.get("step_count", 0) + 1}

    def _node_should_continue(self, state: AgentState) -> Dict[str, Any]:
        """收敛判断：① 有答案就 final ② max_steps 到了就 final ③ 否则 continue。"""
        tr = state.get("tool_result") or {}
        has_answer = bool(tr.get("answer"))
        at_max = state.get("step_count", 0) >= state.get("max_steps", 5)

        if at_max:
            should = "final"
            converged = False
        elif has_answer:
            should = "final"
            converged = True
        else:
            # 工具未命中 → 换一个工具再试（最多 max_steps 次）
            should = "continue"
            converged = False

        logger.info(f"🎯 [should_continue] should={should} converged={converged} "
                     f"steps={state.get('step_count', 0)}/{state.get('max_steps', 5)}")
        self._trace(step=state.get("step_count", 0), tool="should_continue",
                    args=None, result={"should": should, "converged": converged})
        return {"should_continue": should, "converged": converged}

    def _node_final(self, state: AgentState) -> Dict[str, Any]:
        """最终答案：从 tool_result 取，或给默认拒答。"""
        tr = state.get("tool_result") or {}
        answer = tr.get("answer") or (
            "抱歉，我暂时没有相关信息。您可以尝试换一种说法，或联系人工客服。"
        )
        converged = state.get("converged", False)
        steps = list(state.get("steps", []))
        steps.append({
            "step": state.get("step_count", 0),
            "type": "final",
            "content": f"Agent 收敛: converged={converged} answer={answer[:100]}",
        })
        # B39：追加 ai 回复到 history（让每轮 user + ai 完整）
        history = list(state.get("history", []))
        history.append({"role": "ai", "content": answer})
        logger.info(f"✅ [final] converged={converged} answer={answer[:60]}")
        self._trace(step=state.get("step_count", 0), tool="final",
                    args=None, result={"answer": answer[:100], "converged": converged})
        return {"answer": answer, "converged": converged, "steps": steps,
                "history": history}

    # ---- invoke 入口 ----
    def invoke(self, query: str, *, max_steps: int = 5,
               thread_id: str = "default", verbose: bool = False) -> Dict[str, Any]:
        """外部调用（API 层 / verify 用）。

        Args:
            query: 用户问题
            max_steps: 步数上限（收敛判据 ②）
            thread_id: 会话隔离 ID（同 sqlite 文件里不同 thread_id = 独立会话）
            verbose: 是否打印链路

        Returns:
            dict: {answer, steps, tools_used, converged, history, context_segments, latency_ms}
        """
        # B39：LangGraph checkpoint config（thread_id → 会话隔离）
        config = {"configurable": {"thread_id": thread_id}}

        # B45：每个 thread_id 一个 TraceLogger（独立 trace 文件）
        if self._trace_enabled:
            trace_dir = os.environ.get("TRACE_OUTPUT_DIR", str(ROOT / "outputs"))
            self._tl = TraceLogger(thread_id=thread_id, output_dir=Path(trace_dir))
        else:
            self._tl = None

        # B39：从 checkpointer 读已有 history（thread_id 隔离）
        history_before = self._load_history(thread_id)

        # B38：用 context_builder 组装五段上下文（history → memory 段）
        context_result = self._cb.build(
            system="你是智能客服助手，用简体中文回答",
            memory=[f"{h['role']}: {h['content']}" for h in history_before],
            rag_contexts=[],   # RAG 片段由 tool_exec 动态补充（B38/B39 集成点）
            tool_results=[],
            current_turn=query,
        )

        state: AgentState = {
            "query": query,
            "max_steps": max_steps,
            "steps": [],
            "tools_used": [],
            "step_count": 0,
            "history": history_before + [{"role": "user", "content": query}],
            "context_segments": context_result["segments"],
            "rag_contexts": [],
        }

        if verbose:
            print(f"\n{'='*60}")
            print(f"  🤖 B36 LangGraph Agent Loop (thread={thread_id})")
            print(f"{'='*60}")
            print(f"  🧑 用户: {query}")

        start = time.perf_counter()
        # B39：graph.invoke 传 config → SqliteSaver 自动持久化
        final_state = self.graph.invoke(state, config)
        latency_ms = (time.perf_counter() - start) * 1000

        # B39：history 累计（本轮 user + ai）
        final_history = self._load_history(thread_id)

        # verbose 模式打印完整 Thought→Action→Observation
        if verbose:
            for step in final_state.get("steps", []):
                stype = step.get("type", "?")
                snum = step.get("step", "?")
                content = step.get("content", "")
                if stype == "thought":
                    print(f"\n  🤔 [Step {snum}] Thought")
                    print(f"     {content}")
                elif stype == "action":
                    tool = step.get("tool", "?")
                    args = step.get("args", {})
                    print(f"  🔧 [Step {snum}] Action — 调用工具 [{tool}](args={args})")
                elif stype == "observation":
                    print(f"  👁️  [Step {snum}] Observation — {content[:100]}")
                elif stype == "final":
                    print(f"\n  ✅ Final — {content}")
            print(f"\n{'='*60}\n")

        result = {
            "answer": final_state.get("answer", ""),
            "steps": final_state.get("steps", []),
            "tools_used": final_state.get("tools_used", []),
            "converged": final_state.get("converged", False),
            "intent": final_state.get("intent", ""),
            "route": final_state.get("route", ""),
            "latency_ms": round(latency_ms, 2),
            "history": final_history,                       # B39
            "context_segments": context_result["segments"],  # B38
            "thread_id": thread_id,                         # B39
        }
        return result

    def _load_history(self, thread_id: str) -> List[Dict[str, str]]:
        """从 checkpointer 读已有 history（thread_id 隔离）。"""
        try:
            config = {"configurable": {"thread_id": thread_id}}
            state = self.graph.get_state(config).values
            h = state.get("history", [])
            return [{"role": x.get("role", "user"), "content": x.get("content", "")}
                    for x in h] if h else []
        except Exception:
            return []

    def _trace(self, *, step: int, tool: str, args=None, result=None,
               latency_ms: float = 0, tokens: int = 0,
               permission_tier: str = "auto_read", error=None,
               failure_type=None) -> None:
        """B45：一行写入 trace JSONL（trace_enabled=False 时跳过）。"""
        if self._tl is None:
            return
        try:
            self._tl.write(
                step=step, tool=tool, args=args, result=result,
                latency_ms=latency_ms, tokens=tokens,
                permission_tier=permission_tier, error=error,
                failure_type=failure_type,
            )
        except Exception as e:
            logger.warning(f"[trace] write failed: {e}")
