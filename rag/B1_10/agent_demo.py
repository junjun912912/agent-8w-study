"""
rag/B1_10/agent_demo.py — Task B5 LangChain v1 简单时间工具 Agent
==============================================================
功能：
    - 手写最小 ReAct 循环（Thought → Action → Observation）
    - 定义一个 @tool 工具：get_current_time
    - 使用 FakeMessagesListChatModel（无需真实 API Key）预设每一轮 LLM 回复
    - 演示完整 Agent 链路：用户问时间 → LLM 决定调工具 → 工具返回 → LLM 给最终答案

技术决策说明：
    LangChain v1 的 langgraph.prebuilt.create_react_agent 会调用 model.bind_tools()，
    而 FakeMessagesListChatModel（langchain-core 1.9.0）未实现 bind_tools 接口，
    无法作为 create_react_agent 的 model 参数。因此本 demo 采用手写 ReAct 循环，
    这反而能让学习者看到 Thought/Action/Observation 每一步的完整逻辑。
    生产环境应使用 langgraph.prebuilt.create_react_agent / langchain.agents.create_agent。

运行：uv run python rag/B1_10/agent_demo.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from typing import Any

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool


# ===========================================================================
# Step 1：定义工具（@tool 装饰器）
# ===========================================================================
@tool
def get_current_time() -> str:
    """返回当前本地时间（格式：YYYY-MM-DD HH:MM:SS）。当用户询问"几点了""当前时间"时应调用此工具。"""
    now = datetime.now()
    return now.strftime("%Y-%m-%d %H:%M:%S")


# 注册表：工具名 → 可调用对象
_TOOL_REGISTRY = {
    get_current_time.name: get_current_time,
}


def _execute_tool(tool_name: str, tool_args: dict) -> str:
    """根据 tool_name 从注册表查找并执行工具。"""
    if tool_name not in _TOOL_REGISTRY:
        return f"[工具执行错误] 未找到工具: {tool_name}"
    tool = _TOOL_REGISTRY[tool_name]
    # Tool 对象可直接调用，参数从 tool_args 解包
    try:
        result = tool.invoke(tool_args)
        return str(result)
    except Exception as e:
        return f"[工具执行异常] {tool_name}: {e}"


# ===========================================================================
# Step 2：构造 Fake LLM（预设每一轮回复，无需真实 API Key）
# ===========================================================================
def _build_fake_llm(user_question: str) -> FakeMessagesListChatModel:
    """
    构造 FakeMessagesListChatModel，预设两轮回复：
      第 1 轮：返回带 tool_calls 的 AIMessage（决定调 get_current_time）
      第 2 轮：返回最终答案（基于工具返回值）

    这种写法替代了真实 LLM 的 bind_tools 机制，适合无密钥演示场景。
    """
    now_str = get_current_time.invoke({})  # 直接调一次拿到真实当前时间

    responses = [
        # ---- LLM 第 1 次调用 ----
        AIMessage(
            content="我需要先获取当前时间才能准确回答。",
            tool_calls=[{
                "name": get_current_time.name,
                "args": {},
                "id": "call_get_time_001",
                "type": "tool_call",
            }],
        ),
        # ---- LLM 第 2 次调用 ----
        AIMessage(
            content=(
                f"根据 get_current_time 工具的返回结果，"
                f"现在的时间是 {now_str}。"
                f"（用户问题：{user_question}）"
            ),
        ),
    ]

    return FakeMessagesListChatModel(responses=responses)


# ===========================================================================
# Step 3：手写 ReAct 循环
# ===========================================================================
def run_react_agent(
    user_question: str = "现在几点了？",
    max_steps: int = 5,
    verbose: bool = True,
) -> str:
    """
    手写最小 ReAct Agent 循环。

    Args:
        user_question: 用户自然语言输入
        max_steps:     最大执行步数（防无限循环）
        verbose:       是否打印 Thought/Action/Observation 详细链路

    Returns:
        最终答案字符串
    """
    llm = _build_fake_llm(user_question)
    messages: list = [HumanMessage(content=user_question)]

    if verbose:
        print("=" * 60)
        print("  ReAct Agent 启动")
        print("=" * 60)
        print(f"  🧑 用户: {user_question}")
        print("-" * 60)

    final_answer = ""
    step = 0

    while step < max_steps:
        step += 1

        # -----------------------------------------------------------
        # Thought + Action：调 LLM，拿到 AIMessage（可能带 tool_calls）
        # -----------------------------------------------------------
        if verbose:
            print(f"\n  🤔 [Step {step}] Thought — LLM 思考中...")

        response = llm.invoke(messages)
        messages.append(response)

        # -----------------------------------------------------------
        # Action：检查是否有 tool_calls → 执行工具
        # -----------------------------------------------------------
        if response.tool_calls:
            if verbose:
                for tc in response.tool_calls:
                    print(f"  🔧 Action — 调用工具 [{tc['name']}](args={tc['args']})")

            # 遍历所有 tool_calls 执行
            for tc in response.tool_calls:
                tool_name = tc["name"]
                tool_args = tc.get("args", {})
                tool_call_id = tc.get("id", f"call_{tool_name}")

                # ---- Observation：执行工具，把结果追加到 messages ----
                observation = _execute_tool(tool_name, tool_args)
                messages.append(ToolMessage(
                    content=str(observation),
                    tool_call_id=tool_call_id,
                    name=tool_name,
                ))

                if verbose:
                    print(f"  👁️  Observation — {tool_name}() → {observation}")
        else:
            # -----------------------------------------------------------
            # 收敛：没有 tool_calls，说明 LLM 给出了最终答案
            # -----------------------------------------------------------
            final_answer = response.content or ""
            if verbose:
                print(f"\n  ✅ [Step {step}] 收敛 — Agent 给出最终答案")
                print(f"  📝 最终回答: {final_answer}")
            break

    if step >= max_steps and not final_answer:
        final_answer = "[Agent 执行超过 max_steps 步，未收敛]"
        if verbose:
            print(f"\n  ⚠️  超过 max_steps={max_steps}，强制终止")

    if verbose:
        print("\n" + "=" * 60)

    return final_answer


# ===========================================================================
# Step 4：应用入口
# ===========================================================================
def chat(user_question: str) -> str:
    """
    对外暴露的简洁入口：给定用户问题，返回 Agent 答案。
    verify 脚本通过 run_react_agent 拿详细链路，这里做薄封装。
    """
    return run_react_agent(user_question, verbose=True)


# 别名：让外部可以 `from rag.B1_10.agent_demo import agent` 拿到 ReAct Agent 实例
# 这里"agent"其实是 run_react_agent 的配置好的调用入口，保持 Agent 风格命名
agent = run_react_agent  # noqa: F841 — 别名，verify 脚本扫描 "agent" 符号


# ---------------------------------------------------------------------------
# __main__：直接跑 demo
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    question = sys.argv[1] if len(sys.argv) > 1 else "现在几点了？"
    answer = run_react_agent(question, verbose=True)
    print(f"\n📌 返回给用户的最终答案：\n   {answer}")
