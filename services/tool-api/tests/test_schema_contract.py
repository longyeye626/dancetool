"""**四张表的字段逐条对齐**（方案 §5.4 · 实施计划 §6.1）。

⚠️ **这一条是「逐条比对」的载体**：字段清单**从 `实施方案.md` §5.4 里读**
（不抄一份）→ 规格改了 → 这条立刻变红。
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from helpers import REPO_ROOT
from tool_api import db

#: 唯一真相源（方案）。
SPEC_PATH: Path = REPO_ROOT / "实施方案.md"

#: 四张表（方案 §5.4）。
TABLES: tuple[str, ...] = ("jobs", "materials", "requests", "settings")


def _spec_fields() -> dict[str, list[str]]:
    """从方案 §5.4 读出四张表的字段清单。

    :returns: 表名 → 字段名列表
    """
    text = SPEC_PATH.read_text(encoding="utf-8")
    section = text.split("### 5.4 SQLite 表", 1)[1].split("### 5.5", 1)[0]
    fields: dict[str, list[str]] = {}
    for table in TABLES:
        match = re.search(rf"^\s+{table}\s+\((.*?)\)", section, re.S | re.M)
        assert match is not None, f"方案 §5.4 里找不到表 {table}"
        fields[table] = [name.strip() for name in match.group(1).split(",") if name.strip()]
    return fields


def _db_columns(connection: sqlite3.Connection, table: str) -> list[str]:
    """库里某张表的列名。

    :param connection: 数据库连接
    :param table: 表名
    :returns: 列名列表
    """
    rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
    return [str(row["name"]) for row in rows]


def test_the_four_tables_carry_every_field_of_the_specification(tmp_path: Path) -> None:
    """**逐条对齐**：方案 §5.4 的每个字段都在库里。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    expected = _spec_fields()
    with db.session(db_path) as connection:
        for table, fields in expected.items():
            columns = _db_columns(connection, table)
            missing = [field for field in fields if field not in columns]
            assert missing == [], f"表 {table} 缺方案 §5.4 里的字段：{missing}"


def test_the_database_has_exactly_the_four_tables(tmp_path: Path) -> None:
    """**四张表**（不多不少 —— `job_logs` / `job_files` 属后续棒）。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    with db.session(db_path) as connection:
        rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    names = sorted(str(row["name"]) for row in rows)
    assert names == ["jobs", "materials", "requests", "settings"]
