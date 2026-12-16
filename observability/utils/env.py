"""
observability/utils/env.py — 环境变量加载封装（python-dotenv）
================================================
功能：
    - 自动加载 .env.local → .env.example（优先级：本地私有 > 占位模板）
    - 提供 get_env() 带类型转换和默认值
遵循：02_spec.md 第 2、3 节 — 密钥统一从 .env.local 读取，禁止硬编码
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

try:
    from dotenv import load_dotenv as _dotenv_load
except ImportError:  # pragma: no cover
    _dotenv_load = None


# ---------------------------------------------------------------------------
# 项目根目录探测（向上遍历找到 pyproject.toml / .env.example 的目录）
# ---------------------------------------------------------------------------
def _find_project_root(start: Optional[Path] = None) -> Path:
    """从 start 路径向上遍历，定位项目根目录（含 pyproject.toml 或 .env.example）。"""
    cursor = Path(start).resolve() if start else Path(__file__).resolve().parent.parent
    for _ in range(10):  # 最多向上 10 层防死循环
        if (cursor / "pyproject.toml").exists() or (cursor / ".env.example").exists():
            return cursor
        parent = cursor.parent
        if parent == cursor:
            break
        cursor = parent
    # 兜底：当前文件父目录的父目录
    return Path(__file__).resolve().parent.parent


_PROJECT_ROOT = _find_project_root()


def load_env() -> Path:
    """按优先级加载环境变量：.env.local > .env.example。

    Returns:
        实际加载的 env 文件路径（若都不存在则返回 .env.example）
    """
    local_env = _PROJECT_ROOT / ".env.local"
    example_env = _PROJECT_ROOT / ".env.example"

    # 1. 先加载 .env.example（占位默认值）
    if example_env.exists() and _dotenv_load is not None:
        _dotenv_load(example_env, override=False)

    # 2. 再加载 .env.local（真实密钥，覆盖占位值）
    target = example_env
    if local_env.exists() and _dotenv_load is not None:
        _dotenv_load(local_env, override=True)
        target = local_env

    return target


# 模块加载时自动执行一次
_loaded = load_env()


def get_env(
    key: str,
    default: Any = None,
    cast: Optional[type] = None,
    required: bool = False,
) -> Any:
    """读取单个环境变量，支持类型转换。

    Args:
        key:      环境变量名
        default:  未设置时的默认值
        cast:     类型转换函数（int / float / bool / str）
        required: 为 True 且变量未设置时抛 ValueError

    Returns:
        转换后的值
    """
    raw = os.environ.get(key)
    if raw is None or raw == "":
        if required:
            raise ValueError(f"环境变量 {key} 未设置（标记为 required）")
        return default

    if cast is None:
        return raw

    if cast is bool:
        return raw.strip().lower() in ("1", "true", "yes", "y", "on")

    try:
        return cast(raw)
    except (ValueError, TypeError) as e:
        raise ValueError(f"环境变量 {key} 值 {raw!r} 无法转换为 {cast.__name__}: {e}") from e
