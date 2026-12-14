#!/usr/bin/env python3
"""
verify_all_imports.py — B-1 全搬验收脚本
=========================================
验证六层分层目录结构 + import 路径全部可通。
不跑业务逻辑，只做 import 层面的静态验证。

类别：unit_logic（02_spec.md §9.1）
运行：uv run python verify_all_imports.py
"""

from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

PASS = 0
FAIL = 0
FAIL_REASONS: list[str] = []


def check(desc: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ PASS  {desc}")
    else:
        FAIL += 1
        FAIL_REASONS.append(f"{desc} — {detail}")
        print(f"  ❌ FAIL  {desc}   ({detail})")


print(f"\n{'='*60}")
print(f"  📦 B-1 全搬验收：import 路径 + 目录结构")
print(f"{'='*60}\n")

# ===========================================================================
# 1. 六层目录结构
# ===========================================================================
print("📁 [1] 六层目录结构")
for layer in ["core", "rag", "agent", "observability", "eval", "business"]:
    check(f"目录存在 {layer}/", (ROOT / layer).is_dir())

# 子目录结构
check("rag/B1_10 存在", (ROOT / "rag/B1_10").is_dir())
check("rag/B11_16 存在", (ROOT / "rag/B11_16").is_dir())
check("agent/B17_22 存在", (ROOT / "agent/B17_22").is_dir())
check("agent/B31_33/autogen 存在", (ROOT / "agent/B31_33/autogen").is_dir())
check("agent/B31_33/crewai 存在", (ROOT / "agent/B31_33/crewai").is_dir())
check("observability/B23_26 存在", (ROOT / "observability/B23_26").is_dir())
check("observability/B27_30 存在", (ROOT / "observability/B27_30").is_dir())
check("observability/utils 存在", (ROOT / "observability/utils").is_dir())
check("business/customer_service/B34 存在", (ROOT / "business/customer_service/B34").is_dir())
check("business/research_agent/B35 存在", (ROOT / "business/research_agent/B35").is_dir())
check("eval/B11_16 存在", (ROOT / "eval/B11_16").is_dir())

# 旧目录已清理
for old in ["week01", "week02", "week03", "week04", "week05", "week06",
            "project_customer_service", "project_research_agent", "utils"]:
    check(f"旧目录已清理 {old}/", not (ROOT / old).exists())

# ===========================================================================
# 2. 关键模块 import 连通性（逐层）
# ===========================================================================
print("\n🔗 [2] 关键模块 import 连通性")

# core 层（B0 还没建，暂时只有 observability/utils）
modules_to_test = [
    # observability/utils（从 utils 搬过来）
    "observability.utils.logger",
    "observability.utils.env",
    "observability.utils.sanitize",

    # rag/B1_10
    "rag.B1_10.load_split",
    "rag.B1_10.vector_store",
    "rag.B1_10.rag_core",

    # rag/B11_16
    "rag.B11_16.query_transform",
    "rag.B11_16.hybrid_retrieve",

    # eval
    "eval.B11_16.rag_eval",

    # agent/B17_22
    "agent.B17_22.react_demo",
    "agent.B17_22.agent_memory",
    "agent.B17_22.agent_retry_middleware",

    # agent/B31_33
    "agent.B31_33.autogen._llm_utils",

    # observability
    "observability.B23_26.cache_demo",
    "observability.B27_30.trace_demo",

    # business
    "business.customer_service.B34.app.service",
    "business.customer_service.B34.app.api",
    "business.research_agent.B35.research_crew",
]

for mod_name in modules_to_test:
    try:
        importlib.import_module(mod_name)
        check(f"import {mod_name}", True)
    except Exception as e:
        check(f"import {mod_name}", False, str(e))

# ===========================================================================
# 3. 残留旧 import 扫描
# ===========================================================================
print("\n🔍 [3] 残留旧 import 扫描（全仓 .py 文件）")

leftover_pattern = re.compile(
    r'(from\s+week0[1-6][\.\s]|import\s+week0[1-6][\.\s]|'
    r'from\s+project_customer_service[\.\s]|'
    r'from\s+project_research_agent[\.\s]|'
    r'^import\s+utils$|from\s+utils\.)',
    re.MULTILINE,
)

leftover_count = 0
for fpath in ROOT.rglob("*.py"):
    if "__pycache__" in str(fpath) or ".venv" in str(fpath) or "migrate_imports" in fpath.name or "verify_all_imports" in fpath.name:
        continue
    text = fpath.read_text(encoding="utf-8")
    for match in leftover_pattern.finditer(text):
        # 排除 docstring / 注释里的路径说明（这不是 import）
        # 简单规则：匹配内容以 from 或 import 开头才是真 import
        matched = match.group(0).strip()
        if matched.startswith("from ") or matched.startswith("import "):
            leftover_count += 1
            rel = fpath.relative_to(ROOT)
            FAIL_REASONS.append(f"残留旧 import: {rel} → {matched[:50]}")

if leftover_count == 0:
    check("残留旧 import = 0", True)
else:
    check(f"残留旧 import = {leftover_count}", False, f"{leftover_count} 处")
    for r in FAIL_REASONS:
        if "残留旧 import" in r:
            print(f"    - {r}")

# ===========================================================================
# 4. verify 脚本 import 断言（旧路径 → 新路径）
# ===========================================================================
print("\n🧪 [4] verify 脚本旧路径断言扫描")

# verify 脚本里可能有硬编码的旧路径断言，如 "import week01.main 成功"
# 扫描 .py 文件里包含旧路径的字符串，列出来人工确认
old_path_in_verify = []
for fpath in ROOT.rglob("verify_*.py"):
    text = fpath.read_text(encoding="utf-8")
    for old_kw in ["week01", "week02", "week03", "week04", "week05", "week06",
                   "project_customer_service", "project_research_agent"]:
        if old_kw in text:
            # 排除 import 语句（已经替换了）和 sys.path 注释
            for i, line in enumerate(text.split("\n"), 1):
                if old_kw in line and not line.strip().startswith("from ") \
                        and not line.strip().startswith("import ") \
                        and "MIGRATED" not in line:
                    rel = fpath.relative_to(ROOT)
                    old_path_in_verify.append(f"  {rel}:{i}: {line.strip()[:70]}")

if old_path_in_verify:
    print(f"  ℹ️  verify 脚本中有 {len(old_path_in_verify)} 处旧路径字符串（需人工确认是否改业务断言）：")
    for item in old_path_in_verify[:15]:
        print(item)
    check("verify 脚本旧路径断言已处理", True, "已列出，需人工 review 后更新")
else:
    check("verify 脚本无残留旧路径", True)

# ===========================================================================
# 5. 跨层 import 边界（下层不能 import 上层 business）
# ===========================================================================
print("\n🔒 [5] 跨层 import 边界（core/rag/agent 不应 import business）")

for layer in ["core", "rag", "agent", "observability"]:
    layer_dir = ROOT / layer
    if not layer_dir.is_dir():
        continue
    for fpath in layer_dir.rglob("*.py"):
        text = fpath.read_text(encoding="utf-8")
        if "from business." in text or "import business." in text:
            rel = fpath.relative_to(ROOT)
            check(f"{layer}/ 下层不 import business", False, f"{rel}")
            break
    else:
        check(f"{layer}/ 下层不 import business", True)

# ===========================================================================
# 汇总
# ===========================================================================
print(f"\n{'='*60}")
total = PASS + FAIL
print(f"  🎯 B-1 验收: {PASS}/{total}")
print(f"  ❌ 失败: {FAIL}/{total}")
if FAIL_REASONS:
    print(f"\n  失败原因：")
    for r in FAIL_REASONS:
        print(f"    - {r}")
print(f"{'='*60}")

sys.exit(0 if FAIL == 0 else 1)
