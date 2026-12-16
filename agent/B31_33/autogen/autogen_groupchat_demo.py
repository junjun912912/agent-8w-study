"""
autogen_groupchat_demo.py — Task B31
=====================================
AutoGen GroupChat 基础示例：Writer + Critic + User 轮流对话

验收：多个 agent 轮流对话完成任务
    - 3 个 agent 成功注册到 GroupChat
    - 至少 4 轮对话（user → writer → critic → user → writer...）
    - 最终产出：Writer 终稿 + Critic 评审意见

双模设计：
    有 OPENAI_API_KEY → 真实 LLM + speaker_selection_method='auto'
    无 API key       → mock reply + round_robin speaker selection
                       （完全不调外部服务，verify 可在任意环境跑绿测）

运行：
    # mock 模式（默认）
    uv run python agent/B31_33/autogen_groupchat_demo.py

    # 真实 LLM（先 export OPENAI_API_KEY=sk-xxx）
    uv run python agent/B31_33/autogen_groupchat_demo.py --real
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

# 项目根加到 path（让 _llm_utils 能 import）
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from autogen import AssistantAgent, GroupChat, GroupChatManager

from agent.B31_33.autogen._llm_utils import (
    _detect_llm_config,
    _has_real_llm,
    _register_mock_for_agent,
)


# ===========================================================================
# Step 1：创建三个角色 Agent
# ===========================================================================
def create_agents(llm_config: Any) -> Dict[str, AssistantAgent]:
    """创建 Writer / Critic / User 三个角色 agent。"""

    writer = AssistantAgent(
        name="writer",
        system_message=(
            "你是资深 AI 技术写作者，擅长把复杂的 RAG 技术讲得通俗易懂。"
            "输出 Markdown 格式，包含代码块和架构描述。"
            "回复结尾加 'TERMINATE' 表示一轮完成。"
        ),
        llm_config=llm_config,
    )

    critic = AssistantAgent(
        name="critic",
        system_message=(
            "你是严苛的技术评审专家。每次 review 必须给出：\n"
            "  1. 3 个具体改进点（不是笼统的'不错'）\n"
            "  2. 至少 1 个缺失的数据/benchmark\n"
            "  3. 1 个可以马上落地的 action item\n"
            "回复结尾加 'TERMINATE' 表示 review 完成。"
        ),
        llm_config=llm_config,
    )

    user = AssistantAgent(
        name="user",
        system_message=(
            "你是产品经理用户。用简洁的中文说话：\n"
            "  - 给需求：具体要什么\n"
            "  - 给反馈：改哪里\n"
            "  - 给确认：OK / 通过 / 终稿\n"
            "不要输出技术细节，那是 writer/critic 的事。"
        ),
        llm_config=llm_config,
    )

    return {"writer": writer, "critic": critic, "user": user}


# ===========================================================================
# Step 2：搭建 GroupChat
# ===========================================================================
def build_groupchat(agents: Dict[str, AssistantAgent], use_mock: bool) -> GroupChat:
    """根据真实/mock 模式搭建 GroupChat。"""
    speaker_method = "round_robin" if use_mock else "auto"

    gc = GroupChat(
        agents=[agents["user"], agents["writer"], agents["critic"]],
        speaker_selection_method=speaker_method,
        max_round=8,           # 最多 8 轮（mock 里是偶数轮，保证 writer 收尾）
        allow_repeat_speaker=False,
        send_introductions=True,
    )
    return gc


# ===========================================================================
# Step 3：运行 + 收集产物
# ===========================================================================
def run_demo(
    task: str = "帮我写一篇 500 字 RAG 技术简介，要求面向工程师读者",
    force_real: bool = False,
) -> Dict[str, Any]:
    """运行完整 GroupChat 流程，返回结构化结果。

    Returns:
        {
            "mode": "real" | "mock",
            "rounds": int,           # 实际对话轮数
            "messages": [...],       # 所有对话消息
            "final_writer_output": str,    # Writer 最后一次输出
            "final_critic_feedback": str,  # Critic 最后一次 review
        }
    """
    # ---- LLM 配置 ----
    llm_config = _detect_llm_config()
    use_mock = (llm_config is None) or force_real is False and (not _has_real_llm())

    if force_real and not _has_real_llm():
        print("⚠️  --real 模式需要 OPENAI_API_KEY，自动降级 mock")
        use_mock = True
        llm_config = False

    if llm_config is None and use_mock:
        llm_config = False

    # ---- 创建 agents ----
    agents = create_agents(llm_config)

    # ---- mock 模式：注册预设 reply ----
    if use_mock:
        _register_mock_for_agent(agents["writer"], "writer")
        _register_mock_for_agent(agents["critic"], "critic")
        _register_mock_for_agent(agents["user"], "user")

    # ---- GroupChat + Manager ----
    gc = build_groupchat(agents, use_mock)
    manager = GroupChatManager(
        groupchat=gc,
        llm_config=llm_config if llm_config else False,
        system_message="你是 GroupChat 协调者，按 round_robin 顺序轮流对话。" if use_mock else None,
    )

    # ---- 启动对话 ----
    print(f"\n{'='*60}")
    print(f"  🎯 B31 GroupChat Demo")
    print(f"  模式: {'🎭 MOCK' if use_mock else '🚀 REAL LLM'}")
    print(f"  任务: {task}")
    print(f"{'='*60}\n")

    # 用 user agent 发起对话
    chat_result = agents["user"].initiate_chat(
        manager,
        message=task,
        silent=False,
    )

    # ---- 收集消息 ----
    messages: List[Dict] = []
    if hasattr(chat_result, "chat_history"):
        for m in chat_result.chat_history:
            messages.append({
                "role": m.get("role", "?"),
                "name": m.get("name", m.get("role", "?")),
                "content": m.get("content", "")[:200],
            })
    elif isinstance(chat_result, list):
        for m in chat_result:
            messages.append({
                "role": m.get("role", "?"),
                "name": m.get("name", "?"),
                "content": str(m.get("content", ""))[:200],
            })

    # ---- 提取最终输出 ----
    writer_output = ""
    critic_feedback = ""
    for m in reversed(messages):
        if m["name"] == "writer" and not writer_output:
            writer_output = m["content"]
        elif m["name"] == "critic" and not critic_feedback:
            critic_feedback = m["content"]

    result = {
        "mode": "mock" if use_mock else "real",
        "rounds": len(messages),
        "messages": messages,
        "final_writer_output": writer_output,
        "final_critic_feedback": critic_feedback,
    }

    # ---- 产物汇总 ----
    print(f"\n{'='*60}")
    print(f"  📊 B31 结果汇总")
    print(f"{'='*60}")
    print(f"  模式:   {result['mode'].upper()}")
    print(f"  轮数:   {result['rounds']}")
    print(f"  Writer 终稿:  {writer_output[:100]}...")
    print(f"  Critic 评审:  {critic_feedback[:100]}...")
    print(f"{'='*60}")

    return result


# ===========================================================================
# Step 4：CLI 入口
# ===========================================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="B31 AutoGen GroupChat Demo")
    parser.add_argument("--real", action="store_true", help="强制使用真实 LLM")
    parser.add_argument("--task", type=str, default=None, help="自定义任务描述")
    args = parser.parse_args()

    task = args.task or "帮我写一篇 500 字 RAG 技术简介，要求面向工程师读者"
    result = run_demo(task=task, force_real=args.real)

    # 输出 JSON（便于 verify 脚本解析）
    out_path = ROOT / "week06" / "_b31_result.json"
    # 消息里可能有不可序列化的对象，做一次清理
    serializable = {
        "mode": result["mode"],
        "rounds": result["rounds"],
        "final_writer_output": result["final_writer_output"],
        "final_critic_feedback": result["final_critic_feedback"],
        "message_count": len(result["messages"]),
    }
    out_path.write_text(json.dumps(serializable, ensure_ascii=False, indent=2))
    print(f"\n💾 结果已保存到 {out_path}")
