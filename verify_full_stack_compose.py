#!/usr/bin/env python3
"""
verify_full_stack_compose.py — B52 一键集成验证（不真的 docker compose up）
====================================================================
类别：env_check
"声明即实现"：verify 断言 compose 文件存在 + 所有服务端点 + 端口走 env

运行：uv run python verify_full_stack_compose.py
"""

from __future__ import annotations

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


def main() -> int:
    print(f"\n{'='*60}")
    print(f"  🐳 B52 full_stack_compose.yml 一键集成验证")
    print(f"{'='*60}\n")

    compose = ROOT / "full_stack_compose.yml"
    check("full_stack_compose.yml 存在", compose.exists())
    content = compose.read_text() if compose.exists() else ""

    check("cs-api 服务", "cs-api" in content)
    check("research-api 服务", "research-api" in content)
    check("prometheus 服务", "prometheus" in content)
    check("端口走 env（不写死）", "${" in content and "PORT" in content)
    check("healthcheck 配置", "healthcheck" in content)

    # 汇总
    print(f"\n{'='*60}")
    total = PASS + FAIL
    print(f"  🎯 B52 验收: {PASS}/{total}")
    if FAIL_REASONS:
        print(f"  ❌ 失败: {FAIL}/{total}")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print(f"{'='*60}")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
