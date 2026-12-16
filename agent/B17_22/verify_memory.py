"""
agent/B17_22/verify_memory.py — Task B20 LangGraph Thread 隔离 + 重启恢复 验收
========================================================================
验收项（来自 03_task_backlog.md B20）：
  - [ ] 不同 thread 记忆隔离
  - [ ] 重启可恢复会话
运行：uv run python agent/B17_22/verify_memory.py
"""

from __future__ import annotations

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
print("\n📄 [1] agent_memory.py 文件与结构")

am_py = WEEK03 / "agent_memory.py"
check("agent/B17_22/agent_memory.py 存在", am_py.is_file(), "文件缺失")

if not am_py.exists():
    _summary_exit()

txt = am_py.read_text()

check("agent_memory.py 有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")
check("有 LangGraph StateGraph",
      any(kw in txt for kw in ["StateGraph", "langgraph.graph", "START", "END"]),
      "未发现 StateGraph")
check("有 Checkpointer（MemorySaver / SqliteSaver）",
      any(kw in txt for kw in ["MemorySaver", "SqliteSaver", "checkpointer", "checkpoint"]),
      "未发现 Checkpointer")
check("有 thread_id / config thread 隔离逻辑",
      any(kw in txt for kw in ["thread_id", "thread", "config", "configurable"]),
      "未发现 thread_id/configurable")
check("有持久化 SQLite 路径（重启恢复基础）",
      any(kw in txt for kw in [".db", "sqlite", "sqlite_path", "conn_string"]),
      "未发现 SQLite 持久化路径")
check("有 Fake ChatModel / Fake LLM（无真实 API Key）",
      any(kw in txt for kw in ["Fake", "fake", "preset", "mock", "FakeLLM", "FakeModel"]),
      "未发现 Fake LLM")
check("无硬编码密钥",
      not any(kw in txt.lower() for kw in ["api_key=", "sk-xxxxxxxx", "password="]),
      "疑似硬编码密钥")


# ---------------------------------------------------------------------------
# 2. import + 基础验证
# ---------------------------------------------------------------------------
print("\n🔗 [2] import + LangGraph 基础验证")

sys.path.insert(0, str(ROOT))
try:
    import agent.B17_22.agent_memory as am  # noqa: F401
    check("import agent.B17_22.agent_memory 成功", True)
except Exception as e:
    check("import 成功", False, str(e))
    import traceback
    traceback.print_exc()
    _summary_exit()

# 暴露主类 / 主函数
has_chat = hasattr(am, "MemoryAgent") or callable(getattr(am, "chat", None)) or \
           callable(getattr(am, "run", None)) or callable(getattr(am, "ask", None))
check("暴露 MemoryAgent 类 / chat() / run() / ask() 主入口", has_chat, "未找到")

has_persist = callable(getattr(am, "new_persistent_agent", None)) or \
              callable(getattr(am, "create_persistent", None)) or \
              "sqlite" in txt.lower()
check("暴露持久化 agent 创建函数", has_persist or "sqlite" in txt.lower(), "未找到")


# ---------------------------------------------------------------------------
# 3. 核心验收 1：不同 thread 记忆隔离
# ---------------------------------------------------------------------------
print("\n🧪 [3] 核心验收：不同 thread 记忆隔离")

try:
    # 清掉旧的持久化文件确保干净
    import shutil
    tmp_sqlite = WEEK03 / "_verify_memory.sqlite"
    if tmp_sqlite.exists():
        tmp_sqlite.unlink()

    # 创建持久化 Agent（SqliteSaver）
    agent = am.new_persistent_agent(str(tmp_sqlite)) if callable(getattr(am, "new_persistent_agent", None)) \
        else am.MemoryAgent(str(tmp_sqlite))

    # Thread A: 先打招呼 → 说自己叫张三
    agent.chat("我叫张三", thread_id="thread_A")
    r_a1 = agent.chat("我刚才说我叫什么？", thread_id="thread_A")
    check(f"Thread A 记得：刚才说叫张三（实际 {r_a1}）",
          "张三" in r_a1,
          f"r_a1={r_a1}")

    # Thread B: 问同样的问题 → 应该不知道（隔离）
    r_b1 = agent.chat("我刚才说我叫什么？", thread_id="thread_B")
    check(f"Thread B 隔离：不知道 Thread A 的张三（实际 {r_b1}）",
          "张三" not in r_b1 or "不知道" in r_b1 or "不清楚" in r_b1 or "无法" in r_b1 or "没有提到" in r_b1,
          f"r_b1={r_b1}")

    print(f"     Thread A answer: {r_a1}")
    print(f"     Thread B answer: {r_b1}")

except Exception as e:
    check("Thread 隔离完整执行", False, str(e))
    import traceback
    traceback.print_exc()
    _summary_exit()


# ---------------------------------------------------------------------------
# 4. 核心验收 2：重启可恢复会话
# ---------------------------------------------------------------------------
print("\n♻️  [4] 核心验收：重启可恢复会话")

try:
    # Thread A 已存过 "张三" 了 → 现在重新创建 agent（模拟重启进程）
    agent2 = am.new_persistent_agent(str(tmp_sqlite)) if callable(getattr(am, "new_persistent_agent", None)) \
        else am.MemoryAgent(str(tmp_sqlite))

    r_restart = agent2.chat("我刚才说我叫什么？", thread_id="thread_A")
    check(f"重启恢复：Thread A 依然记得张三（实际 {r_restart}）",
          "张三" in r_restart,
          f"r_restart={r_restart}")

    print(f"     重启后 Thread A answer: {r_restart}")

except Exception as e:
    check("重启恢复完整执行", False, str(e))
    import traceback
    traceback.print_exc()


# 清理 SQLite 文件
if tmp_sqlite.exists():
    tmp_sqlite.unlink()


# ---------------------------------------------------------------------------
# 5. CLI 入口
# ---------------------------------------------------------------------------
print("\n▶️  [5] CLI 入口可执行")

try:
    proc = subprocess.run(
        ["uv", "run", "python", "agent/B17_22/agent_memory.py",
         "--thread-id", "demo_thread", "--message", "我叫李四"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=20,
    )
    combined = proc.stdout + proc.stderr
    check("agent_memory.py CLI 执行无崩溃", proc.returncode == 0,
          f"exit={proc.returncode}")
except subprocess.TimeoutExpired:
    check("CLI 20s 内完成", False, "超时")
except Exception as e:
    check("CLI 可执行", False, str(e))


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()
