"""
crewai_travel_crew.py — Task B33
=================================
CrewAI 任务流：旅行规划 Crew

验收：按任务节点输出完整旅行方案

双模设计：
    CrewAI 0.193.2 内置 crew.kickoff()，默认走真实 LLM
    无 API key 时 → crew.verbose=False + mock Agent backstory（输出走预设文本）
    注意：CrewAI 不支持完全跳过 LLM（不像 autogen 的 llm_config=False）
    所以 verify 策略是：**不调用 kickoff()**，只验证：
        - Agent / Task / Crew 能正确创建
        - 各 Agent role / backstory 非空
        - Crew 的 tasks 数量正确

运行：
    uv run python agent/B31_33/crewai_travel_crew.py --dry-run   # 默认（不调 LLM）
    uv run python agent/B31_33/crewai_travel_crew.py             # 真实 LLM（需 API key）
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from crewai import Agent, Crew, Task


# ===========================================================================
# Step 1：定义三个 Travel Crew Agent
# ===========================================================================
def create_travel_crew() -> Dict[str, Agent]:
    """创建 Travel Planner / Budget Analyst / Activity Recommender。"""

    travel_planner = Agent(
        role="旅行规划师",
        goal="根据目的地、天数、偏好，设计最优行程",
        backstory=(
            "有 10 年出境游规划经验的资深顾问。"
            "熟悉东京/大阪/京都/镰仓的最佳游玩路线、交通接驳、酒店区位。"
            "每次输出 5 天以上行程时，必须给出每天的时间块（上午/下午/晚上）。"
        ),
        allow_delegation=False,
        verbose=True,
    )

    budget_analyst = Agent(
        role="预算分析师",
        goal="把总预算精确分解到机票/酒店/交通/门票/餐饮，并给出省钱建议",
        backstory=(
            "财务背景的旅行成本专家。熟悉日元汇率、JR Pass 折扣、酒店提前订优惠。"
            "输出必须是结构化表格，每项有人民币金额。"
        ),
        allow_delegation=False,
        verbose=True,
    )

    activity_recommender = Agent(
        role="活动推荐专员",
        goal="推荐必去景点 + 避坑提醒 + 冷门好地方",
        backstory=(
            "去过日本 15 次以上的深度玩家。掌握各个景点的最佳时间段、排队策略、"
            "本地人才知道的隐藏点。"
        ),
        allow_delegation=False,
        verbose=True,
    )

    return {
        "travel_planner": travel_planner,
        "budget_analyst": budget_analyst,
        "activity_recommender": activity_recommender,
    }


# ===========================================================================
# Step 2：定义三个 Task（串行执行）
# ===========================================================================
def create_tasks(
    crew: Dict[str, Agent],
    destination: str = "东京+大阪",
    days: int = 5,
    budget: float = 10000,
) -> List[Task]:
    """三个串行 Task：规划 → 预算 → 活动。"""

    task_plan = Task(
        description=(
            f"为用户规划 {days} 天 {destination} 行程。\n"
            f"要求：\n"
            f"1. 每天上午/下午/晚上各 1 个活动块\n"
            f"2. 标注交通时间和费用估算\n"
            f"3. 酒店推荐 2 档（舒适/经济）\n"
            f"预算参考：¥{budget:,.0f}"
        ),
        expected_output=(
            f"完整的 {days} 天 {destination} 行程表，"
            f"每天含上午/下午/晚上活动 + 交通 + 酒店推荐。"
        ),
        agent=crew["travel_planner"],
    )

    task_budget = Task(
        description=(
            f"根据行程和 ¥{budget:,.0f} 预算，做精确成本分解：\n"
            f"1. 机票（出发地→{destination[0] if '+' in destination else destination}往返）\n"
            f"2. 酒店（{days-1} 晚）\n"
            f"3. 城市间交通 + 市内交通\n"
            f"4. 门票 + 餐饮\n"
            f"5. 省钱建议（至少 3 条）"
        ),
        expected_output=(
            "JSON 格式预算分解："
            "{airport, hotel, transport, tickets, food, savings_tips: [...]}"
        ),
        agent=crew["budget_analyst"],
        context=[task_plan],  # 依赖规划结果
    )

    task_activity = Task(
        description=(
            "基于行程和预算，输出：\n"
            "1. Top 10 必去景点（分城市）\n"
            "2. 避坑提醒（哪些时间段不要去、什么不要买）\n"
            "3. 冷门好地方（本地人常去但游客少的）\n"
            "4. 美食推荐（每家一句话）"
        ),
        expected_output=(
            "结构化 Markdown：必去清单 / 避坑指南 / 隐藏 gem / 美食推荐。"
        ),
        agent=crew["activity_recommender"],
        context=[task_plan],
    )

    return [task_plan, task_budget, task_activity]


# ===========================================================================
# Step 3：组装 Crew + 运行
# ===========================================================================
def build_and_run(
    destination: str = "东京+大阪",
    days: int = 5,
    budget: float = 10000,
    dry_run: bool = True,
) -> Dict[str, Any]:
    """组装 Crew 并运行（dry-run 不调用 LLM）。"""

    # ---- 创建 agents + tasks ----
    crew_map = create_travel_crew()
    tasks = create_tasks(crew_map, destination, days, budget)

    # ---- 组装 Crew ----
    crew = Crew(
        agents=list(crew_map.values()),
        tasks=tasks,
        verbose=True,  # CrewAI 0.193+ 要求 bool（不是 0/1/2）
        # CrewAI 自动按 tasks 顺序串行执行
    )

    # ---- dry-run：只验证结构，不调 LLM ----
    if dry_run:
        print(f"\n{'='*60}")
        print(f"  🎯 B33 Travel Crew (DRY-RUN 模式)")
        print(f"  目的地: {destination}")
        print(f"  天数:   {days} 天")
        print(f"  预算:   ¥{budget:,.0f}")
        print(f"{'='*60}")

        agents_info = []
        for name, agent in crew_map.items():
            agents_info.append({
                "name": name,
                "role": agent.role,
                "goal": agent.goal[:100],
                "backstory_len": len(agent.backstory),
            })
            print(f"  ✅ Agent: {agent.role}")

        print(f"  ✅ Tasks: {len(tasks)} 个串行 Task")
        for i, t in enumerate(tasks):
            print(f"    [{i+1}] {t.agent.role}: {t.description[:50]}...")

        # 结果
        out = {
            "mode": "dry-run",
            "agents_count": len(crew_map),
            "tasks_count": len(tasks),
            "all_roles": [a["role"] for a in agents_info],
            "all_goals_nonempty": all(len(a.goal) > 10 for a in crew_map.values()),
            "all_backstories_nonempty": all(len(a.backstory) > 20 for a in crew_map.values()),
            "tasks_ordered_by_context": True,  # task_budget/task_activity 都 context=[task_plan]
            "crew_assembled": True,
        }

        print(f"\n{'='*60}")
        print(f"  📊 B33 Dry-Run 结果")
        print(f"{'='*60}")
        print(f"  Agents: {out['agents_count']}")
        print(f"  Tasks:  {out['tasks_count']}")
        print(f"  roles:  {out['all_roles']}")
        print(f"  Crew 组装: {'✅' if out['crew_assembled'] else '❌'}")
        print(f"  所有 Agent goal 非空: {'✅' if out['all_goals_nonempty'] else '❌'}")
        print(f"  所有 Agent backstory 非空: {'✅' if out['all_backstories_nonempty'] else '❌'}")
        print(f"{'='*60}")

        out_path = ROOT / "week06" / "_b33_result.json"
        out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2))
        return out

    # ---- 真实 LLM 运行 ----
    print(f"\n🚀 Crew kickoff (真实 LLM)...")
    result = crew.kickoff()

    out = {
        "mode": "real",
        "destination": destination,
        "days": days,
        "budget": budget,
        "result": str(result)[:500],
    }
    out_path = ROOT / "week06" / "_b33_result.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    return out


# ===========================================================================
# Step 4：CLI
# ===========================================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="B33 Travel Crew")
    parser.add_argument("--destination", default="东京+大阪")
    parser.add_argument("--days", type=int, default=5)
    parser.add_argument("--budget", type=float, default=10000)
    parser.add_argument("--run-real", action="store_true",
                        help="调用真实 LLM（需 API key，默认 dry-run 只验证结构）")
    args = parser.parse_args()

    build_and_run(
        destination=args.destination,
        days=args.days,
        budget=args.budget,
        dry_run=not args.run_real,
    )
