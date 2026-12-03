"""
verify_b1.py — Task B1 Harness底座初始化 验收脚本
============================================
TDD 红测 → 实现 → 绿测 三阶段判定脚本
运行：uv run python verify_b1.py
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
PASS_COUNT = 0
FAIL_COUNT = 0
FAIL_REASONS: list[str] = []


def check(description: str, condition: bool, detail: str = "") -> None:
    """单条验收项判定，PASS / FAIL 直接输出。"""
    global PASS_COUNT, FAIL_COUNT
    if condition:
        PASS_COUNT += 1
        print(f"  ✅ PASS  {description}")
    else:
        FAIL_COUNT += 1
        FAIL_REASONS.append(f"{description} — {detail}")
        print(f"  ❌ FAIL  {description}   ({detail})")


# ---------------------------------------------------------------------------
# 1. uv init + python 版本锁定 3.11
# ---------------------------------------------------------------------------
print("\n📦 [1] uv init & python 版本锁定")

# 1a. pyproject.toml 必须存在
pyproject = ROOT / "pyproject.toml"
check("pyproject.toml 存在", pyproject.exists(), "文件缺失")

# 1b. .python-version 必须锁定 3.11
pv_file = ROOT / ".python-version"
if pv_file.exists():
    pv_content = pv_file.read_text().strip()
    check(".python-version 锁定 3.11", pv_content.startswith("3.11"),
          f"实际内容: {pv_content}")
else:
    check(".python-version 存在", False, "文件缺失")

# 1c. pyproject.toml 中 python 依赖 >=3.11,<3.12 或类似锁定
if pyproject.exists():
    content = pyproject.read_text()
    check("pyproject.toml 声明 python 3.11",
          bool(re.search(r'python\s*=\s*"[~>=<!]*3\.11', content)),
          "未找到 python 3.11 版本约束")

# 1d. uv 命令可用且能识别项目
result = subprocess.run(["uv", "--version"], capture_output=True, text=True, cwd=str(ROOT))
check("uv CLI 可用", result.returncode == 0, result.stderr.strip() or "uv 不可用")


# ---------------------------------------------------------------------------
# 2. 目录结构与 01_arch_map.md 对齐
# ---------------------------------------------------------------------------
print("\n📁 [2] 目录骨架校验")

expected_dirs = [
    "utils",
    "week01",
    "week02",
    "week03",
    "week04",
    "week05",
    "week06",
    "week07_08",
    "week07_08/project_customer_service",
    "week07_08/project_research_agent",
    "notes",
]

for d in expected_dirs:
    dir_path = ROOT / d
    check(f"目录 {d}/ 存在", dir_path.is_dir(), f"目录缺失: {dir_path}")

# arch_map 中列出的文件也应该存在（有些已存在，有些需新建）
expected_files = [
    ".gitignore",
    ".env.example",
    "README.md",
]
for f in expected_files:
    fpath = ROOT / f
    check(f"文件 {f} 存在", fpath.is_file(), f"文件缺失: {fpath}")


# ---------------------------------------------------------------------------
# 3. .gitignore 规则齐全
# ---------------------------------------------------------------------------
print("\n🚫 [3] .gitignore 规则校验")

gitignore = ROOT / ".gitignore"
if gitignore.exists():
    gi_text = gitignore.read_text()

    required_patterns = [
        # venv / uv
        (r"\.venv", ".venv"),
        (r"__pycache__", "__pycache__"),
        (r"\.env\.local", ".env.local"),
        # 向量库 / sqlite
        (r"chroma", "chroma 向量目录"),
        (r"milvus", "milvus 数据目录"),
        (r"\.sqlite", "sqlite 数据库"),
        (r"\.db", ".db 文件"),
        # 缓存
        (r"\.cache", ".cache"),
        (r"\.ruff_cache", ".ruff_cache"),
        (r"\.mypy_cache", ".mypy_cache"),
        (r"\.pytest_cache", ".pytest_cache"),
        (r"node_modules", "node_modules"),
        # IDE / 系统
        (r"\.DS_Store", ".DS_Store"),
        (r"\.idea", ".idea"),
        (r"\.vscode", ".vscode"),
        (r"\.lock", "uv.lock 或 lock 文件（应忽略或按需检查）"),
    ]

    for pattern, label in required_patterns:
        check(f".gitignore 包含 {label}",
              bool(re.search(pattern, gi_text, re.IGNORECASE)),
              f"未匹配模式: {pattern}")
else:
    # .gitignore 不存在则全部 FAIL
    for _, label in [(None, "所有 .gitignore 规则")]:
        check(f".gitignore 存在", False, "文件缺失")
        break


# ---------------------------------------------------------------------------
# 4. .env.example 占位变量校验
# ---------------------------------------------------------------------------
print("\n🔑 [4] .env.example 占位变量校验")

env_example = ROOT / ".env.example"
if env_example.exists():
    env_text = env_example.read_text()

    required_vars = [
        "LLM_API_KEY",
        "LLM_BASE_URL",
        "LLM_MODEL",
        "VECTOR_DB_TYPE",  # chroma / milvus
        "MILVUS_HOST",
        "MILVUS_PORT",
        "CHROMA_PERSIST_DIR",
        "REDIS_HOST",
        "REDIS_PORT",
        "REDIS_PASSWORD",
    ]

    for var in required_vars:
        check(f".env.example 包含 {var}",
              bool(re.search(rf"^\s*{var}\s*=", env_text, re.MULTILINE)),
              f"变量 {var} 缺失")
else:
    check(".env.example 存在", False, "文件缺失")


# ---------------------------------------------------------------------------
# 5. pyproject.toml 项目名 & 基础配置
# ---------------------------------------------------------------------------
print("\n⚙️  [5] pyproject.toml 基础配置")

if pyproject.exists():
    pt = pyproject.read_text()
    # 项目名
    name_match = re.search(r'name\s*=\s*"([^"]+)"', pt)
    check("项目名称 agent-8w-study",
          name_match is not None and "agent-8w-study" in name_match.group(1),
          f"实际项目名: {name_match.group(1) if name_match else '未找到'}")

    # 必须有 [project] 段
    check("存在 [project] 段", "[project]" in pt, "缺失 [project]")

    # 必须有 [build-system]
    check("存在 [build-system] 段", "[build-system]" in pt, "缺失 [build-system]")
else:
    check("pyproject.toml 存在", False, "文件缺失")


# ---------------------------------------------------------------------------
# 6. README.md 必备章节
# ---------------------------------------------------------------------------
print("\n📖 [6] README.md 必备章节")

readme = ROOT / "README.md"
if readme.exists():
    rm_text = readme.read_text()

    required_sections = [
        (r"项目简介|项目介绍|About", "项目简介"),
        (r"启动流程|快速开始|Quick\s*Start|Getting\s*Started", "启动流程"),
        (r"开发规则|开发指南|Development", "开发规则"),
        (r"分支策略|Git\s*Workflow|分支管理", "分支策略"),
    ]

    for pattern, label in required_sections:
        check(f"README 包含「{label}」章节",
              bool(re.search(pattern, rm_text, re.IGNORECASE)),
              f"未找到 {label}")
else:
    check("README.md 存在", False, "文件缺失")


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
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
