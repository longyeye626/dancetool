"""**五张表的字段逐条对齐**（方案 §5.4 · 实施计划 §6.1）。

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

#: 五张表（方案 §5.4 · `job_logs` 自 T20 起有写入端）。
TABLES: tuple[str, ...] = ("jobs", "materials", "requests", "settings", "job_logs")

#: **尚未建表**的表（人工留痕 · 附录 B **T20-B1**）——
#: ⚠️ **前向指针不许指向已关闭的任务**（审计 BA2 / BA7 同族）：
#: `job_files` 仍属 **T20-B1**（未开工）→ 这里**断言它确实还没建**
#: （免得「已建」与「登记为待办」各说各话）。
PENDING_TABLES: tuple[str, ...] = ("job_files",)


def _spec_fields() -> dict[str, list[str]]:
    """从方案 §5.4 读出各表的字段清单。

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


def test_every_table_carries_every_field_of_the_specification(tmp_path: Path) -> None:
    """**逐条对齐**：方案 §5.4 的每个字段都在库里。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    expected = _spec_fields()
    with db.session(db_path) as connection:
        for table, fields in expected.items():
            columns = _db_columns(connection, table)
            missing = [field for field in fields if field not in columns]
            assert missing == [], f"表 {table} 缺方案 §5.4 里的字段：{missing}"


def test_the_database_has_exactly_the_five_tables(tmp_path: Path) -> None:
    """**五张表**（不多不少 —— `job_logs` 自 **T20** 起已建；`job_files` 仍属 **T20-B1**）。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    with db.session(db_path) as connection:
        rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    names = sorted(str(row["name"]) for row in rows)
    assert names == ["job_logs", "jobs", "materials", "requests", "settings"]


def test_the_pending_tables_are_really_not_built_yet(tmp_path: Path) -> None:
    """**待办表确实还没建**（`job_files` · 人工留痕 · 附录 B **T20-B1**）。

    ⚠️ **为什么要有这条**：计划 §6.1 的 SQL 块里**列着** `job_files`
    → 若它**悄悄建好了**，而台账仍写「尚未实现」→ **几层各说各话**（且不报错）。
    → 本条把「还没建」**变成可断言的事实**；等 T20-B1 落地时**同步改这一条**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    with db.session(db_path) as connection:
        rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    names = {str(row["name"]) for row in rows}
    for table in PENDING_TABLES:
        assert table not in names, f"{table} 已建表 → 台账「尚未实现（附录 B T20-B1）」必须同批更新"
