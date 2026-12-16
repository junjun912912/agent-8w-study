"""
agent/B17_22/react_demo.py — Task B17 ReAct 基础 Agent + 自定义工具
================================================================
功能：
    - 4 个自定义工具（时间 / 计算器 / 天气 mock / 搜索 mock）
    - Fake LLM 预设 Thought→Action→Final 序列
    - ReAct 手写 while 循环（完整链路可视化）
    - 返回 dict：{answer, steps, tools_used}

设计说明：
    - 复用 B5 rag/B1_10/agent_demo.py 的 ReAct 框架
    - 但升级：更多工具 + preset Thought 模式匹配 + 完整链路
    - B17 验收项：
        1. 自动调用工具 ✅（按工具触发条件自动选择）
        2. 完整 Thought 链路 ✅（CLI 打印 Thought→Action→Observation）

运行：uv run python agent/B17_22/react_demo.py --query "计算 15 * 7 + 23"
"""

from __future__ import annotations

import argparse
import re
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional


# ===========================================================================
# Step 1：自定义工具（4 个）
# ===========================================================================
def get_current_time() -> str:
    """获取当前本地时间。

    Returns:
        str — "YYYY-MM-DD HH:MM:SS"
    """
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def calculate(expression: str) -> str:
    """计算数学表达式。支持 + - * / 及括号。

    安全限制：只允许数字、运算符、括号、空格。

    Args:
        expression: 如 "15 * 7 + 23"

    Returns:
        str — "15 * 7 + 23 = 128" 或错误信息
    """
    # 安全过滤
    if not re.match(r'^[\d+\-*/().\s]+$', expression):
        return f"错误: 表达式包含非法字符 '{expression}'"
    try:
        result = eval(expression, {"__builtins__": {}}, {})
        return f"{expression} = {result}"
    except Exception as e:
        return f"计算错误: {e}"


def get_weather(city: str) -> str:
    """获取指定城市天气（mock 数据）。

    Args:
        city: 城市名（如 "北京" / "Shanghai"）

    Returns:
        str — 模拟天气数据（温度 / 天气 / 湿度）
    """
    mock_data = {
        "北京": "北京: 晴, 5°C ~ 12°C, 湿度 35%, 北风 2 级",
        "上海": "上海: 多云, 8°C ~ 14°C, 湿度 60%, 东风 1 级",
        "广州": "广州: 小雨, 15°C ~ 22°C, 湿度 85%, 南风 3 级",
        "深圳": "深圳: 阴, 16°C ~ 21°C, 湿度 78%, 东南风 2 级",
        "成都": "成都: 多云, 6°C ~ 13°C, 湿度 70%, 无持续风向",
    }
    return mock_data.get(city,
                         f"{city}: 晴, 10°C ~ 18°C, 湿度 50% (mock 数据)")


def search_knowledge(query: str) -> str:
    """搜索知识库（mock 实现，返回预设条目）。

    Args:
        query: 搜索关键词

    Returns:
        str — 命中的知识库条目
    """
    mock_knowledge = {
        "python": "Python 是由 Guido van Rossum 开发的高级解释型编程语言，1991 年首次发布。",
        "rag": "RAG (Retrieval-Augmented Generation) 是检索增强生成技术，结合向量检索与 LLM。",
        "react": "ReAct 是 Reasoning + Acting 的缩写，让 Agent 在 Thought→Action→Observation 循环中推理。",
        "agent": "Agent 是能自主规划、调用工具、执行任务的智能体。核心组件包括 LLM、工具、记忆。",
        "langchain": "LangChain 是构建 LLM 应用的框架，支持链、Agent、工具、记忆等组件。",
    }
    q = query.lower()
    for key, value in mock_knowledge.items():
        if key in q:
            return f"知识库命中 [{key}]: {value}"
    return f"知识库未找到关于 '{query}' 的条目。"


