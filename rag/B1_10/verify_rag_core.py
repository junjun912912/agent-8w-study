"""
rag/B1_10/verify_rag_core.py — Task B8 RAG 核心链路 验收脚本
==========================================================
验收项（来自 03_task_backlog.md B8）：
  1. rag_core.py 存在且能 import，暴露 RAGCore 类或 ask() 函数
  2. 文档内问题 → 回答正确（包含 retrieval augmented generation 等关键词）
  3. 文档外问题 → 拒绝编造（说"不知道"/"未在文档中"/"无法回答"）
  4. ask 返回 sources 字段（list[str] / list[dict]）
  5. 无硬编码密钥；函数有 docstring
运行：uv run python rag/B1_10/verify_rag_core.py
"""

from __future__ import annotations

import re
import subprocess
import sys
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


# ---------------------------------------------------------------------------
# 0. 前置：确保 demo.pdf 存在
# ---------------------------------------------------------------------------
print("\n📂 [0] 前置条件检查")

demo_pdf = WEEK01 / "demo.pdf"
if not demo_pdf.exists():
    from verify_load import _make_demo_pdf  # noqa
    _make_demo_pdf(demo_pdf)
check("demo.pdf 存在", demo_pdf.exists())


# ---------------------------------------------------------------------------
# 1. 文件 & 结构
# ---------------------------------------------------------------------------
print("\n📄 [1] rag_core.py 文件与结构")

rc_py = WEEK01 / "rag_core.py"
check("rag/B1_10/rag_core.py 存在", rc_py.is_file(), "文件缺失")

if not rc_py.exists():
    _summary_exit()

txt = rc_py.read_text()

check("rag_core.py 有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")

# 关键组件检查
check("rag_core.py 引用 load_split（PDF 加载 + 切分）",
      any(kw in txt for kw in ["load_split", "recursive_split", "load_pdf"]),
      "未发现 load_split 引用")

check("rag_core.py 引用 vector_store（Chroma 入库 + 检索）",
      any(kw in txt for kw in ["vector_store", "build_vector_store", "from rag.B1_10.vector_store"]),
      "未发现 vector_store 引用")

check("rag_core.py 有 prompt 组装逻辑",
      any(kw in txt for kw in ["prompt", "context", "system", "retriev", "sources"]),
      "未发现 prompt/context 组装")

check("rag_core.py 有 LLM 调用（Fake 或真实）",
      any(kw in txt for kw in ["FakeList", "FakeMessages", "llm", "invoke", "generate"]),
      "未发现 LLM 调用代码")

check("rag_core.py 无硬编码密钥",
      not any(kw in txt.lower() for kw in ["api_key=", "sk-xxxxxxxx", "password="]),
      "疑似硬编码密钥")

check("rag_core.py 有 RAGCore 类或 ask 函数",
      any(kw in txt for kw in ["class RAGCore", "def ask", "def answer", "def query"]),
      "未发现 RAGCore / ask / answer 入口")


# ---------------------------------------------------------------------------
# 2. import + 实例化
# ---------------------------------------------------------------------------
print("\n🔗 [2] import + RAGCore 实例化")

sys.path.insert(0, str(ROOT))
try:
    import rag.B1_10.rag_core as rc  # noqa: F401
    check("import rag.B1_10.rag_core 成功", True)
except Exception as e:
    check("import rag.B1_10.rag_core 成功", False, str(e))
    _summary_exit()

# 找 RAGCore 类 / ask 函数
rag_class = None
rag_func = None
for name in dir(rc):
    if name.startswith("_"):
        continue
    obj = getattr(rc, name)
    if name == "RAGCore":
        rag_class = obj
    elif callable(obj) and name in ("ask", "answer", "run_rag"):
        rag_func = obj

check("暴露 RAGCore 类 / ask() 函数", rag_class is not None or rag_func is not None,
      "未找到 RAGCore 类或 ask() 函数")

if not (rag_class or rag_func):
    _summary_exit()

# 实例化（可能需要传入 demo.pdf）
try:
    if rag_class:
        instance = rag_class(str(demo_pdf))
        check(f"RAGCore({demo_pdf}) 实例化成功", True)
        # 实例要有 ask 方法
        has_ask = hasattr(instance, "ask") and callable(instance.ask)
        check("实例有 ask(question) 方法", has_ask, "未发现 ask 方法")
    else:
        # 用 rag_func，可能需要传 pdf_path
        instance = None
        check("ask 函数可调用", callable(rag_func))
