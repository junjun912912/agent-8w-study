"""
agent/B17_22/sql_agent.py — Task B18 SQLite NL→SQL Agent
===================================================
功能：
    - get_schema(db_path)        → Schema 字典（表 + 列 + 类型）
    - FakeSQLGenerator           → 自然语言 → SQL（预设模板匹配）
    - SQL 安全检查（DROP/DELETE/INSERT/UPDATE/多语句）
    - SQLAgent.ask(nl_query)     → {sql, result, answer}

设计说明（经验 1256283 / 362423 启示）：
    - Schema 感知：先读 PRAGMA table_info，确保生成的 SQL 列名真实存在
    - Fake 模板匹配：按中文关键词映射 SQL 模板（无真实 API Key）
    - 安全优先：黑名单拦截 DROP/DELETE/INSERT/UPDATE + 多语句分号
    - sqlite3.Row 返回 list[dict]，不是 tuple（经验 362423 的坑）

运行：uv run python agent/B17_22/sql_agent.py --db agent/B17_22/test.db --query "研发部有多少员工？"
"""

from __future__ import annotations

import argparse
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional


# ===========================================================================
# Step 1：Schema 感知
# ===========================================================================
def get_schema(db_path: str | Path) -> Dict[str, Any]:
    """读取 SQLite 数据库 schema。

    Args:
        db_path: test.db 路径

    Returns:
        dict: {
            "tables": [
                {
                    "name": "employees",
                    "columns": [{"name": "id", "type": "INTEGER", "pk": True}, ...]
                }, ...
            ]
        }
    """
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()

    # 获取所有表
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
    table_names = [row[0] for row in cur.fetchall()]

    tables = []
    for tname in table_names:
        cur.execute(f"PRAGMA table_info({tname})")
        cols = []
        for c in cur.fetchall():
            cols.append({
                "name": c[1],
                "type": c[2] or "TEXT",
                "pk": bool(c[5]),
            })
        tables.append({"name": tname, "columns": cols})

    conn.close()
    return {"tables": tables}


# ===========================================================================
# Step 2：SQL 安全检查
# ===========================================================================
_DANGEROUS_PATTERNS = [
    (r'\bDROP\b', 'DROP 语句'),
    (r'\bDELETE\b', 'DELETE 语句'),
    (r'\bINSERT\b', 'INSERT 语句'),
    (r'\bUPDATE\b', 'UPDATE 语句'),
    (r';.*;', '多语句注入（分号链）'),
    (r'--', 'SQL 注释注入'),
    (r'/\*', '多行注释注入'),
    (r'\bALTER\b', 'ALTER 语句'),
    (r'\bCREATE\b', 'CREATE 语句'),
    (r'\bATTACH\b', 'ATTACH 语句'),
]


def check_sql_safety(sql: str) -> Optional[str]:
    """检查 SQL 是否安全。

    Returns:
        None — 安全；str — 危险描述
    """
    upper = sql.upper()
    for pat, desc in _DANGEROUS_PATTERNS:
        if re.search(pat, upper):
            return f"安全检查拦截: 检测到 {desc}"
    return None


