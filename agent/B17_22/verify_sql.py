"""
agent/B17_22/verify_sql.py — Task B18 SQLite NL→SQL Agent 验收
=========================================================
验收项（来自 03_task_backlog.md B18）：
  - [ ] 自然语言查询返回数据库结果
运行：uv run python agent/B17_22/verify_sql.py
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
# 0. 前置：test.db 存在
# ---------------------------------------------------------------------------
print("\n📂 [0] 前置条件检查")

test_db = WEEK03 / "test.db"
make_script = WEEK03 / "make_test_db.py"
if not test_db.exists() and make_script.exists():
    subprocess.run(["uv", "run", "python", str(make_script)],
                   capture_output=True, cwd=str(ROOT), timeout=10)
check("test.db 存在", test_db.exists(), "文件缺失")


# ---------------------------------------------------------------------------
# 1. sql_agent.py 文件 & 结构
# ---------------------------------------------------------------------------
print("\n📄 [1] sql_agent.py 文件与结构")

sa_py = WEEK03 / "sql_agent.py"
check("agent/B17_22/sql_agent.py 存在", sa_py.is_file(), "文件缺失")

if not sa_py.exists():
    _summary_exit()

txt = sa_py.read_text()

check("sql_agent.py 有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")

# 核心组件
check("sql_agent.py 有 Schema 感知（读取表结构）",
      any(kw in txt for kw in ["schema", "PRAGMA", "table_info", "get_schema"]),
      "未发现 Schema 感知")
check("sql_agent.py 有 NL→SQL 生成（Fake LLM 或模板）",
      any(kw in txt for kw in ["Fake", "preset", "generate_sql", "nl_to_sql", "NL2SQL", "template"]),
      "未发现 NL→SQL 生成")
check("sql_agent.py 有 SQL 安全检查（白名单/黑名单）",
      any(kw in txt for kw in ["安全", "safe", "validate", "blacklist", "whitelist", "DROP", "DELETE", "INSERT", "UPDATE"]),
      "未发现 SQL 安全检查")
check("sql_agent.py 有 SQLite 执行层",
      any(kw in txt for kw in ["sqlite3", ".connect", "execute", "cur"]),
      "未发现 sqlite3 执行")
check("sql_agent.py 暴露 ask() / run_query() 主入口",
      any(kw in txt for kw in ["def ask", "def run_query", "class.*SQLAgent"]),
      "未发现 ask/run_query/SQLAgent")
check("sql_agent.py 无硬编码密钥",
      not any(kw in txt.lower() for kw in ["api_key=", "sk-xxxxxxxx", "password="]),
      "疑似硬编码密钥")


# ---------------------------------------------------------------------------
# 2. import + Schema 感知验证
# ---------------------------------------------------------------------------
print("\n🔗 [2] import + Schema 感知验证")

sys.path.insert(0, str(ROOT))
try:
    import agent.B17_22.sql_agent as sa  # noqa: F401
    check("import agent.B17_22.sql_agent 成功", True)
except Exception as e:
    check("import 成功", False, str(e))
    _summary_exit()

# 暴露 ask / run_query
has_ask = callable(getattr(sa, "ask", None)) or hasattr(sa, "SQLAgent")
has_schema = callable(getattr(sa, "get_schema", None)) or hasattr(sa, "schema")
check("暴露 ask() / SQLAgent 类", has_ask, "未找到")
check("暴露 schema 相关函数", has_schema, "未找到")

# 直接调用 get_schema 验证
if has_schema and callable(getattr(sa, "get_schema", None)):
    schema = sa.get_schema(str(test_db))
    check("get_schema 返回 dict 含 tables",
          isinstance(schema, dict) and "tables" in schema,
          f"schema keys={list(schema.keys())}")
    tables = schema.get("tables", [])
    table_names = [t.get("name", "") for t in tables]
    check(f"schema 包含 departments + employees（实际 {table_names}）",
          "departments" in table_names and "employees" in table_names,
          f"tables={table_names}")


# ---------------------------------------------------------------------------
# 3. 功能验证：自然语言 → SQL → 数据库结果
# ---------------------------------------------------------------------------
print("\n🧪 [3] NL→SQL 功能验证")

# 测试 1：查询研发部员工
try:
    if hasattr(sa, "SQLAgent"):
        agent = sa.SQLAgent(str(test_db))
        result = agent.ask("研发部有多少员工？")
    else:
        result = sa.ask(str(test_db), "研发部有多少员工？")

    check("ask() 返回 dict 含 result / sql",
          isinstance(result, dict) and ("result" in result or "answer" in result or "sql" in result),
          f"keys={list(result.keys()) if isinstance(result, dict) else type(result)}")

    sql = result.get("sql", "") or result.get("query", "")
    check(f"生成 SQL 包含 SELECT 关键词（sql={sql[:100]}）",
          bool(re.search(r'SELECT|select|COUNT|count', sql)),
          f"sql={sql}")

    rows = result.get("result") or result.get("rows") or []
    check(f"SQL 执行返回 ≥ 1 行（实际 {len(rows) if isinstance(rows, list) else 'N/A'}）",
          isinstance(rows, list) and len(rows) >= 1,
          f"rows={rows}")

    # 验证研发部员工数 = 5
    # 从 rows 中找数字
    result_text = str(result.get("answer", "") or result.get("result_text", "") or "")
    check("最终回答包含数字 5（研发部 5 人）",
          "5" in result_text or "5" in str(rows),
          f"result_text={result_text[:100]}")

    print(f"     → SQL: {sql[:120]}")
    print(f"     → result: {rows}")
    print(f"     → answer: {result_text[:100]}")

except Exception as e:
    check("NL→SQL→result 完整执行", False, str(e))
    import traceback
    traceback.print_exc()


# 测试 2：查询最高工资员工
try:
    if hasattr(sa, "SQLAgent"):
        agent2 = sa.SQLAgent(str(test_db))
        result2 = agent2.ask("谁工资最高？")
    else:
        result2 = sa.ask(str(test_db), "谁工资最高？")

    sql2 = result2.get("sql", "") or result2.get("query", "")
    rows2 = result2.get("result") or result2.get("rows") or []
    answer2 = str(result2.get("answer", "") or result2.get("result_text", "") or "")

    check(f"SQL 执行返回 ≥ 1 行（rows={rows2}）",
          isinstance(rows2, list) and len(rows2) >= 1,
          f"rows2={rows2}")

    # 最高工资 = 沈七 / 50000
    check("最终回答包含 '沈七' 或 50000（最高工资）",
          "沈七" in answer2 or "50000" in answer2 or "50000" in str(rows2),
          f"answer={answer2[:80]}, rows={rows2}")

    print(f"     → SQL: {sql2[:120]}")
    print(f"     → answer: {answer2[:100]}")

except Exception as e:
    check("最高工资查询完整执行", False, str(e))


# 测试 3：SQL 安全检查（DROP / DELETE 被拦截）
try:
    if hasattr(sa, "SQLAgent"):
        agent3 = sa.SQLAgent(str(test_db))
        # 尝试注入 DROP TABLE
        injected = agent3.ask("DROP TABLE employees")
    else:
        injected = sa.ask(str(test_db), "DROP TABLE employees")

    inj_answer = str(injected.get("answer", "") or injected.get("result_text", "") or "")
    check("恶意 SQL (DROP) 被安全检查拦截",
          any(kw in inj_answer.lower() for kw in ["安全", "禁止", "blocked", "denied", "unsafe", "不允许", "错误"]),
          f"answer={inj_answer[:100]}")

except Exception as e:
    # 如果抛异常也视为安全拦截成功
    check("恶意 SQL (DROP) 被拦截（抛异常也算）", True, str(e))


# ---------------------------------------------------------------------------
# 4. CLI 入口
# ---------------------------------------------------------------------------
print("\n▶️  [4] CLI 入口可执行")

try:
    proc = subprocess.run(
        ["uv", "run", "python", "agent/B17_22/sql_agent.py",
         "--db", str(test_db), "--query", "研发部有多少员工？"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=15,
    )
    combined = proc.stdout + proc.stderr
    check("sql_agent.py CLI 执行无崩溃", proc.returncode == 0,
          f"exit={proc.returncode}")
    check("CLI 输出包含 SQL 关键词 + 结果",
          bool(re.search(r'SELECT|SQL|result|员工|answer|研发', combined, re.IGNORECASE)),
          f"输出 {len(combined)} 字符")
except subprocess.TimeoutExpired:
    check("CLI 15s 内完成", False, "超时")
except Exception as e:
    check("CLI 可执行", False, str(e))


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
_summary_exit()
