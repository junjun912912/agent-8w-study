"""
research_crew.py — B35 CrewAI 投研多 Agent 报告系统
====================================================
5 个投研 Agent 串行产出：
    DataAnalyst → MarketAnalyst → CompetitorAnalyst → InvestmentAdvisor → ReportWriter

双模设计（同 Week06 B33）：
    dry-run：验证 Crew 结构，不调 LLM
    --run-real：真实 CrewAI kickoff()（需 OPENAI_API_KEY）

运行：
    uv run python research_crew.py --query "2025 RAG 市场格局"
    uv run python research_crew.py --run-real
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from crewai import Agent, Task, Crew


# ===========================================================================
# Step 1: 投研 5 Agent
# ===========================================================================
def create_research_crew() -> dict[str, Agent]:
    """创建 5 个投研角色 Agent。"""

    data_analyst = Agent(
        role="数据分析师",
        goal="收集并清洗目标领域的公开数据，提炼关键数值指标和趋势",
        backstory=(
            "量化背景，擅长从 SEC filing、Statista、CB Insights 等公开数据源"
            "提取结构化数据，输出带来源链接的 CSV/表格。"
        ),
        allow_delegation=False,
        verbose=True,
    )

    market_analyst = Agent(
        role="市场分析师",
        goal="分析目标领域的市场规模、增长率、驱动因素和主要趋势",
        backstory=(
            "Top 5 咨询公司 10 年经验，输出 TAM/SAM/SOM 测算 + 波特五力 +"
            "PESTEL 分析，引用权威报告。"
        ),
        allow_delegation=False,
        verbose=True,
    )

    competitor = Agent(
        role="竞品分析师",
        goal="扫描目标领域的主要玩家，做 SWOT + 差异化对比",
        backstory=(
            "专注赛道跟踪 8 年，熟悉 Product Hunt、G2、Capterra 上的竞品对比，"
            "输出功能对比矩阵 + 价格策略 + 用户评价摘要。"
        ),
        allow_delegation=False,
        verbose=True,
    )

    investment_advisor = Agent(
        role="投资顾问",
        goal="结合市场数据 + 竞品格局，给出投资建议和风险提示",
        backstory=(
            "CFA + 前 VC 合伙人，做过 30+ early-stage 投资决策。"
            "输出 bull / bear / base 三种情景 + 关键假设 + 退出路径。"
        ),
        allow_delegation=False,
        verbose=True,
    )

    report_writer = Agent(
        role="报告撰写专家",
        goal="把前面 4 个 Agent 的输出整合成一份结构清晰、数据充分的投研报告",
        backstory=(
            "麦肯锡 style 报告写作者，擅长 Executive Summary + 数据可视化 +"
            "关键洞察提炼。最终输出 Markdown。"
        ),
        allow_delegation=False,
        verbose=True,
    )

    return {
        "data_analyst": data_analyst,
        "market_analyst": market_analyst,
        "competitor": competitor,
        "investment_advisor": investment_advisor,
        "report_writer": report_writer,
    }


# ===========================================================================
# Step 2: 串行 Task 链
# ===========================================================================
def create_tasks(crew_map: dict[str, Agent], query: str) -> list[Task]:
    """5 个串行 Task，后者依赖前者。"""

    t_data = Task(
        description=f"收集「{query}」相关的公开数据：市场规模、融资额、主要玩家数量、增长率、Google Trends、GitHub Stars（如是开源）。输出数据表格 + 来源链接。",
        expected_output="JSON 格式：{market_size, yoy_growth, num_players, funding_total, sources: [...]}",
        agent=crew_map["data_analyst"],
    )

    t_market = Task(
        description=f"基于数据，做「{query}」的市场分析：TAM/SAM/SOM、PESTEL、波特五力、关键驱动因素。",
        expected_output="Markdown 格式市场分析章节，含图表建议。",
        agent=crew_map["market_analyst"],
        context=[t_data],
    )

    t_comp = Task(
        description=f"扫描「{query}」赛道 Top 5 竞品：产品定位、价格、技术栈、融资、用户评价（G2/Capterra）、SWOT。",
        expected_output="竞品对比表格 + SWOT 矩阵 + 差异化分析。",
        agent=crew_map["competitor"],
        context=[t_data],
    )

    t_advice = Task(
        description=f"综合市场 + 竞品 + 数据，给出「{query}」赛道的投资建议：Bull/Bear/Base 情景、关键假设、估值区间、风险提示、退出路径。",
        expected_output="结构化投资建议书，含关键假设和风险矩阵。",
        agent=crew_map["investment_advisor"],
        context=[t_data, t_market, t_comp],
    )

    t_report = Task(
        description=f"把前面所有分析整合成《{query} 投研报告》。结构：Executive Summary → 市场分析 → 竞品格局 → 投资建议 → 风险提示 → 附录数据。",
        expected_output="完整 Markdown 投研报告（≥ 1500 字），可直接用于内部决策。",
        agent=crew_map["report_writer"],
        context=[t_data, t_market, t_comp, t_advice],
    )

    return [t_data, t_market, t_comp, t_advice, t_report]


# ===========================================================================
# Step 3: 组装 + 运行
# ===========================================================================
def run_research(query: str = "2025 Agentic AI 市场格局", dry_run: bool = True) -> dict:
    """组装 Crew + 运行（dry-run 只验证结构）。

    B48 新增：每次运行自动落盘 step_n.json + run_meta.json 到 outputs/run_{ts}/
    """
    # B48：每次运行创建独立输出目录
    _b48_run_ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    _b48_run_dir = Path(__file__).resolve().parent / "outputs" / f"run_{_b48_run_ts}"
    _b48_run_dir.mkdir(parents=True, exist_ok=True)

    def _b48_dump_step(step_no: int, agent_name: str, task_desc: str,
                       output: str = "", created_at: str = "") -> None:
        """落盘单步产物（B48）。"""
        step_data = {
            "step_no": step_no,
            "agent_name": agent_name,
            "task_description": task_desc[:200],
            "output": output[:200] if output else "",
            "created_at": created_at or datetime.now().isoformat(),
        }
        (_b48_run_dir / f"step_{step_no}.json").write_text(
            json.dumps(step_data, ensure_ascii=False, indent=2),
        )

    crew_map = create_research_crew()
    tasks = create_tasks(crew_map, query)

    # B48：dry-run 模式下每个 Task 也落盘（mock 输出）
    for i, task in enumerate(tasks):
        _b48_dump_step(
            step_no=i + 1,
            agent_name=task.agent.role,
            task_desc=task.description,
            output="(dry-run: 不调 LLM，只写 step_n.json 产物)",
        )

    crew = Crew(
        agents=list(crew_map.values()),
        tasks=tasks,
        verbose=True,
    )

    if dry_run:
        out = {
            "mode": "dry-run",
            "query": query,
            "agents_count": len(crew_map),
            "tasks_count": len(tasks),
            "agents": [a.role for a in crew_map.values()],
            "tasks_order": [t.agent.role for t in tasks],
            "all_goals_nonempty": all(len(a.goal) > 10 for a in crew_map.values()),
            "all_backstories_nonempty": all(len(a.backstory) > 30 for a in crew_map.values()),
            "tasks_have_context": sum(1 for t in tasks if getattr(t, "context", None)) >= 2,
            "crew_assembled": True,
            "generated_at": datetime.now().isoformat(),
        }
        print(f"\n{'='*60}")
        print(f"  🔬 B35 Research Crew (DRY-RUN)")
        print(f"  Query: {query}")
        print(f"{'='*60}")
        for i, (t_name, t_role) in enumerate(zip(out["tasks_order"], out["agents"])):
            ctx_info = f" ← dep" if getattr(tasks[i], "context", None) else ""
            print(f"  [{i+1}] {t_role}{ctx_info}")
        print(f"\n  ✅ Crew 组装 OK")
        print(f"  ✅ Agents: {out['agents_count']}")
        print(f"  ✅ Tasks:  {out['tasks_count']}")
        print(f"  ✅ 依赖链: {out['tasks_have_context']} tasks 有 context")
        print(f"{'='*60}")
        # B48：run_meta.json
        run_meta = {
            "run_id": f"run_{_b48_run_ts}",
            "query": query,
            "mode": "dry-run",
            "steps_total": len(tasks),
            "agents": [a.role for a in crew_map.values()],
            "created_at": datetime.now().isoformat(),
        }
        (_b48_run_dir / "run_meta.json").write_text(
            json.dumps(run_meta, ensure_ascii=False, indent=2),
        )
        return out

    # 真实 LLM
    result = crew.kickoff(inputs={"query": query})
    out = {
        "mode": "real",
        "query": query,
        "result": str(result),
        "generated_at": datetime.now().isoformat(),
    }
    # 保存报告
    reports_dir = ROOT / "reports"
    reports_dir.mkdir(exist_ok=True)
    safe_query = query.replace("/", "_").replace(" ", "_")[:40]
    (reports_dir / f"{safe_query}.md").write_text(str(result))
    # B48：真实模式也补 run_meta.json
    run_meta = {
        "run_id": f"run_{_b48_run_ts}",
        "query": query,
        "mode": "real",
        "steps_total": len(tasks),
        "agents": [a.role for a in crew_map.values()],
        "created_at": datetime.now().isoformat(),
    }
    (_b48_run_dir / "run_meta.json").write_text(
        json.dumps(run_meta, ensure_ascii=False, indent=2),
    )
    return out


# ===========================================================================
# Step 4: CLI
# ===========================================================================
if __name__ == "__main__":
    p = argparse.ArgumentParser(description="B35 Research Crew")
    p.add_argument("--query", default="2025 Agentic AI 市场格局")
    p.add_argument("--run-real", action="store_true", help="真实 LLM kickoff")
    args = p.parse_args()

    result = run_research(query=args.query, dry_run=not args.run_real)

    out_path = ROOT / "_b35_result.json"
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    print(f"\n💾 结果已保存: {out_path}")