# ===========================================================================
# Step 2：工具注册表（统一管理）
# ===========================================================================
class Tool:
    """工具封装：名称 + 函数 + 触发关键词（用于 Fake LLM 匹配）。"""

    def __init__(self, name: str, func: Callable, keywords: List[str], description: str):
        self.name = name
        self.func = func
        self.keywords = [k.lower() for k in keywords]
        self.description = description

    def matches(self, query: str) -> bool:
        """判断 query 是否触发此工具（关键词命中）。"""
        q = query.lower()
        return any(k in q for k in self.keywords)


_TOOLS: List[Tool] = [
    Tool("get_current_time", get_current_time,
         keywords=["几点", "时间", "日期", "现在", "time", "what time", "current time"],
         description="获取当前时间"),
    Tool("calculate", calculate,
         keywords=["计算", "等于", "算一下", "plus", "minus", "multiply", "divide",
                   "+", "-", "*", "/", "=", "calc"],
         description="计算数学表达式"),
    Tool("get_weather", get_weather,
         keywords=["天气", "温度", "下雨", "下雪", "weather", "forecast"],
         description="查询城市天气"),
    Tool("search_knowledge", search_knowledge,
         keywords=["python", "rag", "react", "agent", "langchain", "什么是", "介绍",
                   "解释", "explain", "what is"],
         description="搜索知识库"),
]


# ===========================================================================
# Step 3：Fake LLM（预设 Thought + Action + Final）
# ===========================================================================
class FakeReActLLM:
    """为 ReAct Agent 预设 Thought→Action→Final 序列。

    匹配策略：根据 query 关键词命中工具 → 生成对应 Thought 和 tool_call。
    """

    def generate_thought(self, step: int, query: str, available_tools: List[Tool],
                         observations: List[str]) -> str:
        """生成当前 step 的 Thought。"""
        obs_summary = observations[-1] if observations else "（无）"

        # 命中工具 → Thought 决定调用
        for tool in available_tools:
            if tool.matches(query):
                return (
                    f"我需要先调用工具 [{tool.name}] 来获取信息。"
                    f"工具描述: {tool.description}。"
                    f"之前的 Observation: {obs_summary[:60]}..."
                )

        # 不匹配任何工具 → 直接给最终答案
        return f"现有信息已足够回答。之前的 Observation: {obs_summary[:60]}... 现在给出最终答案。"

    def decide_action(self, step: int, query: str, available_tools: List[Tool],
                      observations: Optional[List[str]] = None) -> Optional[Dict]:
        """决定 Action（调用哪个工具 + 参数）。返回 None 表示收敛。

        收敛条件：已有 observation 后，不再重复调用同一工具。
        """
        observations = observations or []

        # 第一轮（无 observation）→ 匹配工具
        if not observations:
            for tool in available_tools:
                if tool.matches(query):
                    # 根据工具类型决定参数
                    if tool.name == "calculate":
                        expr = self._extract_expression(query)
                        return {"tool": tool.name, "args": [expr or "0"]}
                    elif tool.name == "get_weather":
                        city = self._extract_city(query)
                        return {"tool": tool.name, "args": [city or "北京"]}
                    elif tool.name == "search_knowledge":
                        keyword = self._extract_search_keyword(query)
                        return {"tool": tool.name, "args": [keyword or query]}
                    else:
                        return {"tool": tool.name, "args": []}

        # 后续轮：已有 observation → 直接收敛（不重复调用）
        return None

    def generate_final_answer(self, query: str, observations: List[str]) -> str:
        """生成最终答案（基于所有 Observation）。"""
        if not observations:
            return f"我无法回答你的问题。"

        # 拼接所有 observation
        last_obs = observations[-1]

        # 根据 query 内容生成自然语言回答
        if "几点" in query or "time" in query.lower():
            return f"现在是 {last_obs}。"
        elif any(op in query for op in ["计算", "等于", "+", "-", "*", "/"]):
            return f"计算结果: {last_obs}"
        elif any(c in query for c in ["天气", "温度"]):
            return f"天气信息: {last_obs}"
        else:
            return f"关于“{query}”的问题，{last_obs}"

    # --------------------------------------------------------------
    # 参数提取辅助
    # --------------------------------------------------------------
    @staticmethod
    def _extract_expression(query: str) -> Optional[str]:
        """从 query 提取数学表达式。"""
        # 匹配数字 + 运算符 + 括号
        m = re.search(r'[-\d+\-*/().\s]+', query)
        if m:
            return m.group(0).strip()
        return None

    @staticmethod
    def _extract_city(query: str) -> Optional[str]:
        """从 query 提取城市名。"""
        cities = ["北京", "上海", "广州", "深圳", "成都", "北京", "Shanghai", "Beijing"]
        for c in cities:
            if c.lower() in query.lower():
                return c
        return None

    @staticmethod
    def _extract_search_keyword(query: str) -> str:
        """从 query 提取搜索关键词。"""
        for kw in ["python", "rag", "react", "agent", "langchain"]:
            if kw in query.lower():
                return kw
        return query


