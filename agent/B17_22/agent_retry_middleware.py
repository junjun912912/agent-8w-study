"""
agent/B17_22/agent_retry_middleware.py — Task B21 工具异常重试 + 致命错误友好返回
============================================================================
核心能力（backlog 双验收项）：
    1. ✅ 可重试错误自动重试（网络超时/5xx/连接断）
    2. ✅ 致命错误友好返回（认证失败/4xx/语法错误）

架构：
    RetryableError / FatalError 自定义异常
    classify_exception(e)   → "retry" / "fatal"
    @retry_tool(max_retries, backoff_factor) 装饰器
    指数退避: delay = backoff_factor * (2 ** attempt)
    重试耗尽 → 友好返回 SafeReturn(ok=False, error, user_message)

设计说明：
    - 参考 Tenacity 库的经典分类策略，但保持纯 Python 零依赖
    - 致命错误不重试，直接返回友好字典（不抛异常，不崩溃）
运行：uv run python agent/B17_22/agent_retry_middleware.py
"""

from __future__ import annotations

import argparse
import functools
import time
import traceback
from typing import Any, Callable, Dict, Optional, Tuple


# ===========================================================================
# Step 1：自定义异常（可重试 vs 致命）
# ===========================================================================
class RetryableError(Exception):
    """可重试错误：网络超时 / 5xx / 连接断开 / 临时资源不足。

    工具可以自动重试 N 次，每次间隔指数退避。
    """

    def __init__(self, message: str, context: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.context = context or {}


class FatalError(Exception):
    """致命错误：认证失败 / 4xx / 参数非法 / 权限不足。

    工具**不应该**重试，直接友好返回给用户。
    """

    def __init__(self, message: str, context: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.context = context or {}


# ===========================================================================
# Step 2：异常分类器（统一入口）
# ===========================================================================
def classify_exception(exc: Exception) -> str:
    """把任意异常分类为 'retry' / 'fatal'。

    分类规则：
        - RetryableError → retry
        - FatalError     → fatal
        - OSError（网络/系统）→ retry
        - TimeoutError → retry
        - ValueError / TypeError / KeyError → fatal（参数错了重试没用）
        - 其他 → retry（保守策略，除非明确是致命的）
    """
    if isinstance(exc, RetryableError):
        return "retry"
    if isinstance(exc, FatalError):
        return "fatal"

    # 标准库异常分类
    retry_types = (OSError, TimeoutError, ConnectionError,
                   ConnectionRefusedError, ConnectionResetError,
                   TimeoutError)
    fatal_types = (ValueError, TypeError, KeyError, AttributeError,
                  ZeroDivisionError, MemoryError, NotImplementedError)

    if isinstance(exc, retry_types):
        return "retry"
    if isinstance(exc, fatal_types):
        return "fatal"

    # 默认：保守重试（其他异常也可能是临时问题）
    return "retry"


# ===========================================================================
# Step 3：retry_tool 装饰器
# ===========================================================================
class SafeReturn:
    """安全返回值：工具调用的统一结果格式（成功 / 友好失败）。"""

    def __init__(self, ok: bool, result: Any = None, error: Optional[str] = None,
                 user_message: Optional[str] = None, retries: int = 0):
        self.ok = ok
        self.result = result
        self.error = error
        self.user_message = user_message
        self.retries = retries

    def __repr__(self) -> str:
        if self.ok:
            return f"SafeReturn(ok=True, result={self.result!r})"
        return f"SafeReturn(ok=False, error={self.error!r}, user_message={self.user_message!r}, retries={self.retries})"

    def __str__(self) -> str:
        if self.ok:
            return f"✅ 成功: {self.result}"
        return f"❌ {self.user_message or self.error}"


def retry_tool(max_retries: int = 3, backoff_factor: float = 1.0, verbose: bool = True):
    """工具重试装饰器（指数退避 + 致命错误友好返回）。

    Args:
        max_retries:    最大重试次数（默认 3）
        backoff_factor: 退避基数（秒），实际 delay = factor * 2^attempt
        verbose:        True 时打印每次重试日志
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> SafeReturn:
            """重试执行工具函数，返回 SafeReturn。"""
            last_exception: Optional[Exception] = None
            total_retries = 0

            for attempt in range(max_retries + 1):
                try:
                    # 第 attempt 次尝试（attempt=0 是首次，attempt>0 是重试）
                    result = func(*args, **kwargs)
                    if attempt > 0 and verbose:
                        print(f"  🔁 [{func.__name__}] 第 {attempt} 次重试后成功！")
                    return SafeReturn(ok=True, result=result, retries=total_retries)

                except Exception as e:
                    category = classify_exception(e)
                    last_exception = e

                    if category == "fatal":
                        # 致命错误：**不重试**，直接友好返回
                        if verbose:
                            print(f"  ⛔ [{func.__name__}] 致命错误（{type(e).__name__}），不重试")
                        return SafeReturn(
                            ok=False,
                            error=str(e),
                            user_message=f"工具 [{func.__name__}] 遇到致命错误，无法继续：{e}",
                            retries=total_retries,
                        )

                    # retry 类错误
                    if attempt >= max_retries:
                        # 重试耗尽
                        if verbose:
                            print(f"  🔴 [{func.__name__}] 已达最大重试 {max_retries} 次，放弃")
                        return SafeReturn(
                            ok=False,
                            error=str(e),
                            user_message=f"工具 [{func.__name__}] 已重试 {max_retries} 次仍然失败，请稍后再试。",
                            retries=total_retries,
                        )

                    # 指数退避
                    delay = backoff_factor * (2 ** attempt)
                    total_retries = attempt + 1
                    if verbose:
                        print(f"  🔄 [{func.__name__}] 第 {attempt + 1}/{max_retries} 次重试"
                              f"（原因: {type(e).__name__}: {e}），等待 {delay:.2f}s...")
                    time.sleep(delay)

            # 理论上不会走到这里
            return SafeReturn(ok=False, error="unreachable", retries=total_retries)

        return wrapper
    return decorator


# ===========================================================================
# Step 4：演示工具（用于 verify + CLI）
# ===========================================================================
class DemoTools:
    """演示用的工具集：可重试的 / 致命的 都有。"""

    def __init__(self):
        self._flaky_count = 0

    # --- 演示 1：可重试的 flaky 工具 ---
    @retry_tool(max_retries=3, backoff_factor=0.01)  # 0.01s 快速退避，测试用
    def flaky_network_tool(self, query: str) -> str:
        """模拟网络不稳定的 API：前几次超时，后面成功。"""
        self._flaky_count += 1
        if self._flaky_count < 3:
            raise RetryableError(f"网络请求超时（第 {self._flaky_count} 次调用）")
        return f"✅ 工具执行成功：查询 '{query}' 返回了 5 条结果"

    def call_flaky(self, query: str) -> SafeReturn:
        """统一入口：封装 flaky 工具，返回 SafeReturn。"""
        self._flaky_count = 0  # 重置计数
        return self.flaky_network_tool(query)

    # --- 演示 2：致命错误工具 ---
    @retry_tool(max_retries=3, backoff_factor=0.01)
    def auth_fatal_tool(self, api_key: str) -> str:
        """模拟 API Key 认证失败（致命错误，**不应该重试**）。"""
        if not api_key or api_key == "invalid":
            raise FatalError(f"API Key 认证失败: {api_key}")
        return f"✅ 认证通过"

    # --- 演示 3：真正需要重试耗尽的 ---
    @retry_tool(max_retries=2, backoff_factor=0.01)
    def always_fail_tool(self) -> str:
        """永远抛 RetryableError，演示重试耗尽后的友好返回。"""
        raise RetryableError("服务端持续返回 503 Service Unavailable")


# ===========================================================================
# Step 5：CLI 入口
# ===========================================================================
def run_demo() -> None:
    """完整演示：3 种场景 + 友好返回打印。"""
    print("=" * 60)
    print("  🛡️  Task B21 Retry Middleware Demo")
    print("=" * 60)

    tools = DemoTools()

    # --- 场景 1：可重试成功 ---
    print("\n" + "-" * 60)
    print("  📌 场景 1：可重试错误 → 自动重试后成功")
    print("-" * 60)
    r1 = tools.call_flaky("查订单列表")
    print(f"  结果: {r1}")
    print(f"  ok={r1.ok}, retries={r1.retries}")

    # --- 场景 2：致命错误友好返回 ---
    print("\n" + "-" * 60)
    print("  📌 场景 2：致命错误 → 不重试，直接友好返回")
    print("-" * 60)
    r2 = tools.auth_fatal_tool("invalid")
    print(f"  结果: {r2}")
    print(f"  ok={r2.ok}, error={r2.error}")

    # --- 场景 3：重试耗尽友好返回 ---
    print("\n" + "-" * 60)
    print("  📌 场景 3：持续可重试错误 → 耗尽后友好返回")
    print("-" * 60)
    r3 = tools.always_fail_tool()
    print(f"  结果: {r3}")
    print(f"  ok={r3.ok}, retries={r3.retries}")

    print("\n" + "=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Retry Middleware Demo")
    args = parser.parse_args()
    run_demo()
