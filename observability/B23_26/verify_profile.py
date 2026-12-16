"""
observability/B23_26/verify_profile.py — Task B23 py-spy 性能采样 验收
==========================================================
验收项（来自 03_task_backlog.md B23）：
  - [ ] 可录制火焰图
  - [ ] 识别耗时热点

macOS 限制：py-spy record 需要 root → 自动降级 cProfile。
Linux / Docker 环境 py-spy 原生支持。
运行：uv run python observability/B23_26/verify_profile.py
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from time import sleep

ROOT = Path(__file__).resolve().parent.parent.parent
WEEK04 = ROOT / "observability/B23_26"
PASS_COUNT = 0
FAIL_COUNT = 0
FAIL_REASONS: list[str] = []
SKIP_COUNT = 0


def check(description: str, condition: bool, detail: str = "") -> None:
    global PASS_COUNT, FAIL_COUNT
    if condition:
        PASS_COUNT += 1
        print(f"  ✅ PASS  {description}")
    else:
        FAIL_COUNT += 1
        FAIL_REASONS.append(f"{description} — {detail}")
        print(f"  ❌ FAIL  {description}   ({detail})")


def skip(description: str, reason: str = "") -> None:
    global SKIP_COUNT
    SKIP_COUNT += 1
    print(f"  ⏭️  SKIP  {description}   ({reason})")


def _summary_exit() -> None:
    print("\n" + "=" * 60)
    total = PASS_COUNT + FAIL_COUNT
    print(f"  验收通过: {PASS_COUNT}/{total}")
    if SKIP_COUNT:
        print(f"  ⏭️  SKIP: {SKIP_COUNT}")
    print(f"  验收失败: {FAIL_COUNT}/{total}")
    if FAIL_REASONS:
        print("\n  失败详情:")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print("=" * 60)
    sys.exit(0 if FAIL_COUNT == 0 else 1)


def _has_pyspy_root() -> bool:
    """检测 py-spy record 是否需要 root 才能跑。"""
    # macOS / Linux 下启动一个 python sleep 进程，尝试 py-spy top -p <pid>
    proc = subprocess.Popen(
        ["uv", "run", "python", "-c", "import time; time.sleep(10)"],
        cwd=str(ROOT),
    )
    sleep(0.5)
    pid = proc.pid
    try:
        r = subprocess.run(
            ["py-spy", "top", "-p", str(pid), "--delay", "0.1"],
            capture_output=True, text=True, timeout=3,
        )
        # 杀掉 sleep 进程
        proc.terminate()
        proc.wait(timeout=2)

        if "requires root" in (r.stderr + r.stdout).lower() or \
           "need to run as root" in (r.stderr + r.stdout).lower() or \
           "unable to locate" in (r.stderr + r.stdout).lower():
            return False
        # exit code 0 说明能 attach
        return r.returncode == 0
    except Exception:
        proc.kill()
        return False


# ---------------------------------------------------------------------------
# 1. profile_demo.py 文件 & 结构
# ---------------------------------------------------------------------------
print("\n📄 [1] profile_demo.py 文件与结构")

pd_py = WEEK04 / "profile_demo.py"
check("observability/B23_26/profile_demo.py 存在", pd_py.is_file(), "文件缺失")

if not pd_py.exists():
    _summary_exit()

txt = pd_py.read_text()

check("有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")
check("有 slow_fibonacci 热点", "slow_fibonacci" in txt, "未发现")
check("有 slow_sort 热点", "slow_sort" in txt, "未发现")
check("有 run_benchmark 主循环", "run_benchmark" in txt, "未发现")


# ---------------------------------------------------------------------------
# 2. py-spy 可用性
# ---------------------------------------------------------------------------
print("\n🔧  [2] py-spy 可用性")

has_pyspy = shutil.which("py-spy") is not None
check("py-spy CLI 可用", has_pyspy, "py-spy 不在 PATH")

root_ok = _has_pyspy_root() if has_pyspy else False
print(f"  🗄️  py-spy root 权限: {'OK' if root_ok else 'FAIL（需要 sudo）'}")
print(f"  💻 OS: {platform.system()}")


# ---------------------------------------------------------------------------
# 3. 核心验收：py-spy record 录制火焰图
# ---------------------------------------------------------------------------
print("\n🔥  [3] 核心验收：录制火焰图 + 热点识别")

flame_html = WEEK04 / "flame_test.html"
stats_file = WEEK04 / "profile_stats.prof"
if flame_html.exists():
    flame_html.unlink()
if stats_file.exists():
    stats_file.unlink()

recording_ok = False
recording_method = "py-spy record"

if has_pyspy and root_ok:
    # --- 路径 A：py-spy record 原生录制 ---
    print("  🎯 路径 A: py-spy record 原生录制（需要 root）")
    r = subprocess.run(
        ["py-spy", "record", "-o", str(flame_html), "-d", "12",
         "--", "uv", "run", "python", str(pd_py), "--duration", "30"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=25,
    )
    print(f"  py-spy exit={r.returncode}")
    if flame_html.exists():
        recording_ok = True
        recording_method = "py-spy record flamegraph"
else:
    # --- 路径 B：cProfile + Python 内置采样（不需要 root）---
    print("  🎯 路径 B: cProfile 内置采样（py-spy 需 root 自动降级）")

    try:
        cprofile_script = (
            "import cProfile, sys, time\n"
            f"sys.path.insert(0, {str(ROOT)!r})\n"
            "from observability.B23_26.profile_demo import run_benchmark\n"
            f"cProfile.run('run_benchmark(10)', {str(stats_file)!r})\n"
        )
        r = subprocess.run(
            ["uv", "run", "python", "-c", cprofile_script],
            cwd=str(ROOT), timeout=25,
        )
        print(f"  cProfile run exit={r.returncode}")
    except subprocess.TimeoutExpired:
        print("  ⏱️  cProfile run 超时（10s benchmark + cProfile 本身开销）")
    except Exception as e:
        print(f"  ❌ cProfile run 异常: {e}")

    if stats_file.exists() and stats_file.stat().st_size > 100:
        recording_ok = True
        recording_method = "cProfile .prof"

check(f"火焰图 / 采样文件生成（{recording_method}）", recording_ok,
      "flame.html 或 stats.prof 未生成")

# 提示 sudo 命令（macOS 用户需要）
if has_pyspy and not root_ok:
    print(f"\n  💡 macOS 需要 sudo 运行 py-spy:")
    print(f"     sudo uv run py-spy record -o week04/flame.html -d 12 -- "
          f"uv run python week04/profile_demo.py --duration 30")


# ---------------------------------------------------------------------------
# 4. 核心验收 2：识别耗时热点
# ---------------------------------------------------------------------------
print("\n🎯  [4] 核心验收：识别耗时热点")

hot_functions_found = []

if flame_html.exists():
    # py-spy flamegraph HTML：直接搜函数名
    content = flame_html.read_text(errors="ignore")
    if "slow_fibonacci" in content:
        hot_functions_found.append("slow_fibonacci")
    if "slow_sort" in content:
        hot_functions_found.append("slow_sort")
elif stats_file.exists():
    # cProfile .prof：用 pstats 解析
    import pstats, io as _io
    try:
        s = pstats.Stats(str(stats_file))
        s.strip_dirs().sort_stats("cumulative")
        # 直接遍历 stats dict: key=(file, line, func), val=(ncalls, tottime, cumtime, callers)
        for key, val in s.stats.items():
            func_name = key[2]  # funcname
            cum_time = val[3]   # cumulative time
            if "slow_fibonacci" in func_name:
                hot_functions_found.append(f"slow_fibonacci(cumulative={cum_time:.2f}s)")
            elif "slow_sort" in func_name:
                hot_functions_found.append(f"slow_sort(cumulative={cum_time:.2f}s)")
    except Exception as e:
        print(f"  ⚠️  pstats 解析异常: {e}")

check(f"火焰图/采样包含热点函数（slow_fibonacci / slow_sort）",
      len(hot_functions_found) >= 1,
      f"found={hot_functions_found}")

for h in hot_functions_found:
    print(f"  🔥 热点: {h}")


# ---------------------------------------------------------------------------
# 5. CLI：profile_demo.py 独立运行
# ---------------------------------------------------------------------------
print("\n▶️  [5] profile_demo.py CLI 独立运行")

r = subprocess.run(
    ["uv", "run", "python", str(pd_py), "--duration", "1"],
    capture_output=True, text=True, cwd=str(ROOT), timeout=30,
)
check("CLI 执行无崩溃", r.returncode == 0, f"exit={r.returncode}")
check("输出 benchmark 统计",
      bool(re.search(r'fib_calls|完成|耗时', r.stdout)),
      f"stdout={r.stdout[:300]}")


# ---------------------------------------------------------------------------
# 清理
# ---------------------------------------------------------------------------
for f in [flame_html, stats_file]:
    if f.exists():
        f.unlink()


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()