# ===========================================================================
# Step 4：ReAct 主循环
# ===========================================================================
def run_react_agent(query: str, max_steps: int = 5, verbose: bool = True) -> Dict[str, Any]:
    """ReAct Agent 完整执行链路。

    Thought → Action → Observation → Thought → ... → Final Answer

    Args:
        query:    用户问题
        max_steps: 最大迭代步数
        verbose:   是否打印链路

    Returns:
        dict: {
            "answer": str,             # 最终回答
            "steps": list[dict],       # Thought/Action/Observation 每步
            "tools_used": list[str],   # 调用过的工具名
            "converged": bool,         # 是否正常收敛
        }
    """
    llm = FakeReActLLM()
    tools = _TOOLS

    messages = []          # 历史（Thought + Observation）
    observations: List[str] = []
    steps: List[Dict] = []
    tools_used: List[str] = []
    converged = False
    final_answer = ""

    if verbose:
        print("=" * 60)
        print("  🤖 Task B17 ReAct Agent 启动")
        print("=" * 60)
        print(f"  🧑 用户: {query}")

    # ===== ReAct 循环 =====
    step = 0
    while step < max_steps:
        step += 1

        # --- Thought ---
        thought = llm.generate_thought(step, query, tools, observations)

        if verbose:
            print(f"\n  🤔 [Step {step}] Thought — LLM 思考中...")
            print(f"     {thought}")

        steps.append({"step": step, "type": "thought", "content": thought})

        # --- Action ---
        action = llm.decide_action(step, query, tools, observations)

        if action is None:
            # 收敛：给最终答案
            converged = True
            break

        tool_name = action["tool"]
        tool_args = action["args"]

        # 找工具实例
        tool_func = next((t.func for t in tools if t.name == tool_name), None)

        if verbose:
            print(f"  🔧 Action — 调用工具 [{tool_name}](args={tool_args})")

        steps.append({
            "step": step, "type": "action",
            "tool": tool_name, "args": tool_args,
        })
        tools_used.append(tool_name)

        # --- Observation ---
        try:
            observation = tool_func(*tool_args) if tool_func else "工具未找到"
        except Exception as e:
            observation = f"工具执行错误: {e}"

        observations.append(observation)

        if verbose:
            print(f"  👁️  Observation — {tool_name}() → {observation[:120]}")

        steps.append({"step": step, "type": "observation", "content": observation})

    # ===== Final Answer =====
    if converged or observations:
        final_answer = llm.generate_final_answer(query, observations)
    else:
        final_answer = "ReAct Agent 未能在 max_steps 内收敛。"

    if verbose:
        print(f"\n  ✅ [Step {step}] 收敛 — Agent 给出最终答案")
        print(f"  📝 最终回答: {final_answer}")
        print(f"  🛠️  调用过的工具: {tools_used}")
        print("\n" + "=" * 60)

    return {
        "answer": final_answer,
        "steps": steps,
        "tools_used": tools_used,
        "converged": converged,
    }


# 别名
react_agent = run_react_agent


# ===========================================================================
# Step 5：CLI 入口
# ===========================================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ReAct Agent Demo")
    parser.add_argument("--query", default="现在几点了？",
                        help="用户问题")
    parser.add_argument("--max-steps", type=int, default=5, help="最大步数")
    args = parser.parse_args()

    run_react_agent(args.query, args.max_steps)
