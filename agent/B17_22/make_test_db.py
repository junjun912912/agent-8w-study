"""
agent/B17_22/make_test_db.py — 生成 test.db fixture
================================================
包含：
  departments (5 条)
  employees   (20 条，含 name/age/department_id/salary/hire_date)
运行：uv run python agent/B17_22/make_test_db.py
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parent / "test.db"


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS departments (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS employees (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT NOT NULL,
    age            INTEGER NOT NULL CHECK (age > 0),
    department_id  INTEGER NOT NULL REFERENCES departments(id),
    salary         REAL    NOT NULL CHECK (salary > 0),
    hire_date      TEXT    NOT NULL
);
"""

DEPARTMENTS = [
    ("研发部",),
    ("市场部",),
    ("人事部",),
    ("财务部",),
    ("销售部",),
]

EMPLOYEES = [
    # (name, age, department_id, salary, hire_date)
    ("张三", 32, 1, 25000.00, "2020-03-15"),
    ("李四", 28, 1, 20000.00, "2021-06-01"),
    ("王五", 35, 1, 30000.00, "2019-01-10"),
    ("赵六", 26, 2, 18000.00, "2022-08-20"),
    ("孙七", 30, 2, 22000.00, "2021-11-05"),
    ("周八", 42, 2, 35000.00, "2018-05-12"),
    ("吴九", 24, 3, 15000.00, "2023-01-08"),
    ("郑十", 29, 3, 20000.00, "2020-07-22"),
    ("陈一", 38, 4, 40000.00, "2017-09-30"),
    ("钱二", 27, 4, 19000.00, "2022-03-14"),
    ("冯三", 31, 5, 28000.00, "2019-12-18"),
    ("褚四", 25, 5, 16000.00, "2023-05-01"),
    ("卫五", 33, 1, 27000.00, "2020-09-25"),
    ("蒋六", 28, 2, 21000.00, "2021-02-17"),
    ("沈七", 45, 4, 50000.00, "2016-04-01"),
    ("韩八", 22, 3, 14000.00, "2023-10-10"),
    ("杨九", 36, 5, 32000.00, "2018-07-07"),
    ("朱十", 30, 1, 24000.00, "2020-11-11"),
    ("秦一", 29, 2, 23000.00, "2021-08-30"),
    ("尤二", 40, 5, 45000.00, "2017-02-28"),
]


def make_db() -> Path:
    # 删除旧文件确保幂等
    if DB.exists():
        DB.unlink()

    conn = sqlite3.connect(str(DB))
    cur = conn.cursor()

    cur.executescript(SCHEMA_SQL)
    cur.executemany("INSERT INTO departments(name) VALUES (?)", DEPARTMENTS)
    cur.executemany(
        "INSERT INTO employees(name, age, department_id, salary, hire_date) VALUES (?, ?, ?, ?, ?)",
        EMPLOYEES,
    )
    conn.commit()

    # 打印结构
    print(f"✅ test.db 已生成: {DB}  ({DB.stat().st_size / 1024:.1f} KB)\n")

    print("  📊 表结构:")
    for table in ["departments", "employees"]:
        cols = cur.execute(f"PRAGMA table_info({table})").fetchall()
        print(f"     {table}:")
        for c in cols:
            print(f"        {c[1]:15} {c[2]:10} pk={c[5]}")

    print("\n  📊 行数:")
    for table in ["departments", "employees"]:
        n = cur.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"     {table}: {n}")

    conn.close()
    return DB


if __name__ == "__main__":
    make_db()
