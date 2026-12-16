"""
autogen_dev_team.py — Task B32
===============================
AutoGen 3 角色开发小组：研究员 / 程序员 / 测试员 协作产出代码

验收：输入需求 → 3 角色轮流对话 → 最终产出可运行的代码方案

双模设计：同 B31，有 API key 走真实 LLM，没有走 mock。

核心流程：
    User Proxy（产品经理）
        ↓ 提需求
    Researcher → 技术方案对比调研
        ↓ 调研结论
    Programmer → 写代码 + 架构
        ↓ 代码实现
    Tester → 单测 + 并发测 + 边界测
        ↓ 测试报告
    User Proxy → 验收通过 / 打回修改

运行：
    uv run python agent/B31_33/autogen_dev_team.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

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
# Step 1：创建 Dev Team 三角色
# ===========================================================================
def create_dev_team(llm_config: Any) -> Dict[str, AssistantAgent]:
    """创建 Researcher / Programmer / Tester + User 四个 agent。"""

    # —— 用户（产品经理）——
    user = AssistantAgent(
        name="product_manager",
        system_message=(
            "你是产品经理，用简洁中文说话。\n"
            "- 提需求：明确要什么\n"
            "- 验收：OK / 通过 / 打回\n"
            "- 不写代码、不做技术决策"
        ),
        llm_config=llm_config,
    )

    # —— 研究员 ——
    researcher = AssistantAgent(
        name="researcher",
        system_message=(
            "你是资深 AI 架构研究员。每次输出必须包含：\n"
            "  1. 方案对比表（至少 2 个候选）\n"
            "  2. 推荐方案 + 理由\n"
            "  3. 风险点和 mitigation\n"
            "引用最新技术（2024-2025），不要用过时论文。"
        ),
        llm_config=llm_config,
    )

    # —— 程序员 ——
    programmer = AssistantAgent(
        name="programmer",
        system_message=(
            "你是后端工程师（Python / FastAPI / aiohttp）。\n"
            "- 输出完整可运行的代码（不要伪代码）\n"
            "- 必须加 type hints + docstring\n"
            "- 考虑并发安全 + 缓存降级 + 错误处理\n"
            "- 代码块第一行加 # filename: xxx.py"
        ),
        llm_config=llm_config,
    )

    # —— 测试员 ——
    tester = AssistantAgent(
        name="tester",
        system_message=(
            "你是 QA 工程师。每次 review 必须覆盖：\n"
            "  1. 单测覆盖率预估 + 关键 case\n"
            "  2. 并发/性能测试要点\n"
            "  3. 边界条件（空输入、知识库 miss、Redis 挂等）\n"
            "  4. 验收结论：PASS / FAIL + 修复建议"
        ),
        llm_config=llm_config,
    )

    return {
        "product_manager": user,
        "researcher": researcher,
        "programmer": programmer,
        "tester": tester,
    }


# ===========================================================================
# Step 2：运行
# ===========================================================================
def run_dev_team(
    requirement: str = "构建一个带 Prometheus 埋点的异步 RAG API 服务",
    force_real: bool = False,
) -> Dict[str, Any]:
    """运行 Dev Team 协作流程。"""

    llm_config = _detect_llm_config()
    use_mock = (llm_config is None) or (force_real is False and not _has_real_llm())

    if force_real and not _has_real_llm():
        print("⚠️  --real 模式需要 OPENAI_API_KEY，自动降级 mock")
        use_mock = True
        llm_config = False
    if llm_config is None and use_mock:
        llm_config = False

    # ---- 创建 team ----
    team = create_dev_team(llm_config)

    # ---- mock 注册 ----
    if use_mock:
        _register_mock_for_agent(team["researcher"], "researcher")
        _register_mock_for_agent(team["programmer"], "programmer")
        _register_mock_for_agent(team["tester"], "tester")
        _register_mock_for_agent(team["product_manager"], "user")

    # ---- GroupChat ----
    gc = GroupChat(
        agents=[
            team["product_manager"],
            team["researcher"],
            team["programmer"],
            team["tester"],
        ],
        speaker_selection_method="round_robin" if use_mock else "auto",
        max_round=10,
        allow_repeat_speaker=False,
        send_introductions=True,
    )
    manager = GroupChatManager(
        groupchat=gc,
        llm_config=llm_config if llm_config else False,
        system_message="协调开发小组按 round_robin 轮流对话。" if use_mock else None,
    )

    print(f"\n{'='*60}")
    print(f"  🎯 B32 Dev Team Demo")
    print(f"  模式: {'🎭 MOCK' if use_mock else '🚀 REAL LLM'}")
    print(f"  需求: {requirement}")
    print(f"{'='*60}\n")

    # 产品经理发起
    result = team["product_manager"].initiate_chat(
        manager,
        message=f"需求：{requirement}\n\n请小组协作完成：Researcher 先做技术方案调研 → Programmer 写代码 → Tester 测试。",
    )

    # ---- 收集 ----
    messages: List[Dict] = []
    if hasattr(result, "chat_history"):
        for m in result.chat_history:
            messages.append({
                "name": m.get("name", m.get("role", "?")),
                "content": str(m.get("content", ""))[:200],
            })

    # ---- 提取各角色最终输出 ----
    final = {}
    for target in ["researcher", "programmer", "tester"]:
        for m in reversed(messages):
            if m["name"] == target:
                final[target] = m["content"]
                break

    out = {
        "mode": "mock" if use_mock else "real",
        "rounds": len(messages),
        "researcher_output": final.get("researcher", ""),
        "programmer_output": final.get("programmer", ""),
        "tester_output": final.get("tester", ""),
        "all_roles_present": all(k in final for k in ["researcher", "programmer", "tester"]),
    }

    print(f"\n{'='*60}")
    print(f"  📊 B32 结果")
    print(f"{'='*60}")
    print(f"  模式: {out['mode'].upper()}")
    print(f"  轮数: {out['rounds']}")
    print(f"  全角色覆盖: {'✅' if out['all_roles_present'] else '❌'}")
    print(f"{'='*60}")

    # 存 JSON
    out_path = ROOT / "week06" / "_b32_result.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    return out


# ===========================================================================
# Step 3：CLI
# ===========================================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="B32 Dev Team Demo")
    parser.add_argument("--real", action="store_true")
    parser.add_argument("--requirement", type=str, default=None)
    args = parser.parse_args()

    req = args.requirement or "构建一个带 Prometheus 埋点的异步 RAG API 服务"
    run_dev_team(requirement=req, force_real=args.real)
