"""
agent/B17_22/verify_react.py — Task B17 ReAct Agent + 自定义工具 验收
===============================================================
验收项（来自 03_task_backlog.md B17）：
  - [ ] 自动调用工具
  - [ ] 完整 Thought 链路
运行：uv run python agent/B17_22/verify_react.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WEEK03 = ROOT / "agent/B17_22"
PASS_COUNT = 0
FAIL_COUNT = 0
FAIL_REASONS: list[str] = []


def check(description: str, condition: bool, detail: str = "") -> None:
    global PASS_COUNT, FAIL_COUNT
    if condition:
        PASS_COUNT += 1
        print(f"  ✅ PASS  {description}")
    else:
        FAIL_COUNT += 1
        FAIL_REASONS.append(f"{description} — {detail}")
        print(f"  ❌ FAIL  {description}   ({detail})")


def _summary_exit() -> None:
    print("\n" + "=" * 60)
    total = PASS_COUNT + FAIL_COUNT
    print(f"  验收通过: {PASS_COUNT}/{total}")
    print(f"  验收失败: {FAIL_COUNT}/{total}")
    if FAIL_REASONS:
        print("\n  失败详情:")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print("=" * 60)
    sys.exit(0 if FAIL_COUNT == 0 else 1)


# ---------------------------------------------------------------------------
# 1. 文件 & 结构
# ---------------------------------------------------------------------------
print("\n📄 [1] react_demo.py 文件与结构")

rd_py = WEEK03 / "react_demo.py"
check("agent/B17_22/react_demo.py 存在", rd_py.is_file(), "文件缺失")

if not rd_py.exists():
    _summary_exit()

txt = rd_py.read_text()

check("react_demo.py 有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")

# 验收：多个自定义工具
tool_patterns = [
    ("时间工具", ["get_current_time", "time"]),
    ("计算器工具", ["calculator", "calc", "math", "compute"]),
    ("天气/搜索 mock 工具", ["weather", "search", "mock", "lookup"]),
]
tool_found_count = sum(
    1 for _, kws in tool_patterns if any(kw.lower() in txt.lower() for kw in kws)
)
check(f"自定义工具 ≥ 2 个（实际匹配 {tool_found_count}/3 类）",
      tool_found_count >= 2, f"匹配 {tool_found_count}/3")

# 验收：Thought 链路打印
check("有 Thought 链路关键词打印",
      any(kw in txt for kw in ["Thought", "Action", "Observation", "Thought→Action→Observation"]),
      "未发现 Thought/Action/Observation")

# ReAct 循环
check("有 ReAct while 循环",
      any(kw in txt for kw in ["while", "max_steps", "step < max"]),
      "未发现 ReAct 循环")

# Fake LLM
check("有 Fake LLM（无真实 API Key）",
      any(kw in txt for kw in ["Fake", "fake", "preset", "mock", "FakeLLM"]),
      "未发现 Fake LLM")

# @tool 或装饰器
check("工具用 @tool 装饰器或类似",
      any(kw in txt for kw in ["@tool", "tool()", "register_tool", "_TOOLS"]),
      "未发现工具注册")

check("无硬编码密钥",
      not any(kw in txt.lower() for kw in ["api_key=", "sk-xxxxxxxx", "password="]),
      "疑似硬编码密钥")

# ---------------------------------------------------------------------------
# 2. import + 暴露符号
# ---------------------------------------------------------------------------
print("\n🔗 [2] import + 暴露符号")

sys.path.insert(0, str(ROOT))
try:
    import agent.B17_22.react_demo as rd  # noqa: F401
    check("import agent.B17_22.react_demo 成功", True)
except Exception as e:
    check("import 成功", False, str(e))
    _summary_exit()

# 必须暴露 run_react_agent 或 react_agent
has_agent = callable(getattr(rd, "run_react_agent", None)) or callable(getattr(rd, "react_agent", None))
has_tools = hasattr(rd, "_TOOLS") or hasattr(rd, "tool_registry") or hasattr(rd, "tools")
check("暴露 run_react_agent / react_agent", has_agent, "未找到")
check("暴露工具注册表 _TOOLS / tool_registry / tools", has_tools, "未找到")

if not has_agent:
    _summary_exit()


# ---------------------------------------------------------------------------
# 3. 功能验证：ReAct 完整链路
# ---------------------------------------------------------------------------
print("\n🧪 [3] ReAct 功能验证")

agent_func = getattr(rd, "run_react_agent", None) or getattr(rd, "react_agent", None)

# 测试 1：时间查询 → 应该调用 get_current_time
try:
    result = agent_func("现在几点了？")
    check("时间查询: agent 返回 dict（含 answer/steps/tools_used）",
          isinstance(result, dict), f"type={type(result).__name__}")

    tools_used = result.get("tools_used", []) or result.get("actions", [])
    check(f"时间查询: 自动调用工具 get_current_time（实际 {tools_used}）",
          any("time" in str(t).lower() or "current_time" in str(t).lower() for t in tools_used),
          f"tools_used={tools_used}")

    steps = result.get("steps", [])
    check(f"时间查询: 完整 Thought 链路（≥ 2 步）",
          len(steps) >= 2, f"steps={len(steps)}")

except Exception as e:
    check("时间查询完整执行", False, str(e))
    import traceback
    traceback.print_exc()

# 测试 2：数学计算 → 应该调用 calculator
try:
    result2 = agent_func("计算 15 * 7 + 23")
    tools_used2 = result2.get("tools_used", []) or result2.get("actions", [])
    check(f"数学计算: 自动调用 calculator（实际 {tools_used2}）",
          any("calc" in str(t).lower() or "math" in str(t).lower() or "compute" in str(t).lower()
              for t in tools_used2),
          f"tools_used={tools_used2}")

    # 最终 answer 应该包含正确答案 128
    answer2 = str(result2.get("answer", ""))
    check(f"数学计算: 最终 answer 包含正确数字 128（answer={answer2[:80]}）",
          "128" in answer2 or "128" in " ".join(str(t) for t in tools_used2),
          f"answer={answer2[:80]}, tools_used={tools_used2}")

except Exception as e:
    check("数学计算完整执行", False, str(e))


# ---------------------------------------------------------------------------
# 4. CLI 入口（完整 Thought 链路打印）
# ---------------------------------------------------------------------------
print("\n▶️  [4] CLI 入口 + Thought 链路打印")

try:
    proc = subprocess.run(
        ["uv", "run", "python", "agent/B17_22/react_demo.py",
         "--query", "现在几点了？", "--max-steps", "5"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=15,
    )
    combined = proc.stdout + proc.stderr
    check("react_demo.py CLI 执行无崩溃", proc.returncode == 0,
          f"exit={proc.returncode}")

    # 核心验收：输出必须包含 Thought → Action → Observation 关键词
    thought_present = bool(re.search(r'Thought|思考中', combined, re.IGNORECASE))
    action_present = bool(re.search(r'Action|调用工具', combined, re.IGNORECASE))
    observation_present = bool(re.search(r'Observation|观察结果', combined, re.IGNORECASE))
    check("CLI 输出包含 Thought", thought_present, "未见 Thought 关键词")
    check("CLI 输出包含 Action", action_present, "未见 Action 关键词")
    check("CLI 输出包含 Observation", observation_present, "未见 Observation 关键词")

    # 完整链路：Thought → Action → Observation 三个都要有
    check("CLI 输出**完整 Thought→Action→Observation 链路**（backlog 核心验收）",
          thought_present and action_present and observation_present,
          f"T={thought_present}, A={action_present}, O={observation_present}")

except subprocess.TimeoutExpired:
    check("CLI 15s 内完成", False, "超时")
except Exception as e:
    check("CLI 可执行", False, str(e))


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()
