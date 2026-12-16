"""
verify_b2.py — Task B2 基础公共依赖 + 环境校验 + utils 基础 验收脚本
========================================================================
运行：uv run python verify_b2.py
"""

from __future__ import annotations

import importlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
PASS_COUNT = 0
FAIL_COUNT = 0
FAIL_REASONS: list[str] = []


def check(description: str, condition: bool, detail: str = "") -> None:
    """单条验收项判定。"""
    global PASS_COUNT, FAIL_COUNT
    if condition:
        PASS_COUNT += 1
        print(f"  ✅ PASS  {description}")
    else:
        FAIL_COUNT += 1
        FAIL_REASONS.append(f"{description} — {detail}")
        print(f"  ❌ FAIL  {description}   ({detail})")


# ---------------------------------------------------------------------------
# 1. 基础公共依赖已安装
# ---------------------------------------------------------------------------
print("\n📦 [1] 基础公共依赖校验")

required_deps = ["loguru", "dotenv", "pydantic"]

for pkg in required_deps:
    result = subprocess.run(
        ["uv", "pip", "list", "--format", "freeze"],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    installed = pkg in result.stdout.lower()
    check(f"依赖 {pkg} 已安装", installed,
          f"uv pip list 未找到 {pkg}")

# 用 import 再确认一次
for pkg_import, label in [("loguru", "loguru"), ("dotenv", "python-dotenv"), ("pydantic", "pydantic")]:
    try:
        importlib.import_module(pkg_import)
        check(f"import {label} 成功", True)
    except ImportError as e:
        check(f"import {label} 成功", False, str(e))


# ---------------------------------------------------------------------------
# 2. utils/ 基础包结构
# ---------------------------------------------------------------------------
print("\n📁 [2] observability/utils/ 基础包结构")

utils_dir = ROOT / "observability/utils"
check("observability/utils/ 目录存在", utils_dir.is_dir())

init_file = utils_dir / "__init__.py"
check("observability/utils/__init__.py 存在", init_file.is_file(), "Python 包需要 __init__.py")

# utils 应该能被导入
try:
    import utils
    check("import utils 成功", True)
except Exception as e:
    check("import utils 成功", False, str(e))

# utils/__init__.py 中不能硬编码密钥
if init_file.exists():
    text = init_file.read_text().lower()
    check("observability/utils/__init__.py 无硬编码密钥",
          not any(kw in text for kw in ["api_key", "secret", "token", "sk-"]),
          "疑似硬编码密钥")


# ---------------------------------------------------------------------------
# 3. utils/logger.py — loguru 封装
# ---------------------------------------------------------------------------
print("\n🪵 [3] observability/utils/logger.py")

logger_file = utils_dir / "logger.py"
check("observability/utils/logger.py 存在", logger_file.is_file(), "文件缺失")

if logger_file.exists():
    ltext = logger_file.read_text()
    # 必须用 loguru
    check("logger.py 使用 loguru", "from loguru import logger" in ltext or "import loguru" in ltext,
          "未发现 loguru 导入")
    # 统一日志格式
    check("logger.py 有统一日志格式配置",
          "format" in ltext and ("trace_id" in ltext or "<level>" in ltext),
          "未发现 format 配置")
    # 函数要有 docstring
    check("logger.py 函数有 docstring", bool(re.search(r'""".*?"""', ltext, re.DOTALL)),
          "未发现 docstring")


# ---------------------------------------------------------------------------
# 4. utils/env.py — python-dotenv 封装
# ---------------------------------------------------------------------------
print("\n🔑 [4] observability/utils/env.py")

env_file = utils_dir / "env.py"
check("observability/utils/env.py 存在", env_file.is_file(), "文件缺失")

if env_file.exists():
    etext = env_file.read_text()
    # 必须用 python-dotenv
    check("env.py 使用 python-dotenv", "dotenv" in etext.lower(), "未发现 dotenv 导入")
    # 能加载 .env 或 .env.local
    check("env.py 能加载 .env / .env.local",
          ".env" in etext and ("local" in etext or "example" in etext or "load_dotenv" in etext),
          "未发现 env 文件加载逻辑")
    # 禁止硬编码
    check("env.py 无硬编码密钥",
          not any(kw in etext.lower() for kw in ["api_key=", "secret=", "token=", "sk-xxxxxxxx"]),
          "疑似硬编码密钥")


# ---------------------------------------------------------------------------
# 5. utils/sanitize.py — 输入清洗 + prompt 注入防护（AGENTS.md 第8条强制项）
# ---------------------------------------------------------------------------
print("\n🛡️  [5] observability/utils/sanitize.py 输入清洗 & Prompt 注入防护")

sanitize_file = utils_dir / "sanitize.py"
check("observability/utils/sanitize.py 存在", sanitize_file.is_file(), "文件缺失")

if sanitize_file.exists():
    stext = sanitize_file.read_text()
    # 必须有清洗函数
    check("sanitize.py 定义了清洗函数",
          bool(re.search(r'def\s+(sanitize|clean|filter|validate|guard)', stext, re.IGNORECASE)),
          "未发现 sanitize/clean/filter/validate/guard 函数")
    # 必须有 prompt 注入防护关键词
    check("sanitize.py 有 prompt 注入防护逻辑",
          bool(re.search(r'(ignore\s+previous|system\s+prompt|jailbreak|prompt\s*inject|恶意|注入)', stext, re.IGNORECASE)),
          "未发现注入防护关键词（ignore previous/system prompt/jailbreak/注入）")


# ---------------------------------------------------------------------------
# 6. .check_env.py 环境校验脚本
# ---------------------------------------------------------------------------
print("\n✅ [6] .check_env.py 环境校验脚本")

check_env = ROOT / ".check_env.py"
check(".check_env.py 存在", check_env.is_file(), "文件缺失")

if check_env.exists():
    cetext = check_env.read_text()
    # 必须能验证 python 版本 3.11
    check(".check_env.py 校验 python >= 3.11",
          bool(re.search(r'3\.11|sys\.version|version_info', cetext)),
          "未发现 python 版本校验")

    # 必须能验证关键依赖可导入
    check(".check_env.py 校验关键依赖可导入",
          any(kw in cetext for kw in ["import", "try:", "importlib"]),
          "未发现依赖导入校验")

    # 运行 .check_env.py 必须返回 exit code 0 且最后输出 True
    result = subprocess.run(
        ["uv", "run", "python", ".check_env.py"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=60,
    )
    combined = (result.stdout + result.stderr).strip()
    # 验收：返回 True（exit code 0，且 stdout 含 True）
    last_line = combined.splitlines()[-1] if combined else ""
    check("uv run .check_env.py 返回 True",
          result.returncode == 0 and "True" in last_line,
          f"exit={result.returncode}, 末行={last_line!r}")


# ---------------------------------------------------------------------------
# 7. pyproject.toml 依赖声明
# ---------------------------------------------------------------------------
print("\n⚙️  [7] pyproject.toml 依赖声明")

pt = ROOT / "pyproject.toml"
if pt.exists():
    pt_text = pt.read_text()
    for dep in ["loguru", "python-dotenv", "pydantic"]:
        check(f"pyproject.toml 声明依赖 {dep}",
              dep in pt_text,
              f"dependencies 中未找到 {dep}")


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
