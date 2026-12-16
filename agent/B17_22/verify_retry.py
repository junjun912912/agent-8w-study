"""
agent/B17_22/verify_retry.py — Task B21 工具异常重试 + 致命错误友好返回 验收
=====================================================================
验收项（来自 03_task_backlog.md B21）：
  - [ ] 可重试错误自动重试
  - [ ] 致命错误友好返回
运行：uv run python agent/B17_22/verify_retry.py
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
print("\n📄 [1] agent_retry_middleware.py 文件与结构")

arm_py = WEEK03 / "agent_retry_middleware.py"
check("agent/B17_22/agent_retry_middleware.py 存在", arm_py.is_file(), "文件缺失")

if not arm_py.exists():
    _summary_exit()

txt = arm_py.read_text()

check("有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")
check("有 RetryableError / FatalError 自定义异常",
      any(kw in txt for kw in ["RetryableError", "FatalError", "class.*Error"]),
      "未发现自定义异常")
check("有 classify / 分类重试/致命错误",
      any(kw in txt for kw in ["classify", "is_retryable", "RetryableError", "FatalError"]),
      "未发现分类逻辑")
check("有 retry_tool 装饰器（@retry_tool / decorator / wraps）",
      any(kw in txt for kw in ["retry_tool", "decorator", "@wraps", "functools.wraps"]),
      "未发现装饰器")
check("有指数退避（backoff / sleep / delay）",
      any(kw in txt for kw in ["backoff", "sleep", "delay", "指数", "exponential"]),
      "未发现退避")
check("有友好返回字段（user_message / friendly / safe_return）",
      any(kw in txt for kw in ["friendly", "user_message", "safe_return", "友好"]),
      "未发现友好返回")
check("无硬编码密钥",
      not any(kw in txt.lower() for kw in ["api_key=", "sk-xxxxxxxx", "password="]),
      "疑似硬编码密钥")


# ---------------------------------------------------------------------------
# 2. import + 基础验证
# ---------------------------------------------------------------------------
print("\n🔗 [2] import + 基础验证")

sys.path.insert(0, str(ROOT))
try:
    import agent.B17_22.agent_retry_middleware as arm  # noqa: F401
    check("import 成功", True)
except Exception as e:
    check("import 成功", False, str(e))
    _summary_exit()

# 暴露关键符号
has_retryable = hasattr(arm, "RetryableError") or hasattr(arm, "RetryError")
has_fatal = hasattr(arm, "FatalError") or hasattr(arm, "FatalException")
has_decorator = callable(getattr(arm, "retry_tool", None)) or callable(getattr(arm, "with_retry", None))
check("暴露 RetryableError", has_retryable, "未找到")
check("暴露 FatalError", has_fatal, "未找到")
check("暴露 retry_tool / with_retry 装饰器", has_decorator, "未找到")

# 直接测试 classify
retry_cls = getattr(arm, "RetryableError", None)
fatal_cls = getattr(arm, "FatalError", None)
classify = getattr(arm, "classify_exception", None) or getattr(arm, "classify", None)
if retry_cls and fatal_cls and classify:
    r1 = classify(retry_cls("网络超时"))
    r2 = classify(fatal_cls("认证失败"))
    check(f"classify(RetryableError) → retry（实际 {r1}）",
          "retry" in str(r1).lower() or "retry" in str(r1),
          f"classify returned {r1}")
    check(f"classify(FatalError) → fatal（实际 {r2}）",
          "fatal" in str(r2).lower() or "fatal" in str(r2),
          f"classify returned {r2}")


# ---------------------------------------------------------------------------
# 3. 核心验收 1：可重试错误自动重试
# ---------------------------------------------------------------------------
print("\n🔄  [3] 核心验收：可重试错误自动重试")

try:
    decorator = callable(getattr(arm, "retry_tool", None)) and getattr(arm, "retry_tool", None) or \
                getattr(arm, "with_retry", None)
    RetryableE = getattr(arm, "RetryableError", None)
    FatalE = getattr(arm, "FatalError", None)

    if decorator and RetryableE:
        attempt_counter = {"count": 0}

        @decorator(max_retries=3, backoff_factor=0.01)  # 用 0.01 加速测试
        def flaky_tool():
            """前 2 次抛 RetryableError，第 3 次成功。"""
            attempt_counter["count"] += 1
            if attempt_counter["count"] < 3:
                raise RetryableE(f"第 {attempt_counter['count']} 次调用失败，网络超时")
            return "成功！数据已获取"

        result = flaky_tool()
        check(f"可重试工具：第 {attempt_counter['count']} 次尝试后成功（预期 3）",
              attempt_counter["count"] == 3,
              f"实际尝试次数={attempt_counter['count']}")
        check(f"成功返回预期值（'成功！数据已获取'）",
              "成功" in str(result),
              f"result={result}")
    else:
        check("装饰器 + RetryableError 暴露", False, "未找到")

except Exception as e:
    check("可重试完整执行", False, str(e))
    import traceback; traceback.print_exc()


# ---------------------------------------------------------------------------
# 4. 核心验收 2：致命错误友好返回
# ---------------------------------------------------------------------------
print("\n🛡️  [4] 核心验收：致命错误友好返回")

try:
    decorator = callable(getattr(arm, "retry_tool", None)) and getattr(arm, "retry_tool", None) or \
                getattr(arm, "with_retry", None)
    FatalE = getattr(arm, "FatalError", None)

    if decorator and FatalE:
        @decorator(max_retries=3, backoff_factor=0.01)
        def fatal_tool():
            """第一次就抛致命错误 → 不能重试。"""
            raise FatalE("API Key 认证失败")

        result = fatal_tool()
        result_str = str(result)

        check("致命错误直接友好返回（不重试）",
              any(kw in result_str for kw in ["认证", "失败", "错误", "无法", "❌", "⚠️", "友好"]),
              f"result={result_str[:100]}")

        # 不能是异常崩溃
        check("致命错误结果不含 traceback / stack（无崩溃）",
              "Traceback" not in result_str and "line" not in result_str.lower()[:30],
              f"result={result_str[:80]}")

        print(f"     → 友好返回: {result_str[:100]}")

    else:
        check("致命错误路径存在", False, "未找到装饰器/FatalError")

except Exception as e:
    check("致命错误友好返回（无崩溃）", False, str(e))


# ---------------------------------------------------------------------------
# 5. CLI 入口
# ---------------------------------------------------------------------------
print("\n▶️  [5] CLI 入口可执行")

try:
    proc = subprocess.run(
        ["uv", "run", "python", "agent/B17_22/agent_retry_middleware.py"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=15,
    )
    combined = proc.stdout + proc.stderr
    check("CLI 执行无崩溃", proc.returncode == 0, f"exit={proc.returncode}")
    check("CLI 输出包含重试 / retry / fatal / 友好 关键词",
          bool(re.search(r'retry|重试|fatal|致命|友好|Retryable|Fatal', combined, re.IGNORECASE)),
          f"输出 {len(combined)} 字符")
except subprocess.TimeoutExpired:
    check("CLI 15s 内完成", False, "超时")
except Exception as e:
    check("CLI 可执行", False, str(e))


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()
