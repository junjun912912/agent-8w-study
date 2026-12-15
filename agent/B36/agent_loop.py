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

import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Annotated

from loguru import logger
from typing_extensions import TypedDict
from langgraph.graph import StateGraph, END

ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# B34 复用（存量保留原则）
from business.customer_service.B34.app.database import KnowledgeDB  # noqa: E402
from business.customer_service.B34.app.rag_fallback import RAGFallback  # noqa: E402

# B37 新增：dispatch 单例 + 注册表（七字段 schema）
from core.dispatch import dispatch  # noqa: E402
from agent.B37.tools import register_all_tools  # noqa: E402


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

    def __init__(self) -> None:
        # B37：注册 4 个工具 + 七字段 schema（dispatch 单例）
        register_all_tools()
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

        return sg.compile()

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
        logger.info(f"✅ [final] converged={converged} answer={answer[:60]}")
        return {"answer": answer, "converged": converged, "steps": steps}

    # ---- invoke 入口 ----
    def invoke(self, query: str, *, max_steps: int = 5, verbose: bool = False) -> Dict[str, Any]:
        """外部调用（API 层 / verify 用）。

        Args:
            query: 用户问题
            max_steps: 步数上限（收敛判据 ②）
            verbose: 是否打印链路

        Returns:
            dict: {answer, steps, tools_used, converged}
        """
        state: AgentState = {
            "query": query,
            "max_steps": max_steps,
            "steps": [],
            "tools_used": [],
            "step_count": 0,
        }

        if verbose:
            print(f"\n{'='*60}")
            print(f"  🤖 B36 LangGraph Agent Loop 启动")
            print(f"{'='*60}")
            print(f"  🧑 用户: {query}")

        start = time.perf_counter()
        final_state = self.graph.invoke(state)
        latency_ms = (time.perf_counter() - start) * 1000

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
        }
        return result