# ===========================================================================
# Step 3：Fake SQL 生成器（NL→SQL 模板匹配）
# ===========================================================================
class FakeSQLGenerator:
    """自然语言 → SQL 模板匹配。

    按中文关键词映射预设 SQL 模板，参数化填入值。
    不依赖真实 LLM，零 API Key。
    """

    # 中文 → 表名 / 列名 映射
    _DEPT_NAME_MAP = {
        "研发部": "研发部", "研发": "研发部",
        "市场部": "市场部", "市场": "市场部",
        "人事部": "人事部", "人事": "人事部",
        "财务部": "财务部", "财务": "财务部",
        "销售部": "销售部", "销售": "销售部",
    }

    def __init__(self, schema: Dict):
        self.schema = schema

    def generate(self, nl_query: str) -> str:
        """自然语言 → SQL。按优先级匹配模板。"""
        q = nl_query

        # --- 安全前置：NL 里有危险关键词 → 直接返回安全拦截占位 ---
        upper = q.upper()
        if re.search(r'\bDROP\b|\bDELETE\b|\bINSERT\b|\bUPDATE\b|\bALTER\b|\bCREATE\b|\bATTACH\b', upper):
            return "-- BLOCKED: unsafe NL query detected (DROP/DELETE/INSERT/UPDATE/ALTER/CREATE)"

        # --- 模板 1: 部门员工数 ---
        if any(kw in q for kw in ["多少员工", "几人", "人数", "多少人", "有多少"]):
            return self._count_by_dept(q)

        # --- 模板 2: 最高工资 ---
        if any(kw in q for kw in ["最高工资", "工资最高", "最高薪资", "top.*salary", "highest.*salary"]):
            return self._top_salary(limit=1, order="DESC")

        # --- 模板 3: 最低工资 ---
        if any(kw in q for kw in ["最低工资", "工资最低", "最低薪资"]):
            return self._top_salary(limit=1, order="ASC")

        # --- 模板 4: 平均工资 ---
        if any(kw in q for kw in ["平均工资", "平均薪资", "avg"]):
            if "部门" in q or any(d in q for d in self._DEPT_NAME_MAP):
                return self._avg_by_dept(q)
            return self._avg_salary_all()

        # --- 模板 5: 部门平均工资 ---
        if "部门" in q and ("工资" in q or "薪资" in q):
            return self._avg_by_dept(q)

        # --- 模板 6: 列出部门所有员工 ---
        if any(kw in q for kw in ["员工", "人员"]) and any(d in q for d in self._DEPT_NAME_MAP):
            return self._list_dept_employees(q)

        # --- 模板 7: 员工总数 ---
        if any(kw in q for kw in ["总共有多少员工", "员工总数", "总人数"]):
            return "SELECT COUNT(*) as total_employees FROM employees"

        # --- 模板 8: 列出所有部门 ---
        if any(kw in q for kw in ["所有部门", "全部部门", "部门列表", "有哪些部门"]):
            return "SELECT * FROM departments ORDER BY id"

        # --- Fallback: 最基础的 SELECT ---
        return "SELECT * FROM employees LIMIT 10"

    # --------------------------------------------------------------
    # 模板实现
    # --------------------------------------------------------------
    def _extract_dept_name(self, query: str) -> Optional[str]:
        for kw, dept in self._DEPT_NAME_MAP.items():
            if kw in query:
                return dept
        return None

    def _count_by_dept(self, query: str) -> str:
        dept = self._extract_dept_name(query)
        if dept:
            return (
                f"SELECT COUNT(*) as cnt FROM employees e "
                f"JOIN departments d ON e.department_id = d.id "
                f"WHERE d.name = '{dept}'"
            )
        return "SELECT COUNT(*) as cnt FROM employees"

    def _top_salary(self, limit: int = 1, order: str = "DESC") -> str:
        return (
            f"SELECT e.name, e.salary, d.name as department_name "
            f"FROM employees e JOIN departments d ON e.department_id = d.id "
            f"ORDER BY e.salary {order} LIMIT {limit}"
        )

    def _avg_by_dept(self, query: str) -> str:
        dept = self._extract_dept_name(query)
        if dept:
            return (
                f"SELECT AVG(e.salary) as avg_salary, d.name as department_name "
                f"FROM employees e JOIN departments d ON e.department_id = d.id "
                f"WHERE d.name = '{dept}' "
                f"GROUP BY d.name"
            )
        return (
            "SELECT AVG(e.salary) as avg_salary, d.name as department_name "
            "FROM employees e JOIN departments d ON e.department_id = d.id "
            "GROUP BY d.id ORDER BY avg_salary DESC"
        )

    def _avg_salary_all(self) -> str:
        return "SELECT AVG(salary) as avg_salary FROM employees"

    def _list_dept_employees(self, query: str) -> str:
        dept = self._extract_dept_name(query)
        if dept:
            return (
                f"SELECT e.name, e.age, e.salary, e.hire_date "
                f"FROM employees e JOIN departments d ON e.department_id = d.id "
                f"WHERE d.name = '{dept}' ORDER BY e.salary DESC"
            )
        return (
            "SELECT e.name, e.age, e.salary, d.name as department_name "
            "FROM employees e JOIN departments d ON e.department_id = d.id "
            "ORDER BY e.salary DESC"
        )


# ===========================================================================
# Step 4：SQL 执行层
# ===========================================================================
def execute_sql(db_path: str | Path, sql: str) -> List[Dict]:
    """执行 SELECT SQL，返回 list[dict]。

    注意：sqlite3 默认返回 tuple，需要用 sqlite3.Row 转 dict（经验 362423）。
    """
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row  # 关键：让 cursor 返回 Row 对象（可 dict 化）
    cur = conn.cursor()

    cur.execute(sql)
    rows = [dict(row) for row in cur.fetchall()]  # Row → dict
    conn.close()
    return rows


