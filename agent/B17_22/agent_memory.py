"""
agent/B17_22/agent_memory.py — Task B20 LangGraph Thread 隔离 + 重启恢复
===================================================================
核心能力：
    1. 不同 thread_id → 记忆完全隔离
    2. SqliteSaver 持久化 → 进程重启后依然可恢复会话

架构（经验 1473541 LangGraph Checkpointer 最佳实践）：
    StateGraph(messages=[HumanMessage, AIMessage, ...])
        ├─ node: chat_node（Fake LLM 生成 AIMessage）
        └─ edge: chat_node → END
    Checkpointer: SqliteSaver.from_conn_string(db_path)
    Thread 隔离: config={"configurable": {"thread_id": "xxx"}}

设计说明：
    - 复用 Week03 B17 的 Fake LLM 关键词匹配逻辑
    - 但加上 messages 历史感知（真正的多轮对话）
    - 验收路径：
        Thread A: "我叫张三" → "我刚才说叫什么？" → 应答"张三"
        Thread B: 同问 → 应答"不知道"（隔离）
        重启 Thread A → 依然答"张三"（恢复）
运行：uv run python agent/B17_22/agent_memory.py --thread-id t1 --message "我叫李四"
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Annotated, Any, Dict, List, Optional, Union
from contextlib import contextmanager

from langgraph.graph import StateGraph, END, START, add_messages
from langgraph.checkpoint.sqlite import SqliteSaver
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage
from typing_extensions import TypedDict


# ===========================================================================
# Step 1：State 定义（带 reducer — 追加而非覆盖）
# ===========================================================================
class ChatState(TypedDict, total=False):
    """LangGraph State。messages 用 add_messages reducer → invoke 时追加到现有历史。"""
    messages: Annotated[list[BaseMessage], add_messages]


# ===========================================================================
# Step 2：Fake LLM（带多轮对话感知）
# ===========================================================================
class FakeMemoryLLM:
    """有状态 Fake LLM：根据 messages 历史 + 当前 query 生成回应。"""

    def generate(self, messages: List[BaseMessage]) -> str:
        """基于完整对话历史生成回应。messages 是 LangChain BaseMessage 列表。"""
        # 转成统一格式方便处理
        human_texts = [m.content for m in messages if isinstance(m, HumanMessage)]
        ai_texts = [m.content for m in messages if isinstance(m, AIMessage)]

        if not human_texts:
            return "你好！"

        last_q = human_texts[-1]

        # ---- 记忆感知：查历史里有没有人名 ----
        name = self._extract_name_from_history(human_texts)

        # 1. 问名字相关
        if any(kw in last_q for kw in ["我叫什么", "我刚才说", "我之前说", "我名字", "叫什么"]):
            if name:
                return f"你之前告诉我，你叫{name}。"
            return "我不记得你之前说过名字哦。你可以再告诉我一次。"

        # 2. 新告诉名字
        m = re.search(r'我叫(.+?)[。！？\s]|我的名字是(.+?)[。！？\s]', last_q)
        if m:
            n = m.group(1) or m.group(2)
            return f"好的，我记住了！你叫{n}。"

        # 3. 时间
        if any(kw in last_q for kw in ["几点", "时间", "现在"]):
            from datetime import datetime
            return f"现在是 {datetime.now().strftime('%H:%M:%S')}。"

        # 4. 天气
        if "天气" in last_q:
            return "北京今天晴，12°C。"

        # 5. 数学
        if any(op in last_q for op in ["+", "-", "*", "/", "计算", "等于"]):
            return "这是一个数学问题，你可以用 calculator 工具。"

        # 6. Fallback
        return f"收到！你说：{last_q[:30]}"

    # --------------------------------------------------------------
    @staticmethod
    def _extract_name_from_history(human_texts: List[str]) -> Optional[str]:
        """从历史 human messages 里提取名字。

        修复：
        1. 正则加 $ 匹配字符串结尾（"我叫张三" 末尾无标点）
        2. 过滤伪名字：太短 / 含问句关键词
        """
        fake_names = {"什么", "你", "我", "他", "她", "它", "谁", "名字", "什么人"}
        for text in human_texts:
            # 同时匹配有标点 / 无标点（字符串结尾）两种情况
            match = re.search(r'我叫(.+?)(?=[。！？\s]|$)|我的名字是(.+?)(?=[。！？\s]|$)', text)
            if match:
                name = (match.group(1) or match.group(2)).strip()
                # 过滤伪名字 + 太长的（名字一般 2-4 字）
                if name and len(name) >= 2 and name not in fake_names and len(name) <= 10:
                    return name
        return None


# ===========================================================================
# Step 3：LangGraph 构建
# ===========================================================================
_llm = FakeMemoryLLM()


def chat_node(state: ChatState) -> ChatState:
    """LangGraph Node：接收 messages → 生成 AI 回应 → 返回 AIMessage（add_messages reducer 会追加）。"""
    messages: List[BaseMessage] = state.get("messages", [])
    response_text = _llm.generate(messages)
    # 返回 AIMessage — add_messages reducer 自动追加到 state
    return {"messages": [AIMessage(content=response_text)]}


def _build_graph(checkpointer: Any):
    """构建 StateGraph。"""
    graph = StateGraph(ChatState)
    graph.add_node("chat", chat_node)
    graph.add_edge(START, "chat")
    graph.add_edge("chat", END)
    return graph.compile(checkpointer=checkpointer)


# ===========================================================================
# Step 4：持久化 Agent（SqliteSaver）
# ===========================================================================
@contextmanager
def _sqlite_saver(db_path: str):
    """SqliteSaver 上下文管理器（必须用 with）。"""
    with SqliteSaver.from_conn_string(db_path) as saver:
        yield saver


class MemoryAgent:
    """带持久化记忆的 Agent 主类。"""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._saver_ctx = _sqlite_saver(db_path)
        self._saver = self._saver_ctx.__enter__()
        self.graph = _build_graph(self._saver)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self._saver_ctx.__exit__(exc_type, exc_val, exc_tb)
        return False

    # --------------------------------------------------------------
    def chat(self, message: str, thread_id: str = "default") -> str:
        """发一条消息 → 返回 AI 回应。thread_id 不同 → 记忆隔离。

        Args:
            message:  用户输入
            thread_id: 线程 ID（不同 thread_id 记忆完全隔离）

        Returns:
            str — AI 最新回应文本
        """
        config = {"configurable": {"thread_id": thread_id}}

        # add_messages reducer 会把 HumanMessage 追加到已有 state
        result = self.graph.invoke(
            {"messages": [HumanMessage(content=message)]},
            config=config,
        )

        # 取最后一条 ai message（BaseMessage 格式）
        msgs: List[BaseMessage] = result.get("messages", [])
        for m in reversed(msgs):
            if isinstance(m, AIMessage):
                return m.content

        return "(无回应)"

    def get_history(self, thread_id: str = "default") -> List[Dict[str, str]]:
        """读取某 thread 的完整对话历史（转为 dict 方便调试）。"""
        config = {"configurable": {"thread_id": thread_id}}
        try:
            state = self.graph.get_state(config)
            msgs: List[BaseMessage] = state.values.get("messages", [])
            return [
                {
                    "role": "human" if isinstance(m, HumanMessage) else "ai",
                    "content": m.content,
                }
                for m in msgs
            ]
        except Exception:
            return []

    def close(self) -> None:
        """关闭持久化连接。"""
        try:
            self._saver_ctx.__exit__(None, None, None)
        except Exception:
            pass


def new_persistent_agent(db_path: str) -> MemoryAgent:
    """工厂函数：创建一个持久化 Agent。"""
    return MemoryAgent(db_path)


# ===========================================================================
# Step 5：内存版（MemorySaver）— 对比 / 测试快速用
# ===========================================================================
def new_memory_agent() -> MemoryAgent:
    """创建内存版 Agent（进程退出就没了，用于单元测试）。"""
    from langgraph.checkpoint.memory import MemorySaver

    class _InMemoryAgent(MemoryAgent):
        def __init__(self):
            self._saver = MemorySaver()
            self.graph = _build_graph(self._saver)

        def close(self):
            pass

    return _InMemoryAgent()


# ===========================================================================
# Step 6：CLI 入口
# ===========================================================================
def run_demo(db_path: str, thread_id: str, message: str) -> None:
    """完整演示：多线程隔离 + 重启恢复。"""
    print("=" * 60)
    print("  🧠 Task B20 LangGraph Thread Isolation Demo")
    print("=" * 60)

    agent = MemoryAgent(db_path)

    print(f"\n  🗄️  SQLite DB: {db_path}")
    print(f"  🧵 Thread ID: {thread_id}")
    print(f"  🧑 Message: {message}")

    response = agent.chat(message, thread_id=thread_id)
    print(f"  🤖 AI: {response}")

    # 打印历史
    history = agent.get_history(thread_id)
    print(f"\n  📜 History ({len(history)} turns):")
    for m in history:
        role = "🧑" if m.get("role") == "human" else "🤖"
        print(f"     {role} {m.get('content', '')[:60]}")

    agent.close()
    print("\n" + "=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="LangGraph Memory Agent Demo")
    parser.add_argument("--db", default=str(Path(__file__).resolve().parent / "_memory.sqlite"),
                        help="SQLite DB 路径（持久化）")
    parser.add_argument("--thread-id", default="default", help="Thread ID（隔离键）")
    parser.add_argument("--message", default="我叫张三", help="用户消息")
    args = parser.parse_args()

    run_demo(args.db, args.thread_id, args.message)
