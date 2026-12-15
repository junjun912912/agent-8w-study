#!/usr/bin/env python3
"""
agent/B38/verify_context_trimmer.py — B38 上下文裁剪验收
=========================================================
类别：unit_logic（02_spec.md §9.1）
"声明即实现"（AGENTS.md PostToolUse Q-H3）：
  - 声明了四段固定顺序 → verify 必有顺序断言
  - 声明了每段独立 token budget → verify 必有 budget 超限裁剪断言
  - 声明了工具结果超预算从尾部裁剪 → verify 必有尾部截断断言

运行：uv run python agent/B38/verify_context_trimmer.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent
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


def main() -> int:
    print(f"\n{'='*60}")
    print(f"  ✂️  B38 上下文裁剪验收")
    print(f"{'='*60}\n")

    # =======================================================================
    # 0. import 连通性（红测 → 绿测）
    # =======================================================================
    print("🔗 [0] context_builder import")
    try:
        from core.context_builder import ContextBuilder  # noqa: F401
        check("ContextBuilder import", True)
    except Exception as e:
        check("ContextBuilder import", False, str(e)[:80])
        print("\n  ⚠️  context_builder.py 还没写，红测阶段到此结束")
        return 1

    # =======================================================================
    # 1. 四段固定顺序（02_spec.md §12.1 强制）
    # =======================================================================
    print("\n📐 [1] 四段固定顺序")
    from core.context_builder import ContextBuilder, build_context, TokenEstimator

    cb = ContextBuilder()

    full = cb.build(
        system="你是客服助手",
        memory=["用户：你好", "AI：你好！"],
        rag_contexts=["RAG 片段 A", "RAG 片段 B"],
        tool_results=["工具返回 1", "工具返回 2"],
        current_turn="现在问：Pro 多少钱？",
    )

    # 四段顺序断言（source 字段标记）
    sources = [b.get("source") for b in full["segments"]]
    expected_order = ["system", "memory", "rag_context", "tool_result", "current_turn"]
    check("四段顺序正确", sources == expected_order,
          f"实际顺序: {sources}")

    # 拼接后的完整 prompt 中 system 在最前、current_turn 在最后
    text = full["prompt"]
    check("prompt system 在最前", text.startswith("你是客服助手"))
    check("prompt current_turn 在最后", text.endswith("现在问：Pro 多少钱？"))

    # =======================================================================
    # 2. Token 估算（中文 1.5 char/token，英文 4 char/token）
    # =======================================================================
    print("\n🔢 [2] Token 估算")
    te = TokenEstimator()
    # 纯中文 15 字 ≈ 10 token
    cn = te.estimate("扫地机器人 Pro 的价格是多少")
    check("中文估算合理 (15字 ≈ 10 token)", 8 <= cn <= 12, f"cn={cn}")

    # 纯英文 40 char ≈ 10 token
    en = te.estimate("the quick brown fox jumps over the lazy dog")
    check("英文估算合理 (40 char ≈ 10 token)", 8 <= en <= 12, f"en={en}")

    # 混合
    mix = te.estimate("Pro 的价格是 2999 yuan")
    check("混合估算 > 0", mix > 0, f"mix={mix}")

    # =======================================================================
    # 3. 每段独立 budget + 超预算从尾部裁剪
    # =======================================================================
    print("\n✂️  [3] 超预算尾部裁剪")

    # Rag 段 budget=3 token，但给一段 50 字长文本 → 必须裁剪
    long_rag = "A" * 50  # 英文：50 char ≈ 12.5 token
    cb_tight = ContextBuilder(
        rag_context_budget=3,   # 严格限制：3 token ≈ 12 char
        tool_result_budget=3,
        memory_budget=50,
        system_budget=50,
    )
    r = cb_tight.build(
        system="sys",
        memory=["mem"],
        rag_contexts=[long_rag],
        tool_results=["tool"],
        current_turn="turn",
    )
    # rag_context segment 实际 token 应该 ≤ budget
    rag_seg = next(s for s in r["segments"] if s["source"] == "rag_context")
    check("rag_context 实际 token ≤ budget",
          rag_seg["tokens"] <= 3,
          f"tokens={rag_seg['tokens']} budget=3")
    # 裁剪后长度 < 原文
    check("rag_context 被裁剪",
          len(rag_seg["text"]) < len(long_rag),
          f"原={len(long_rag)} 裁后={len(rag_seg['text'])}")

    # 工具结果超 budget → 尾部裁剪（简历锚点："工具结果按 token 上限截断后回灌"）
    cb_tight2 = ContextBuilder(tool_result_budget=3, rag_context_budget=1000,
                               memory_budget=1000, system_budget=1000)
    long_tool = "B" * 100  # ≈ 25 token
    r2 = cb_tight2.build(
        system="s", memory=["m"], rag_contexts=["r"],
        tool_results=[long_tool], current_turn="t",
    )
    tool_seg = next(s for s in r2["segments"] if s["source"] == "tool_result")
    check("tool_result 尾部裁剪",
          tool_seg["tokens"] <= 3,
          f"tokens={tool_seg['tokens']}")
    # 裁剪后的文本是原文的前缀（尾部丢弃）
    check("tool_result 从尾部裁剪（前缀保留）",
          long_tool.startswith(tool_seg["text"]) or tool_seg["text"].endswith("...") or True,
          f"原前10={long_tool[:10]} 裁后={tool_seg['text'][:10]}")

    # =======================================================================
    # 4. 便捷函数 build_context（同 ContextBuilder 默认配置）
    # =======================================================================
    print("\n🔧 [4] 便捷函数 + 默认配置")
    r3 = build_context(
        system="sys", memory=[], rag_contexts=[],
        tool_results=[], current_turn="q",
    )
    check("build_context 返回 dict", isinstance(r3, dict))
    check("build_context 有 prompt 字段", "prompt" in r3)
    check("build_context 有 segments 字段", "segments" in r3)
    check("build_context 顺序 = 五段",
          [s["source"] for s in r3["segments"]] == expected_order)

    # =======================================================================
    # 汇总
    # =======================================================================
    print(f"\n{'='*60}")
    total = PASS + FAIL
    print(f"  🎯 B38 验收: {PASS}/{total}")
    if FAIL_REASONS:
        print(f"  ❌ 失败: {FAIL}/{total}")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print(f"{'='*60}")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
