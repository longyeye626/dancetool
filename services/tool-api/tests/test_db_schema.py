"""**库结构的守门**（审计 **BI6** · P3 —— 旧库**无迁移**的失败形态）。

⚠️ **本文件守的是「失败形态要响亮、要给出路」**：本项目**没有迁移机制**
（加列 = 旧库必须重建）→ 旧写法让 `sqlite3.OperationalError` **未捕获**
→ HTTP **500** + 一句用户看不懂的 sqlite 原文
（`table materials has no column named artist`）。

⚠️ **本文件守三件事**：

① **列清单不许与 `SCHEMA` 漂移**（少一列 / 多一列都红）；
② **旧库 → 建库时就明确报错**（`OutdatedDatabaseError` · 中文提示 + 出路）；
③ **运行期兜底**：万一还是撞上 `OperationalError` → 给出**可读**的中文提示。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tool_api import Settings, create_app, db


def _old_database(db_path: Path) -> None:
    """造一个**加列之前**的旧库（`materials` 缺 `artist` / `updated_at`）。

    :param db_path: 库文件
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    try:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS materials (
                id TEXT PRIMARY KEY,
                song TEXT NOT NULL,
                version_type TEXT NOT NULL,
                status TEXT NOT NULL,
                path TEXT NOT NULL,
                source_url TEXT NOT NULL,
                license TEXT NOT NULL,
                license_evidence TEXT NOT NULL,
                reviewer TEXT NOT NULL,
                reviewed_at TEXT NOT NULL,
                source_kind TEXT,
                source_captured_at TEXT NOT NULL,
                stage_rotation REAL NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                published_at TEXT
            );
            """
        )
        connection.commit()
    finally:
        connection.close()


def test_the_expected_columns_match_a_freshly_created_database(tmp_path: Path) -> None:
    """**列清单不许与 `SCHEMA` 漂移**（审计 **BI6** · P3）。

    ⚠️ **为什么承重**：`_EXPECTED_COLUMNS` 是「库够不够新」的**判据**
    → 它自己漂了 → 判据失效 → 旧库又被放过。

    ⚠️ **反例**：给 `db.SCHEMA` 的 `materials` 加一列却没改 `_EXPECTED_COLUMNS`
    → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    try:
        for table, expected in db._EXPECTED_COLUMNS.items():
            rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
            actual = tuple(str(row["name"]) for row in rows)
            assert set(actual) == set(expected), (
                f"表 {table} 的列清单与 db._EXPECTED_COLUMNS 不一致（审计 BI6）"
                f"：多 = {sorted(set(actual) - set(expected))}"
                f" / 缺 = {sorted(set(expected) - set(actual))}"
            )
    finally:
        connection.close()


def test_building_the_app_on_an_outdated_database_says_so_in_chinese(tmp_path: Path) -> None:
    """**旧库 → 建库时就说「库结构过旧 · 请重建」**（审计 **BI6** · P3）。

    ⚠️ **为什么这是推荐的那条路（①）**：响亮 + **给出路**
    → 而不是「跑起来之后每个写操作报一句 sqlite 原文」。

    ⚠️ **反例**：把 `init_db` 里的 `_assert_columns_are_current` 去掉
    → 旧库**照样起得来** → 错误推迟到请求期 → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    _old_database(db_path)

    with pytest.raises(db.OutdatedDatabaseError) as raised:
        db.init_db(db_path)
    message = str(raised.value)
    assert "库结构过旧" in message, "旧库的报错必须**说人话**（审计 BI6）"
    assert "重建" in message, "旧库的报错必须**给出路**（审计 BI6）"
    assert "artist" in message, "旧库的报错必须**点名缺哪一列**（审计 BI6）"


def test_the_app_refuses_to_start_on_an_outdated_database(tmp_path: Path) -> None:
    """**应用在旧库上起不来**（审计 **BI6** · P3）。

    ⚠️ **为什么**：旧库的**写**路径全坏 → 让它**起得来**只会把错误推迟到
    「用户登记素材的那一刻」→ 现在**启动即拒**。

    ⚠️ **反例**：把 `create_app` 里的 `db.init_db` 调用删掉 → 本用例**红**。
    """
    settings = Settings(workspace_root=tmp_path / "workspace")
    _old_database(settings.db_path)

    with pytest.raises(db.OutdatedDatabaseError):
        create_app(settings)


def test_the_api_turns_a_database_operational_error_into_a_readable_message(
    client: TestClient,
) -> None:
    """**运行期兜底**：`OperationalError` → **可读**的中文提示（审计 **BI6** · P3）。

    ⚠️ **为什么还要这一层**：`init_db` 只在**启动时**跑 → 库文件**之后**被换成
    旧库（拷贝 / 同步盘覆盖）→ 运行期仍可能撞上 → 那时**必须**是**可读**的。

    ⚠️ **反例**：把 `_http_error` 里那条 `OperationalError` 分支删掉
    → 回到**未捕获** → 500 + sqlite 原文 → 本用例**红**。
    """
    from tool_api.app import _http_error

    error = _http_error(sqlite3.OperationalError("no such column: artist"))
    assert error.status_code == 500
    detail = str(error.detail)
    assert "重建" in detail, "库出错的提示必须**给出路**（审计 BI6）"
    assert "no such column: artist" in detail, "库出错的提示必须**保留 sqlite 原文**（定位用）"


def test_the_database_error_is_not_misreported_as_a_client_error(
    client: TestClient,
) -> None:
    """**库坏了不是调用方的错** → **不许**报成 4xx（审计 **BI6** · P3）。

    ⚠️ **反例**：把那条分支的状态码改成 422 → 调用方会以为「请求写错了」
    → **重试永远失败** → 本用例**红**。
    """
    from tool_api.app import _http_error

    error = _http_error(sqlite3.OperationalError("no such column: artist"))
    assert error.status_code >= 500, "库结构问题**不是**调用方的请求问题（审计 BI6）"