# ===========================================================================
# Step 5：SQLAgent 主类
# ===========================================================================
class SQLAgent:
    """NL→SQL Agent 主类。"""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self.schema = get_schema(self.db_path)
        self.generator = FakeSQLGenerator(self.schema)

    def ask(self, nl_query: str) -> Dict[str, Any]:
        """完整链路：NL → SQL → 安全检查 → 执行 → 格式化回答。

        Returns:
            dict: {sql, result, answer, safe}
        """
        # 1. Schema 感知 + NL→SQL
        sql = self.generator.generate(nl_query)

        # 2. 安全检查
        safety_error = check_sql_safety(sql)
        if safety_error:
            return {
                "sql": sql,
                "result": [],
                "answer": f"❌ {safety_error}。本 Agent 只支持 SELECT 查询。",
                "safe": False,
            }

        # 3. 执行
        try:
            rows = execute_sql(self.db_path, sql)
        except Exception as e:
            return {
                "sql": sql,
                "result": [],
                "answer": f"❌ SQL 执行错误: {e}",
                "safe": True,
            }

        # 4. 格式化自然语言回答
        answer = self._format_answer(nl_query, sql, rows)

        return {
            "sql": sql,
            "result": rows,
            "answer": answer,
            "safe": True,
        }

    # --------------------------------------------------------------
    def _format_answer(self, nl_query: str, sql: str, rows: List[Dict]) -> str:
        """把 query + rows 格式化成自然语言回答。"""
        if not rows:
            return "没有找到相关数据。"

        q = nl_query

        # 模板 1: 人数统计
        if "多少" in q or "几人" in q or "人数" in q:
            cnt_key = next((k for k in rows[0].keys() if "cnt" in k.lower() or "count" in k.lower() or "total" in k.lower()), None)
            if cnt_key:
                return f"✅ 查询结果: {rows[0][cnt_key]} 人"
            return f"✅ 共 {len(rows)} 条记录"

        # 模板 2: 工资 / 薪资
        if any(kw in q for kw in ["工资", "薪资", "salary"]):
            # 找最高 / 最低
            if any(kw in q for kw in ["最高", "top", "highest"]):
                r = rows[0]
                name = r.get("name", "")
                dept = r.get("department_name", "")
                sal = r.get("salary", 0)
                return f"✅ 工资最高的员工是 {name}（{dept}），月薪 {sal} 元"
            if any(kw in q for kw in ["最低", "lowest"]):
                r = rows[0]
                name = r.get("name", "")
                dept = r.get("department_name", "")
                sal = r.get("salary", 0)
                return f"✅ 工资最低的员工是 {name}（{dept}），月薪 {sal} 元"
            # 平均
            avg_key = next((k for k in rows[0].keys() if "avg" in k.lower()), None)
            if avg_key:
                val = rows[0][avg_key] if len(rows) == 1 else rows
                if len(rows) == 1:
                    return f"✅ 平均工资: {round(float(val), 2)} 元"
                # 按部门
                parts = [f"{r.get('department_name', '')}: {round(float(r.get('avg_salary', 0)), 2)} 元"
                         for r in rows]
                return f"✅ 各部门平均工资: " + "；".join(parts)

        # 模板 3: 列出
        if any(kw in q for kw in ["列出", "所有", "有哪些", "列表", "员工"]):
            if "部门" in q and any(d in q for d in FakeSQLGenerator._DEPT_NAME_MAP):
                names = [r.get("name", "") for r in rows]
                return f"✅ {q[:10]}相关员工: " + "、".join(names[:10])
            # 通用列表
            preview = "；".join(str(dict(r)) for r in rows[:5])
            if len(rows) > 5:
                preview += f" ... (共 {len(rows)} 条)"
            return f"✅ 查询结果（{len(rows)} 条）:\n  {preview}"

        # Fallback
        return f"✅ 查询到 {len(rows)} 条记录。SQL: {sql[:80]}..."


# ===========================================================================
# Step 6：CLI 入口
# ===========================================================================
def run_demo(db_path: str, query: str) -> None:
    """完整演示。"""
    print("=" * 60)
    print("  📊 Task B18 NL→SQL Agent Demo")
    print("=" * 60)
    print(f"\n  🗄️  Database: {db_path}")
    print(f"  🧑 Query: {query}")

    agent = SQLAgent(db_path)

    # Schema 预览
    schema = agent.schema
    print(f"\n  📐 Schema:")
    for t in schema["tables"]:
        cols = ", ".join(f"{c['name']}:{c['type']}" for c in t["columns"])
        print(f"     {t['name']}({cols})")

    # 执行
    result = agent.ask(query)

    print(f"\n  🔧 SQL: {result['sql']}")
    print(f"  🛡️  Safe: {result['safe']}")
    print(f"  📦 Result ({len(result['result'])} rows):")
    for r in result["result"][:10]:
        print(f"     {dict(r)}")

    print(f"\n  💬 Answer: {result['answer']}")
    print("\n" + "=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="NL→SQL Agent Demo")
    parser.add_argument("--db", default=str(Path(__file__).resolve().parent / "test.db"),
                        help="SQLite DB 路径")
    parser.add_argument("--query", default="研发部有多少员工？",
                        help="自然语言查询")
    args = parser.parse_args()

    run_demo(args.db, args.query)