except Exception as e:
    check("RAGCore 实例化成功", False, str(e))
    _summary_exit()


# ---------------------------------------------------------------------------
# 3. 文档内问题 → 回答正确
# ---------------------------------------------------------------------------
print("\n✅ [3] 文档内问题 → 回答正确")

def _call_rag(question: str) -> dict:
    """统一调用 RAG，返回 {answer, sources, raw}。"""
    if rag_class and instance:
        raw = instance.ask(question)
    else:
        raw = rag_func(str(demo_pdf), question)

    # 可能返回 str 或 dict
    if isinstance(raw, dict):
        return {
            "answer": raw.get("answer", raw.get("response", raw.get("content", ""))),
            "sources": raw.get("sources", raw.get("retrieved_docs", raw.get("chunks", []))),
            "raw": raw,
        }
    return {"answer": str(raw), "sources": [], "raw": raw}


question_in_doc = "what is retrieval augmented generation RAG"
try:
    result = _call_rag(question_in_doc)
    answer = result["answer"].lower()
    sources = result["sources"]

    check("RAGCore.ask 有返回值", bool(result["answer"]), "返回空 answer")
    check("答案包含 'retrieval' 关键词",
          "retrieval" in answer or "检索" in answer,
          f"answer 未出现 retrieval/检索：{answer[:120]}")
    check("答案包含 'augmented' 或 'generation' 关键词",
          "augmented" in answer or "generation" in answer or "增强" in answer or "生成" in answer,
          f"answer 未出现 augmented/generation：{answer[:120]}")

    # sources 检查
    check("返回 sources 字段（list）",
          isinstance(sources, list) and len(sources) > 0,
          f"sources={sources}")

    print(f"       → 问题: '{question_in_doc}'")
    print(f"       → 回答预览: {result['answer'][:140]}...")
except Exception as e:
    check("文档内问题回答正确", False, str(e))
    _summary_exit()


# ---------------------------------------------------------------------------
# 4. 文档外问题 → 拒绝编造（backlog 第 2 条验收）
# ---------------------------------------------------------------------------
print("\n⛔ [4] 文档外问题 → 拒绝编造")

question_out_doc = "who invented pizza"
try:
    result_out = _call_rag(question_out_doc)
    answer_out = result_out["answer"].lower()

    # 拒答信号：包含 "不知道" / "not in document" / "无法回答" / "未提及" / "无法从文档" 等
    refuse_keywords = [
        "不知道", "not in document", "not found", "无法回答",
        "未提及", "can't find", "cannot find", "unable to",
        "not enough information", "not sure", "文档中没有",
        "没有相关信息", "outside the scope",
    ]
    is_refuse = any(kw in answer_out for kw in refuse_keywords)

    check("文档外问题触发拒答信号（拒绝编造）", is_refuse,
          f"answer={answer_out[:160]}")

    print(f"       → 问题: '{question_out_doc}'")
    print(f"       → 拒答回答预览: {result_out['answer'][:140]}...")
except Exception as e:
    check("文档外问题正确拒答", False, str(e))


# ---------------------------------------------------------------------------
# 5. CLI 入口
# ---------------------------------------------------------------------------
print("\n▶️  [5] CLI 入口（__main__）可执行")

try:
    proc = subprocess.run(
        ["uv", "run", "python", "rag/B1_10/rag_core.py",
         "--pdf", str(demo_pdf), "--question", "what is RAG"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=60,
    )
    combined = proc.stdout + proc.stderr
    check("rag_core.py CLI 执行无崩溃", proc.returncode == 0,
          f"exit={proc.returncode}, stderr={proc.stderr[:300]}")
    check("CLI 输出包含 RAG 相关回答",
          bool(re.search(r'(retriev|augment|generat|answer|回答)', combined, re.IGNORECASE)),
          f"输出 {len(combined)} 字符，未见 RAG 相关关键词")
except subprocess.TimeoutExpired:
    check("CLI 60s 内完成", False, "超时")
except Exception as e:
    check("CLI 可执行", False, str(e))


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()
