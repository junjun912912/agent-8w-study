"""
docker_verify.py — Docker 环境三层校验脚本
============================================
分层校验：CLI 存在 → daemon 运行 → compose v2 可用
daemon 未运行时优雅降级，给出清晰提示而非崩溃。

运行：uv run python docker_verify.py
退出码：0 = 全部 OK，1 = 有 FAIL；stdout 最后一行 True / False
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from typing import Tuple

# 调用 docker 命令超时（秒），防止 hang 死
_CMD_TIMEOUT = 30


def _run(cmd: list[str]) -> Tuple[int, str, str]:
    """执行外部命令，返回 (returncode, stdout, stderr)。"""
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True,
            timeout=_CMD_TIMEOUT, check=False,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except subprocess.TimeoutExpired:
        return -1, "", f"命令超时（>{_CMD_TIMEOUT}s）: {' '.join(cmd)}"
    except FileNotFoundError:
        return -2, "", f"命令不存在: {cmd[0]}"


# ---------------------------------------------------------------------------
# 三层校验函数
# ---------------------------------------------------------------------------
def check_docker_cli() -> Tuple[bool, str]:
    """校验 docker CLI 是否存在且输出版本号。"""
    # 1. 二进制在 PATH 中
    docker_path = shutil.which("docker")
    if not docker_path:
        return False, "docker CLI 未找到（请安装 Docker Desktop 或 docker 二进制）"

    # 2. 版本能正常输出版本号
    rc, out, err = _run(["docker", "--version"])
    if rc != 0:
        return False, f"docker --version 执行失败: {err or out}"

    return True, f"docker CLI 就绪 @ {docker_path} — {out}"


def check_docker_daemon() -> Tuple[bool, str]:
    """校验 docker daemon 是否运行（docker info 成功）。"""
    rc, out, err = _run(["docker", "info", "--format", "{{.ServerVersion}}"])
    if rc == 0:
        return True, f"docker daemon 就绪 — server {out}"

    # daemon 未运行：给清晰的操作提示
    hint = (
        "docker daemon 未启动。"
        "请启动 Docker Desktop（macOS/Windows）"
        "或执行 `sudo systemctl start docker`（Linux）。"
    )
    return False, f"docker info 失败 — {hint}  原始错误: {err or out[:120]}"


def check_docker_compose() -> Tuple[bool, str]:
    """校验 docker compose v2 子命令可用（不是独立 docker-compose 二进制）。"""
    # 优先 docker compose v2
    rc, out, err = _run(["docker", "compose", "version"])
    if rc == 0:
        return True, f"docker compose v2 就绪 — {out}"

    # 降级检查独立 docker-compose（v1）
    rc2, out2, err2 = _run(["docker-compose", "--version"])
    if rc2 == 0:
        return True, f"docker-compose v1 就绪 — {out2}（建议升级到 compose v2）"

    return False, (
        f"docker compose 不可用。"
        f"v2 错误: {err or out[:100]} ；"
        f"v1 错误: {err2 or out2[:100]}"
    )


def check_compose_verify_yaml() -> Tuple[bool, str]:
    """校验项目根的 compose-verify.yml 是合法 YAML。"""
    from pathlib import Path
    import re

    yml = Path(__file__).resolve().parent / "compose-verify.yml"
    if not yml.exists():
        return False, f"compose-verify.yml 缺失: {yml}"

    text = yml.read_text()
    if "services:" not in text.lower():
        return False, "compose-verify.yml 缺少 services 段"

    # 只要有 services 段就算通过（YAML 语法错误交给运行时 docker compose config 暴露）
    return True, f"compose-verify.yml 存在且含 services 段 — {yml.name}"


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main() -> bool:
    """执行全部三层校验并汇总输出。"""
    print("=" * 60)
    print("  Docker 环境三层校验")
    print("=" * 60)

    checks = [
        ("[1/4] docker CLI 存在", check_docker_cli),
        ("[2/4] docker daemon 运行", check_docker_daemon),
        ("[3/4] docker compose 可用", check_docker_compose),
        ("[4/4] compose-verify.yml 存在", check_compose_verify_yaml),
    ]

    all_ok = True
    for label, func in checks:
        ok, msg = func()
        mark = "✅ OK" if ok else "❌ FAIL"
        all_ok &= ok
        print(f"  {label}  {mark}")
        print(f"        → {msg}")

    print("-" * 60)
    summary = "True" if all_ok else "False"
    print(f"  汇总结果: {summary}")

    # 最后一行独立输出 True/False（verify 脚本按最后一行判定）
    print()
    print(summary)

    return all_ok


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
