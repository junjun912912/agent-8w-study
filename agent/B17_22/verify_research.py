"""
agent/B17_22/verify_research.py — Task B22 Research Agent 验收
=========================================================
验收项（来自 03_task_backlog.md B22）：
  - [ ] 知识库问题走向量检索
  - [ ] 外部问题调用搜索工具
运行：uv run python agent/B17_22/verify_research.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WEEK03 = ROOT / "agent/B17_22"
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
# 0. 前置：week01/demo.pdf + chroma_data 存在
# ---------------------------------------------------------------------------
print("\n📂 [0] 前置条件")

demo_pdf = WEEK01 / "demo.pdf"
check("rag/B1_10/demo.pdf 存在（RAG 知识库）", demo_pdf.exists(), "demo.pdf 缺失")

import os, shutil
chroma_dir = ROOT / "chroma_data"
check("chroma_data 目录存在", chroma_dir.exists(), "chroma_data 目录缺失")


# ---------------------------------------------------------------------------
# 1. research_agent.py 文件 & 结构
# ---------------------------------------------------------------------------
print("\n📄 [1] research_agent.py 文件与结构")

ra_py = WEEK03 / "research_agent.py"
check("agent/B17_22/research_agent.py 存在", ra_py.is_file(), "文件缺失")

if not ra_py.exists():
    _summary_exit()

txt = ra_py.read_text()

check("有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")
check("有 ResearchAgent 类 / ask() 主入口",
      any(kw in txt for kw in ["ResearchAgent", "def ask", "def answer"]),
      "未发现 ResearchAgent / ask")
check("有 Chroma 向量检索组件（复用 week01）",
      any(kw in txt for kw in ["chroma", "vector_store", "Chroma", "FastHash"]),
      "未发现 Chroma 检索")
check("有 FakeSearchTool / 搜索工具组件",
      any(kw in txt for kw in ["FakeSearch", "SearchTool", "搜索", "search", "web"]),
      "未发现搜索工具")
check("有路由 / 意图判断（知识库 vs 外部）",
      any(kw in txt for kw in ["route", "routing", "intent", "is_internal", "is_external", "should_search"]),
      "未发现路由逻辑")
check("返回值包含 source / grounded 字段（标识来自哪条路径）",
      any(kw in txt for kw in ["source", "grounded", "retrieved_by", "来源"]),
      "未发现 source/grounded")
check("无硬编码密钥",
      not any(kw in txt.lower() for kw in ["api_key=", "sk-xxxxxxxx", "password="]),
      "疑似硬编码密钥")


# ---------------------------------------------------------------------------
# 2. import + 基础验证
# ---------------------------------------------------------------------------
print("\n🔗 [2] import + 基础验证")

sys.path.insert(0, str(ROOT))
try:
    import agent.B17_22.research_agent as ra  # noqa: F401
    check("import agent.B17_22.research_agent 成功", True)
except Exception as e:
    check("import 成功", False, str(e))
    import traceback; traceback.print_exc()
    _summary_exit()

# 暴露主入口
has_agent = hasattr(ra, "ResearchAgent")
has_ask = has_agent and callable(getattr(ra.ResearchAgent, "ask", None))
check("暴露 ResearchAgent 类", has_agent, "未找到")


# ---------------------------------------------------------------------------
# 3. 核心验收 1：知识库问题 → 向量检索
# ---------------------------------------------------------------------------
print("\n📚  [3] 核心验收：知识库问题走向量检索")

try:
    agent = ra.ResearchAgent()
    # RAG 知识库（week01 demo.pdf 是 RAG 教程）里的问题
    r1 = agent.ask("retrieval augmented generation 是什么？")
    check("ask() 返回 dict 含 source",
          isinstance(r1, dict) and "source" in r1,
          f"keys={list(r1.keys()) if isinstance(r1, dict) else type(r1)}")

    src = r1.get("source", "")
    answer = str(r1.get("answer", ""))
    check(f"知识库问题 source='vector'（实际 source={src}）",
          "vector" in src.lower() or "rag" in src.lower() or "chroma" in src.lower(),
          f"source={src}, answer={answer[:100]}")
    check("知识库 answer 包含 RAG 关键词",
          bool(re.search(r'RAG|retrieval|augmented|generation', answer, re.IGNORECASE)),
          f"answer={answer[:150]}")

    print(f"     source={src}, answer={answer[:120]}")

except Exception as e:
    check("知识库问题完整执行", False, str(e))
    import traceback; traceback.print_exc()


# ---------------------------------------------------------------------------
# 4. 核心验收 2：外部问题 → 搜索工具
# ---------------------------------------------------------------------------
print("\n🌐  [4] 核心验收：外部问题调用搜索工具")

try:
    # 知识库（RAG 教程）里不可能有：2024 年 GPT-5 发布 / 特斯拉 FSD / 最新 AI 新闻
    agent2 = ra.ResearchAgent()
    r2 = agent2.ask("2024 年 GPT-5 发布了吗？有哪些新能力？")
    check("ask() 返回 dict 含 source",
          isinstance(r2, dict) and "source" in r2, "")

    src2 = r2.get("source", "")
    answer2 = str(r2.get("answer", ""))

    # 外部问题必须路由到搜索工具（search / web）
    check(f"外部问题 source='search'（实际 source={src2}）",
          "search" in src2.lower() or "web" in src2.lower() or "tool" in src2.lower(),
          f"source={src2}  answer={answer2[:100]}")

    # 并且 answer 里要包含搜索返回的内容
    check("搜索 answer 包含 FakeSearchTool 返回的关键词",
          bool(re.search(r'GPT-5|发布|新能力|FakeSearchTool', answer2, re.IGNORECASE)),
          f"answer={answer2[:150]}")

    print(f"     source={src2}, answer={answer2[:120]}")

except Exception as e:
    check("外部问题完整执行", False, str(e))
    import traceback; traceback.print_exc()


# ---------------------------------------------------------------------------
# 5. 边界混合问题：两条路径都查（vector + search 融合）
# ---------------------------------------------------------------------------
print("\n🔀  [5] 边界混合问题验证")

try:
    agent3 = ra.ResearchAgent()
    r3 = agent3.ask("RAG 和 2024 年最新向量数据库有什么关系？")
    src3 = r3.get("source", "")
    # 混合问题可能触发两条路径
    print(f"     source={src3}")
    check("混合问题有 source（不崩溃）", bool(src3), f"source={src3}")
except Exception as e:
    check("混合问题不崩溃", False, str(e))


# ---------------------------------------------------------------------------
# 6. CLI 入口
# ---------------------------------------------------------------------------
print("\n▶️  [6] CLI 入口可执行")

try:
    proc = subprocess.run(
        ["uv", "run", "python", "agent/B17_22/research_agent.py",
         "--query", "retrieval augmented generation 是什么？"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=15,
    )
    combined = proc.stdout + proc.stderr
    check("research_agent.py CLI 执行无崩溃", proc.returncode == 0,
          f"exit={proc.returncode}")
    check("CLI 输出包含 source 关键词",
          bool(re.search(r'source|source:|来源', combined, re.IGNORECASE)),
          f"输出 {len(combined)} 字符")
except subprocess.TimeoutExpired:
    check("CLI 15s 内完成", False, "超时")
except Exception as e:
    check("CLI 可执行", False, str(e))


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()
