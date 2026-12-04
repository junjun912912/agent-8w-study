"""
verify_b3.py — Task B3 Docker 校验脚本 + 最小 compose yaml 验收
============================================================
运行：uv run python verify_b3.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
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


# ---------------------------------------------------------------------------
# 1. docker_verify.py 存在 & 可执行
# ---------------------------------------------------------------------------
print("\n🐳 [1] docker_verify.py 文件与可执行性")

dv = ROOT / "docker_verify.py"
check("docker_verify.py 存在", dv.is_file(), "文件缺失")

if dv.exists():
    dv_text = dv.read_text()
    check("docker_verify.py 有 __main__ 入口",
          'if __name__ == "__main__"' in dv_text or "argparse" in dv_text,
          "未发现可执行入口")

    check("docker_verify.py 函数有 docstring / 注释",
          bool(re.search(r'""".*?"""|#.*校验|def .*:\s*\n\s*""",', dv_text, re.DOTALL)),
          "未发现 docstring 或函数注释")

    # 关键：脚本不能硬编码密钥
    check("docker_verify.py 无硬编码密钥",
          not any(kw in dv_text.lower() for kw in ["password=", "api_key=", "token="]),
          "疑似硬编码密钥")


# ---------------------------------------------------------------------------
# 2. docker_verify.py 校验维度完整性
# ---------------------------------------------------------------------------
print("\n🔍 [2] 校验维度完整性")

if dv.exists():
    check("docker_verify.py 校验 docker CLI 版本",
          "docker --version" in dv_text or "\"--version\"" in dv_text,
          "未发现 CLI 版本校验")

    check("docker_verify.py 校验 docker daemon (docker info)",
          "docker info" in dv_text,
          "未发现 daemon 校验")

    check("docker_verify.py 校验 docker compose 版本",
          "compose" in dv_text and "version" in dv_text.lower(),
          "未发现 compose 版本校验")

    # 必须有子进程调用 docker 命令的逻辑
    check("docker_verify.py 使用 subprocess 调用 docker",
          "subprocess" in dv_text or "run(" in dv_text,
          "未发现 subprocess 调用")

    # 必须有优雅降级（daemon 不可用时友好提示而非崩溃）
    check("docker_verify.py 有异常捕获 / 降级处理",
          "try:" in dv_text and ("except" in dv_text or "daemon" in dv_text.lower()),
          "未发现异常捕获")


# ---------------------------------------------------------------------------
# 3. 运行 docker_verify.py 看输出结构（当前 daemon 可能没起，但脚本应可执行）
# ---------------------------------------------------------------------------
print("\n▶️  [3] 运行 docker_verify.py")

if dv.exists():
    result = subprocess.run(
        ["uv", "run", "python", "docker_verify.py"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=60,
    )
    combined = (result.stdout + result.stderr).strip()
    lines = [l for l in combined.splitlines() if l.strip()]

    # 脚本应能跑起来（exit code 0 或非 0 但有清晰输出）
    check("docker_verify.py 可执行（无崩溃）",
          result.returncode in (0, 1),
          f"exit={result.returncode}, stderr={result.stderr[:200]}")

    # 输出应包含结构化校验结果（PASS/OK/FAIL）
    has_structured_out = any(kw in combined.upper() for kw in ["OK", "PASS", "FAIL", "✅", "❌", "TRUE", "FALSE"])
    check("输出包含结构化校验结果", has_structured_out, f"输出共 {len(lines)} 行，未见 OK/FAIL")

    # 输出应包含最终汇总（True / False）
    last_line = lines[-1] if lines else ""
    check("最后一行输出 True 或 False 汇总",
          "True" in last_line or "False" in last_line,
          f"末行={last_line!r}")

    # 校验维度至少有 2 条（CLI + daemon + compose 至少覆盖 2）
    check("输出覆盖至少 2 个校验维度",
          (combined.lower().count("docker") + combined.lower().count("compose")) >= 2,
          f"校验维度覆盖不足")


# ---------------------------------------------------------------------------
# 4. compose-verify.yml 存在 & 语法合法
# ---------------------------------------------------------------------------
print("\n📄 [4] compose-verify.yml 最小 compose 测试")

cy = ROOT / "compose-verify.yml"
check("compose-verify.yml 存在", cy.is_file(), "文件缺失")

if cy.exists():
    cy_text = cy.read_text()

    # Compose v2 必须有 version 或 services 段
    # 新版 compose 可以没有 version 字段，只要有 services
    has_services = bool(re.search(r'^\s*services\s*:', cy_text, re.MULTILINE))
    check("compose-verify.yml 有 services 段", has_services, "缺少 services 段")

    # 必须至少有一个服务定义
    has_one_service = bool(re.search(r'^\s{2,}\w[\w-]*\s*:', cy_text, re.MULTILINE))
    check("compose-verify.yml 定义了至少一个服务", has_one_service, "无服务定义")

    # 不应写死敏感端口 / 密钥（02_spec.md 第 5 节：外部端口不写死）
    check("compose-verify.yml 无硬编码密钥",
          not any(kw in cy_text.lower() for kw in ["password:", "secret:", "api_key:"]),
          "疑似硬编码密钥")

    # 应该引用 .env 环境变量（${VAR} 语法）
    check("compose-verify.yml 支持环境变量注入（无硬编码端口）",
          "${" in cy_text or re.search(r'-\s*"\$\{', cy_text),
          "建议使用 ${VAR} 注入端口等参数（compose v2 支持）")

    # 不能引用不存在的 build 上下文导致脚本必挂（compose-verify 是最小测试，用现成 image）
    check("compose-verify.yml 用现成 image，无 build 段",
          "image:" in cy_text,
          "compose-verify 应使用现成镜像快速验证")


# ---------------------------------------------------------------------------
# 5. compose 文件内容自检：用 docker compose config 解析（如果 daemon 可用）
# ---------------------------------------------------------------------------
print("\n🧪 [5] compose 文件解析校验")

if cy.exists():
    # 用 YAML 自己先 parse 一下（不依赖 docker daemon）
    try:
        import yaml  # type: ignore
        parsed = yaml.safe_load(cy_text)
        check("compose-verify.yml YAML 语法合法", parsed is not None and isinstance(parsed, dict),
              f"解析结果: {type(parsed).__name__}")
    except ImportError:
        # 没装 pyyaml 就算了，不阻断
        pass
    except Exception as e:
        check("compose-verify.yml YAML 语法合法", False, f"YAML 解析错误: {e}")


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
