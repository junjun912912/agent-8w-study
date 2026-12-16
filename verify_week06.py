"""
verify_week06.py — Week06 (B31+B32+B33) 组合验证
==================================================
静态：文件结构 + import + 核心类签名
动态：mock 模式跑通 GroupChat/DevTeam/Crew dry-run
运行：uv run python verify_week06.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PASS = 0
FAIL = 0
FAIL_REASONS = []
SKIP = 0

# 真实密钥 regex：sk- + 20+ 位 alphanumeric（不是注释示例里的 sk-xxx）
_REAL_KEY_PATTERN = re.compile(r'["\']sk-[0-9a-zA-Z]{20,}["\']')


def check(desc, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ PASS  {desc}")
    else:
        FAIL += 1
        FAIL_REASONS.append(f"{desc} — {detail}")
        print(f"  ❌ FAIL  {desc}   ({detail})")


def skip(desc, reason=""):
    global SKIP
    SKIP += 1
    print(f"  ⏭️  SKIP  {desc}   ({reason})")


# ===========================================================================
# 0. 基础依赖探测
# ===========================================================================
print("\n🔍 [0] 依赖探测")

try:
    import autogen
    check(f"autogen 可 import (v{getattr(autogen, '__version__', '?')})", True)
except ImportError as e:
    check("autogen 可 import", False, str(e))

try:
    import crewai
    check(f"crewai 可 import (v{getattr(crewai, '__version__', '?')})", True)
except ImportError as e:
    check("crewai 可 import", False, str(e))

try:
    from autogen import AssistantAgent, GroupChat, GroupChatManager
    check("autogen 核心类: AssistantAgent / GroupChat / GroupChatManager", True)
except ImportError as e:
    check("autogen 核心类 import", False, str(e))

try:
    from crewai import Agent, Task, Crew
    check("crewai 核心类: Agent / Task / Crew", True)
except ImportError as e:
    check("crewai 核心类 import", False, str(e))


# ===========================================================================
# 1. B31: autogen_groupchat_demo.py
# ===========================================================================
print("\n💬 [1] B31 autogen_groupchat_demo.py")

b31 = ROOT / "agent/B31_33" / "autogen_groupchat_demo.py"
check("文件存在", b31.is_file(), "缺失")
if b31.exists():
    t = b31.read_text()
    check("有模块级 docstring", t.strip().startswith('"""'), "")
    check("import AssistantAgent", "AssistantAgent" in t, "")
    check("import GroupChat", "GroupChat" in t, "")
    check("import GroupChatManager", "GroupChatManager" in t, "")
    check("创建 writer 角色", "writer" in t.lower(), "")
    check("创建 critic 角色", "critic" in t.lower(), "")
    check("创建 user 角色", "user" in t.lower() or "product_manager" in t.lower(), "")
    check("speaker_selection_method", "speaker_selection_method" in t, "")
    check("max_round 配置", "max_round" in t, "")
    check("有 CLI entry (argparse or __main__)",
          "__main__" in t or "argparse" in t, "")
    check("LLMConfig / 双模设计", "_detect_llm_config" in t or "mock" in t.lower(), "")
    check("无硬编码密钥", not _REAL_KEY_PATTERN.search(t), "")

# 语法
try:
    compile(t, str(b31), "exec")
    check("B31 语法可编译", True)
except Exception as e:
    check("B31 语法可编译", False, str(e))

# 动态：跑 mock 模式
print("\n  🚀 跑 B31 mock 模式...")
r = subprocess.run(
    [sys.executable, "-m", "uv", "run", "python", str(b31)],
    cwd=str(ROOT), capture_output=True, text=True, timeout=45,
    env={**__import__("os").environ, "OPENAI_API_KEY": ""},  # 确保无 key
)
check("B31 mock 模式 exit=0", r.returncode == 0, f"stderr={r.stderr[:200]}")

# 读产物
b31_result = ROOT / "agent/B31_33" / "_b31_result.json"
if b31_result.exists():
    try:
        data = json.loads(b31_result.read_text())
        check("B31 result.json 可解析", True)
        check("result.mode == 'mock'", data.get("mode") == "mock", f"mode={data.get('mode')}")
        check("result.rounds >= 4 (至少 4 轮对话)", data.get("rounds", 0) >= 4,
              f"rounds={data.get('rounds')}")
        check("message_count >= 4", data.get("message_count", 0) >= 4,
              f"message_count={data.get('message_count')}")
        check("final_writer_output 非空", len(data.get("final_writer_output", "")) > 0, "")
        check("final_critic_feedback 非空", len(data.get("final_critic_feedback", "")) > 0, "")
    except Exception as e:
        check("B31 result.json 解析", False, str(e))
else:
    check("B31 result.json 生成", False, "文件不存在")


# ===========================================================================
# 2. B32: autogen_dev_team.py
# ===========================================================================
print("\n👥 [2] B32 autogen_dev_team.py")

