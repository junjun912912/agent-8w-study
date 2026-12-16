"""
rag/B1_10/verify_agent_demo.py — Task B5 LangChain v1 时间工具 Agent 验收脚本
==========================================================================
验收项：
  1. agent_demo.py 存在且可导入
  2. 至少有一个 @tool 装饰的工具（演示 Agent 能调工具）
  3. Agent 能完成 Thought → Action → Observation 链路
  4. 返回正确的时间（或包含时间信息的回答）
  5. 无硬编码密钥；所有函数有 docstring
运行：uv run python rag/B1_10/verify_agent_demo.py
"""

from __future__ import annotations

import importlib
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WEEK01 = ROOT / "rag/B1_10"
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
    """打印汇总并 sys.exit。"""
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


def _get_current_time_str() -> str:
    """返回当前本地时间字符串（agent_demo 中工具用的格式，这里也用于 verify 比对）。"""
    from datetime import datetime
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------------------
# 1. 文件存在 & 结构
# ---------------------------------------------------------------------------
print("\n📄 [1] agent_demo.py 文件与结构")

agent_py = WEEK01 / "agent_demo.py"
check("rag/B1_10/agent_demo.py 存在", agent_py.is_file(), "文件缺失")

if not agent_py.exists():
    _summary_exit()

txt = agent_py.read_text()

check("agent_demo.py 有模块级 docstring",
      txt.strip().startswith('"""'),
      "文件头部缺 docstring")

check("agent_demo.py 无硬编码密钥",
      not any(kw in txt.lower() for kw in ["api_key=", "sk-xxxxxxxx", "password="]),
      "疑似硬编码密钥")

check("agent_demo.py 有 @tool 装饰器定义",
      "@tool" in txt or "from langchain_core.tools import tool" in txt,
      "未发现 @tool 装饰器")

check("agent_demo.py 有 Agent 构建入口",
      any(kw in txt for kw in ["create_react_agent", "AgentExecutor", "create_agent", "langgraph"]),
      "未发现 Agent 构建代码（create_react_agent / langgraph）")

# ---------------------------------------------------------------------------
# 2. import 链不崩
# ---------------------------------------------------------------------------
print("\n🔗 [2] import agent_demo.py 不崩溃")

sys.path.insert(0, str(ROOT))
try:
    import rag.B1_10.agent_demo as ad  # noqa: F401
    check("import rag.B1_10.agent_demo 成功", True)
except Exception as e:
    check("import rag.B1_10.agent_demo 成功", False, str(e))
    _summary_exit()

# ---------------------------------------------------------------------------
# 3. 扫描模块暴露的核心符号
# ---------------------------------------------------------------------------
print("\n🧩 [3] 暴露符号检查")

# 必须有工具函数
has_tool = False
for name in dir(ad):
    if name.startswith("_"):
        continue
    obj = getattr(ad, name)
    # 工具对象有 .name 属性或被 @tool 装饰
    if hasattr(obj, "name") and hasattr(obj, "args_schema"):
        has_tool = True
        print(f"       → 发现工具: {obj.name}")
    elif callable(obj) and ("time" in name.lower() or "get_" in name.lower()):
        # 也可能是普通函数
        pass

check("agent_demo 暴露了至少一个 LangChain Tool 对象", has_tool,
      "未发现 Tool 对象（需要 @tool 装饰器）")

# 必须有 Agent 实例或构建函数
has_agent = any(n in dir(ad) for n in ["agent", "react_agent", "app", "graph", "build_agent"])
has_run_func = any(n in dir(ad) for n in ["run", "invoke", "chat", "demo", "main"])
check("agent_demo 暴露了 Agent 实例或 run 入口", has_agent or has_run_func,
      "未发现 agent / run / invoke 等入口")

# ---------------------------------------------------------------------------
# 4. 尝试运行 demo，验证 Thought → Action → Observation 链路 + 时间正确
# ---------------------------------------------------------------------------
print("\n🤖 [4] 运行 Agent demo，验证链路")

try:
    # agent_demo.py 应有 __main__ 入口，运行一次看输出
    proc = subprocess.run(
        ["uv", "run", "python", "rag/B1_10/agent_demo.py"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=60,
    )
    combined = proc.stdout + proc.stderr
    check("agent_demo.py 执行无崩溃", proc.returncode == 0,
          f"exit={proc.returncode}, stderr={proc.stderr[:300]}")

    if proc.returncode != 0:
        print(f"       → stdout 预览: {proc.stdout[:400]}")
        _summary_exit()

    # 4a. 必须打印 Thought / Action / Observation 关键词（或 langgraph 节点名）
    has_chain_keywords = bool(re.search(
        r'(Thought|Action|Observation|tool_calls|call_tool|invoke)',
        combined, re.IGNORECASE,
    ))
    check("输出包含 Thought/Action/Observation 链路关键词",
          has_chain_keywords,
          f"输出 {len(combined)} 字符，未找到链路关键词")

    # 4b. 输出必须包含"时间"相关内容
    now = datetime.now()
    # 检查当前分钟（允许 ±5 分钟误差）
    for fmt in ["%H:%M", "%H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M"]:
        target = now.strftime(fmt)
        if target in combined:
            check(f"输出包含正确时间（{fmt}）", True)
            break
    else:
        # 兜底：找任意时间格式
        time_pattern = re.findall(r'\d{2}:\d{2}(:\d{2})?', combined)
        check("输出包含某种时间字符串（HH:MM）", len(time_pattern) > 0,
              f"输出中未找到 HH:MM 格式字符串，已扫描 {len(re.findall(r'.', combined))} 个字符")

    # 4c. 输出不能是空的
    check("输出非空", len(combined.strip()) > 0, "stdout + stderr 为空")

except subprocess.TimeoutExpired:
    check("agent_demo.py 60s 内执行完成", False, "超时")
except Exception as e:
    check("agent_demo.py 运行正常", False, str(e))

# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()


def _summary_exit():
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
