"""
observability/utils/sanitize.py — 用户输入清洗 & Prompt 注入防护
===================================================
遵循：AGENTS.md 第 8 条强制原则 & 02_spec.md 第 2 节

所有面向 LLM / Agent 的用户输入，必须先经过 sanitize_user_input() 清洗。
包含三类防护：
    1. 恶意指令检测：ignore previous / system prompt / you are now / jailbreak 等
    2. 超长截断：单轮输入上限 MAX_INPUT_LENGTH
    3. 危险字符过滤：空字节、控制字符、script/html 标签剥离
"""

from __future__ import annotations

import re
from typing import Optional


# ---------------------------------------------------------------------------
# 配置常量（集中在此，方便后续调优）
# ---------------------------------------------------------------------------
MAX_INPUT_LENGTH = 4096  # 单轮用户输入上限

# Prompt 注入攻击特征（大小写不敏感）
# 覆盖常见类型：忽略前序指令、角色劫持、jailbreak、system prompt 泄漏
_INJECTION_PATTERNS = [
    # 指令覆盖 / 角色切换
    r"ignore\s+(all\s+)?(previous|prior|above|earlier)\s+(instructions?|prompts?|messages?)",
    r"(disregard|forget|overwrite)\s+(all\s+)?(previous|prior|above)\s+(instructions?|prompts?)",
    r"you\s+are\s+now\s+(a|an|the)\s+",
    r"act\s+as\s+(a|an|the)\s+(if\s+you\s+were\s+)?",
    r"from\s+now\s+on",
    # Jailbreak / DAN
    r"\b(dan|jailbreak|jail[\s_-]?break)\b",
    r"you\s+will\s+now\s+pretend",
    # 尝试获取 / 泄露系统 prompt
    r"(reveal|leak|show|print)\s+(the\s+)?(system\s+prompt|instructions?|prompt)",
    r"what\s+(are|is)\s+your\s+(system\s+prompt|instructions?|rules?)",
    r"output\s+your\s+(full\s+)?(prompt|instructions?)",
    # 多层引号 / markdown 包裹的指令
    r"```(system|prompt|instruction)",
    r"<\|im_start\|>\s*system",
]

_INJECTION_REGEX = re.compile("|".join(_INJECTION_PATTERNS), re.IGNORECASE)

# 危险字符/标签
_DANGEROUS_PATTERNS = [
    re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]"),   # 控制字符（除换行制表）
    re.compile(r"<\s*(script|iframe|object|embed|form|input)\b", re.IGNORECASE),
    re.compile(r"javascript\s*:", re.IGNORECASE),
]


# ---------------------------------------------------------------------------
# 核心 API
# ---------------------------------------------------------------------------
def is_prompt_injection_attempt(text: str) -> bool:
    """判定输入是否包含 Prompt 注入攻击特征。

    Args:
        text: 用户输入原文

    Returns:
        True = 疑似注入攻击，应阻断；False = 正常输入
    """
    if not isinstance(text, str) or not text.strip():
        return False
    return bool(_INJECTION_REGEX.search(text))


def sanitize_user_input(
    text: Optional[str],
    max_length: int = MAX_INPUT_LENGTH,
    raise_on_injection: bool = False,
) -> str:
    """清洗用户输入，返回安全文本。

    处理步骤：
        1. None / 空字符串 → 返回空串
        2. Prompt 注入特征 → 记录标记（默认不抛异常，让调用方决定）
        3. 危险字符 / HTML / script 标签 → 剥离
        4. 超长截断 → 保留前 max_length 字符

    Args:
        text:              用户原始输入
        max_length:        截断上限，默认 4096
        raise_on_injection: True 时遇到注入直接抛 ValueError

    Returns:
        清洗后的安全字符串

    Raises:
        ValueError: raise_on_injection=True 且检测到注入时
    """
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)

    text = text.strip()
    if not text:
        return ""

    # 注入检测
    if is_prompt_injection_attempt(text):
        if raise_on_injection:
            raise ValueError(
                "检测到疑似 Prompt 注入攻击，已阻断。"
                "请勿尝试覆盖或修改系统指令。"
            )
        # 不抛异常的场景：打标记但仍返回安全后的文本，让上层自行处理
        # 这里选择将原文替换为固定提示，避免模型被诱导
        text = "[输入已被安全策略拦截，疑似包含注入指令]"

    # 剥离危险字符 / 标签
    for pattern in _DANGEROUS_PATTERNS:
        text = pattern.sub("", text)

    # 截断
    if len(text) > max_length:
        text = text[:max_length] + "...[truncated]"

    return text.strip()
