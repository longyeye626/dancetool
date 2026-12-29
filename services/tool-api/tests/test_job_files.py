"""**`job_files`（产物附件登记）**的判据（实施计划 **T20-B1** · 方案 §5.4）。

⚠️ **本文件守四件事**：

* **表存在**（建表落地了 · 不是「计划里写着」）；
* **幂等**（旧库 `init_db` **不受影响** · 既有行**不被破坏**）；
* **写入端**（`repository.write_job_file` / `list_job_files` · 重复登记 = 覆盖）；
* **主键 = `(job_id, kind)`**（一条作业的同一类产物**只有一份登记**）。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from tool_api import db, repository


def _columns(connection: sqlite3.Connection, table: str) -> list[str]:
    """库里某张表的列名。

    :param connection: 数据库连接
    :param table: 表名
    :returns: 列名列表
    """
    rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
    return [str(row["name"]) for row in rows]


def test_the_job_files_table_is_built_with_the_specified_columns(tmp_path: Path) -> None:
    """**`job_files` 表真的建出来了**（方案 §5.4 的三列）。

    ⚠️ **反例**：把建表语句从 `db.SCHEMA` 里拿掉 → 表**不存在** → 本用例**红**。

    :param tmp_path: pytest 的临时目录
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    with db.session(db_path) as connection:
        assert _columns(connection, "job_files") == ["job_id", "kind", "path"]


def test_init_db_is_idempotent_and_keeps_the_existing_rows(tmp_path: Path) -> None:
    """**建表是幂等的**（旧库 `init_db` 后**不受影响** · 既有行**不被破坏**）。

    ⚠️ **为什么要有这条**：`CREATE TABLE IF NOT EXISTS` 对**已存在的表**是空操作
    → 但**缺表**的旧库必须**补上** → 补表**不许**把既有的行**清掉**。

    :param tmp_path: pytest 的临时目录
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    with db.session(db_path) as connection:
        connection.execute("INSERT INTO settings (key, value) VALUES ('probe', 'kept')")
    # ⚠️ **模拟「这张表还不存在」的旧库**（比「旧库缺列」更极端的一种）
    with db.session(db_path) as connection:
        connection.execute("DROP TABLE job_files")

    db.init_db(db_path)
    with db.session(db_path) as connection:
        assert _columns(connection, "job_files") == ["job_id", "kind", "path"]
        row = connection.execute("SELECT value FROM settings WHERE key = 'probe'").fetchone()
        assert row is not None, "建表**不许**破坏既有行"
        assert str(row["value"]) == "kept"


def test_a_job_file_can_be_written_and_listed(tmp_path: Path) -> None:
    """**写入端**真的能写、能读（`write_job_file` / `list_job_files`）。

    :param tmp_path: pytest 的临时目录
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    with db.session(db_path) as connection:
        written = repository.write_job_file(
            connection,
            job_id="job_w",
            kind="beats",
            path="jobs/job_w/beats.json",
        )
        assert written["job_id"] == "job_w"
        assert written["kind"] == "beats"
        assert written["path"] == "jobs/job_w/beats.json"
        listed = repository.list_job_files(connection, "job_w")
        assert len(listed) == 1
        assert listed[0]["kind"] == "beats"


def test_registering_the_same_kind_twice_keeps_one_row(tmp_path: Path) -> None:
    """**同一类产物只登记一份**（主键 = `(job_id, kind)` → 重复登记 = 覆盖）。

    ⚠️ **为什么**：断点续跑判据要读这份清单 → 同一类产物**攒出好几行**
    → 「缺一即重跑」的判据会**看着清单猜** → 清单**必须**是一对一的。

    :param tmp_path: pytest 的临时目录
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    with db.session(db_path) as connection:
        repository.write_job_file(
            connection, job_id="job_w", kind="beats", path="jobs/job_w/beats.json"
        )
        repository.write_job_file(
            connection, job_id="job_w", kind="beats", path="jobs/job_w/beats-v2.json"
        )
        listed = repository.list_job_files(connection, "job_w")
    assert len(listed) == 1
    assert listed[0]["path"] == "jobs/job_w/beats-v2.json"