b32 = ROOT / "agent/B31_33" / "autogen_dev_team.py"
check("文件存在", b32.is_file(), "缺失")
if b32.exists():
    t = b32.read_text()
    check("有模块级 docstring", t.strip().startswith('"""'), "")
    check("创建 researcher 角色", "researcher" in t.lower(), "")
    check("创建 programmer 角色", "programmer" in t.lower(), "")
    check("创建 tester 角色", "tester" in t.lower(), "")
    check("4 个 Agent 共组 GroupChat",
          all(x in t.lower() for x in ["researcher", "programmer", "tester"]), "")
    check("speaker_selection_method", "speaker_selection_method" in t, "")
    check("有 CLI entry", "__main__" in t, "")
    check("无硬编码密钥", not _REAL_KEY_PATTERN.search(t), "")

try:
    compile(t, str(b32), "exec")
    check("B32 语法可编译", True)
except Exception as e:
    check("B32 语法可编译", False, str(e))

# 动态
print("\n  🚀 跑 B32 mock 模式...")
r = subprocess.run(
    [sys.executable, "-m", "uv", "run", "python", str(b32)],
    cwd=str(ROOT), capture_output=True, text=True, timeout=45,
    env={**__import__("os").environ, "OPENAI_API_KEY": ""},
)
check("B32 mock 模式 exit=0", r.returncode == 0, f"stderr={r.stderr[:200]}")

b32_result = ROOT / "agent/B31_33" / "_b32_result.json"
if b32_result.exists():
    try:
        data = json.loads(b32_result.read_text())
        check("B32 result.json 可解析", True)
        check("result.mode == 'mock'", data.get("mode") == "mock", f"mode={data.get('mode')}")
        check("result.rounds >= 4", data.get("rounds", 0) >= 4, "")
        check("all_roles_present == True (researcher+programmer+tester 全有)",
              data.get("all_roles_present") is True, "")
        check("researcher_output 非空", len(data.get("researcher_output", "")) > 0, "")
        check("programmer_output 非空", len(data.get("programmer_output", "")) > 0, "")
        check("tester_output 非空", len(data.get("tester_output", "")) > 0, "")
    except Exception as e:
        check("B32 result.json 解析", False, str(e))


# ===========================================================================
# 3. B33: crewai_travel_crew.py
# ===========================================================================
print("\n✈️  [3] B33 crewai_travel_crew.py")

b33 = ROOT / "agent/B31_33" / "crewai_travel_crew.py"
check("文件存在", b33.is_file(), "缺失")
if b33.exists():
    t = b33.read_text()
    check("有模块级 docstring", t.strip().startswith('"""'), "")
    check("import Agent", "from crewai import Agent" in t or "import Agent" in t, "")
    check("import Task", "Task" in t, "")
    check("import Crew", "Crew" in t, "")
    check("创建 travel_planner", "travel_planner" in t.lower(), "")
    check("创建 budget_analyst", "budget_analyst" in t.lower() or "budget" in t.lower(), "")
    check("创建 activity_recommender", "activity_recommender" in t.lower() or "activity" in t.lower(), "")
    check("Task 串行依赖 (context)", "context" in t, "")
    check("dry-run 模式", "dry_run" in t or "dry-run" in t.lower(), "")
    check("无硬编码密钥", not _REAL_KEY_PATTERN.search(t), "")

try:
    compile(t, str(b33), "exec")
    check("B33 语法可编译", True)
except Exception as e:
    check("B33 语法可编译", False, str(e))

# 动态
print("\n  🚀 跑 B33 dry-run...")
r = subprocess.run(
    [sys.executable, "-m", "uv", "run", "python", str(b33)],
    cwd=str(ROOT), capture_output=True, text=True, timeout=30,
)
check("B33 dry-run exit=0", r.returncode == 0, f"stderr={r.stderr[:200]}")

b33_result = ROOT / "agent/B31_33" / "_b33_result.json"
if b33_result.exists():
    try:
        data = json.loads(b33_result.read_text())
        check("B33 result.json 可解析", True)
        check("result.mode == 'dry-run'", data.get("mode") == "dry-run",
              f"mode={data.get('mode')}")
        check("agents_count == 3", data.get("agents_count") == 3,
              f"agents_count={data.get('agents_count')}")
        check("tasks_count == 3", data.get("tasks_count") == 3,
              f"tasks_count={data.get('tasks_count')}")
        check("crew_assembled == True", data.get("crew_assembled") is True, "")
        check("所有 Agent goal 非空", data.get("all_goals_nonempty") is True, "")
        check("所有 Agent backstory 非空", data.get("all_backstories_nonempty") is True, "")
    except Exception as e:
        check("B33 result.json 解析", False, str(e))


# ===========================================================================
# 汇总
# ===========================================================================
print(f"\n{'='*60}")
total = PASS + FAIL
print(f"  Week06 验收通过: {PASS}/{total}")
if SKIP:
    print(f"  ⏭️  SKIP: {SKIP}")
print(f"  验收失败: {FAIL}/{total}")
if FAIL_REASONS:
    for r in FAIL_REASONS:
        print(f"    - {r}")
print(f"{'='*60}")
sys.exit(0 if FAIL == 0 else 1)
