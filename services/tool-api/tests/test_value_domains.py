"""**取值机的 CHECK 约束逐列验证**（审计 **BA6** · P3）。

⚠️ **这一条为什么单开一个文件**：审计方实测「删掉 `materials.status` / `jobs.queue` /
`jobs.progress` 的 CHECK → **三条全部存活**」→ 原来**只有** `jobs.stage` 一条被证明
→ 这正是「**登记了 ≠ 会被验**」的同族（守卫**自己的前提**被改弱 → 全套一声不响）。

本文件把**每个受控列**各来一条**拒绝型**反例：
**绕过应用层**（直接 `INSERT` 非法值）→ **必须** `sqlite3.IntegrityError`
→ 非法值**进不去库**（不止靠应用层自觉）。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from tool_api import db

#: 固定时间戳（建行用）。
NOW: str = "2026-12-27T12:00:00+00:00"


def _job_insert(**overrides: object) -> tuple[str, tuple[object, ...]]:
    """拼一条 `jobs` 的 INSERT（**默认值合法** → 只让被测的那一列非法）。

    :param overrides: 要覆盖的列
    :returns: （SQL · 参数）
    """
    values: dict[str, object] = {
        "id": "job_domain",
        "source_kind": "url",
        "source": "https://example.com/clip",
        "queue": "inference",
        "status": "queued",
        "stage": "imported",
        "progress": 0.0,
        "out_dir": "jobs/job_domain",
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    return f"INSERT INTO jobs ({columns}) VALUES ({placeholders})", tuple(values.values())


def test_the_database_refuses_an_illegal_job_queue(tmp_path: Path) -> None:
    """**`jobs.queue` 的 CHECK**（取值机 = `inference` / `export`）。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    sql, params = _job_insert(queue="everything")
    with db.session(db_path) as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, params)


def test_the_database_refuses_an_illegal_job_status(tmp_path: Path) -> None:
    """**`jobs.status` 的 CHECK**（取值机 = `queued` / `running` / `done` /
    `failed` / `canceled`）。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    sql, params = _job_insert(status="sleeping")
    with db.session(db_path) as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, params)


def test_the_database_refuses_an_illegal_job_stage(tmp_path: Path) -> None:
    """**`jobs.stage` 的 CHECK**（有序取值机 · 阶段不许凭空多出来）。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    sql, params = _job_insert(stage="teleported")
    with db.session(db_path) as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, params)


def test_the_database_refuses_an_out_of_range_job_progress(tmp_path: Path) -> None:
    """**`jobs.progress` 的 CHECK**（取值域 = 0 ~ 1）。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    sql, params = _job_insert(progress=1.5)
    with db.session(db_path) as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, params)


def test_the_database_refuses_an_illegal_job_source_kind(tmp_path: Path) -> None:
    """**`jobs.source_kind` 的 CHECK**（取值机 = `url` / `local`）。

    ⚠️ **反例**：把这条 CHECK 删掉 → 直插 `telegram` **被接受**（不报错）→ 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    sql, params = _job_insert(source_kind="telegram")
    with db.session(db_path) as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, params)


def test_the_database_refuses_an_illegal_material_source_kind(tmp_path: Path) -> None:
    """**`materials.source_kind` 的 CHECK**（取值机 = `url` / `local`）。

    ⚠️ **审计 **BK1** · **P2**：这一列的取值域**从未被登记成口径** → 库层**没有 CHECK**
    → 来源记录可落**任意字符串**（**不报错**）→ 而 `jobs.source_kind` **有** CHECK
    → **两列口径不同** = 「几层各说各话」。

    ⚠️ **反例**：把这条 CHECK 删掉 → 直插 `not-a-kind` **被接受**（不报错）
    → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    with db.session(db_path) as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO materials (id, song, version_type, status, path, source_url, license,"
            " license_evidence, reviewer, reviewed_at, source_kind, source_captured_at,"
            " created_at, updated_at)"
            " VALUES ('m1__song__edit01', 'song', 'fancam', 'draft',"
            " 'materials/m1__song__edit01', 'https://example.com/src', 'owned', 'license/a.eml',"
            " 'tester', ?, 'not-a-kind', ?, ?, ?)",
            (NOW, NOW, NOW, NOW),
        )


def test_the_database_refuses_an_out_of_range_material_stage_rotation(tmp_path: Path) -> None:
    """**`materials.stage_rotation` 的 CHECK**（取值域 = ±2π）。

    ⚠️ **为什么**：它是**机位角**（`AGENTS.md` §3.1）→ 写坏 = **8 点方位系统性错位且不报错**。
    ⚠️ **反例**：把这条 CHECK 删掉 → 直插 `999.0` **被接受**（不报错）→ 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    with db.session(db_path) as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO materials (id, song, version_type, status, path, source_url, license,"
            " license_evidence, reviewer, reviewed_at, source_captured_at, stage_rotation,"
            " created_at, updated_at)"
            " VALUES ('m1__song__edit01', 'song', 'fancam', 'draft',"
            " 'materials/m1__song__edit01', 'https://example.com/src', 'owned', 'license/a.eml',"
            " 'tester', ?, ?, 999.0, ?, ?)",
            (NOW, NOW, NOW, NOW),
        )


def test_the_database_refuses_an_illegal_material_status(tmp_path: Path) -> None:
    """**`materials.status` 的 CHECK**（法务状态位：`published` / `taken_down` 必须在其中）。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    with db.session(db_path) as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO materials (id, song, version_type, status, path, source_url, license,"
            " license_evidence, reviewer, reviewed_at, source_captured_at, created_at,"
            " updated_at)"
            " VALUES ('m1__song__edit01', 'song', 'fancam', 'vanished',"
            " 'materials/m1__song__edit01',"
            " 'https://example.com/src', 'owned', 'license/a.eml', 'tester', ?, ?, ?, ?)",
            (NOW, NOW, NOW, NOW),
        )


def test_the_database_refuses_an_illegal_request_status(tmp_path: Path) -> None:
    """**`requests.status` 的 CHECK**（反馈闭环的状态机）。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    with db.session(db_path) as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO requests (song, requester, source_channel, status, created_at)"
            " VALUES ('song', '某位舞者', 'wechat', 'ignored', ?)",
            (NOW,),
        )
