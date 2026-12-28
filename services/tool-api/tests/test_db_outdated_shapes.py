"""**旧库的每一种形态都要「响亮 + 给出路」**（审计 **BK5** · P3）。

⚠️ **病灶（BK5）**：\`BI6\` 的列核对**排在建表脚本之后**
→ 旧库缺「**被索引引用的列**」（如 \`materials.status\` / \`jobs.queue\`）时
→ 建表脚本里的 \`CREATE INDEX\` **先炸 sqlite 原文**（\`no such column: status\`）
→ 那**不是** \`OutdatedDatabaseError\` → \`run()\` 的 \`except\` **接不住**
→ 用户看到**裸 traceback**（没有中文提示、没有出路）。

⚠️ **本文件守三件事**：

① **缺「被索引引用的列」**的旧库 → **当场拒**（\`OutdatedDatabaseError\` · 中文 + 出路）；
② **只有一张表**的旧库 → **当场拒**（同上）；
③ **启动路径**接住 \`sqlite3.OperationalError\` → **中文提示 + 出路**，**不许**裸 traceback。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from tool_api import Settings, create_app, db


def _old_database_missing_an_indexed_column(db_path: Path) -> None:
    """造一个**缺「被索引引用的列」**的旧库（\`materials\` 缺 \`status\`）。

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
                artist TEXT,
                version_type TEXT NOT NULL,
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
                updated_at TEXT NOT NULL,
                published_at TEXT
            );
            """
        )
        connection.commit()
    finally:
        connection.close()


def _old_database_with_only_the_jobs_table(db_path: Path) -> None:
    """造一个**只有 \`jobs\` 表**、且该表**缺 \`queue\`** 的旧库。

    :param db_path: 库文件
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    try:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                source_kind TEXT NOT NULL,
                source TEXT NOT NULL,
                status TEXT NOT NULL,
                stage TEXT NOT NULL,
                progress REAL NOT NULL DEFAULT 0,
                error TEXT,
                out_dir TEXT NOT NULL,
                material_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                lease_epoch INTEGER NOT NULL DEFAULT 0
            );
            """
        )
        connection.commit()
    finally:
        connection.close()


def test_an_old_database_missing_an_indexed_column_is_refused(tmp_path: Path) -> None:
    """**缺「被索引引用的列」**的旧库 → **当场拒**（审计 **BK5** · P3）。

    ⚠️ **反例**：把列核对**放回**建表脚本**之后** → \`CREATE INDEX\` 先炸
    \`sqlite3.OperationalError\`（**不是** \`OutdatedDatabaseError\`）→ 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    _old_database_missing_an_indexed_column(db_path)

    with pytest.raises(db.OutdatedDatabaseError) as raised:
        db.init_db(db_path)
    message = str(raised.value)
    assert "库结构过旧" in message, "旧库的报错必须**说人话**（审计 BK5）"
    assert "重建" in message, "旧库的报错必须**给出路**（审计 BK5）"
    assert "status" in message, "旧库的报错必须**点名缺哪一列**（审计 BK5）"


def test_an_old_database_with_only_the_jobs_table_is_refused(tmp_path: Path) -> None:
    """**只有一张表**的旧库 → **当场拒**（审计 **BK5** · P3）。

    ⚠️ **反例**：同上 → \`no such column: queue\` 先炸 → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    _old_database_with_only_the_jobs_table(db_path)

    with pytest.raises(db.OutdatedDatabaseError) as raised:
        db.init_db(db_path)
    message = str(raised.value)
    assert "库结构过旧" in message, "旧库的报错必须**说人话**（审计 BK5）"
    assert "重建" in message, "旧库的报错必须**给出路**（审计 BK5）"
    assert "queue" in message, "旧库的报错必须**点名缺哪一列**（审计 BK5）"


def test_the_app_refuses_to_start_on_an_old_database_missing_an_indexed_column(
    tmp_path: Path,
) -> None:
    """**建应用**时遇到那种旧库 → **当场拒**（审计 **BK5** · P3）。"""
    settings = Settings(workspace_root=tmp_path / "workspace")
    _old_database_missing_an_indexed_column(settings.db_path)

    with pytest.raises(db.OutdatedDatabaseError):
        create_app(settings)


def test_the_startup_turns_a_database_error_into_a_readable_message(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**启动路径兜住 \`sqlite3.OperationalError\`** → 中文提示 + 出路（审计 **BK5** · P3）。

    ⚠️ **为什么这条承重**：\`run()\` 原来只 \`except db.OutdatedDatabaseError\`
    → 别的 sqlite 错误 → **裸 traceback**（用户看不懂、没有出路）。
    → 现在**兜住**它 → **同样**给「重建库」的中文出路。

    ⚠️ **反例**：把 \`run()\` 里那条 \`except sqlite3.OperationalError\` 删掉
    → 本用例**红**。
    """
    from tool_api import app as app_module

    def boom(_db_path: Path) -> None:
        raise sqlite3.OperationalError("no such column: status")

    monkeypatch.setattr(app_module.db, "init_db", boom)

    with pytest.raises(SystemExit) as raised:
        app_module.run(Settings(workspace_root=tmp_path / "workspace"))
    message = str(raised.value)
    assert "重建" in message, "启动失败必须**给出路**（审计 BK5）"
    assert "no such column: status" in message, "启动失败必须**保留 sqlite 原文**（定位用）"


def test_a_fresh_database_still_starts(tmp_path: Path) -> None:
    """**新库照常起**（审计 **BK5** · P3 · 不许误伤正常路径）。"""
    settings = Settings(workspace_root=tmp_path / "workspace")
    db.init_db(settings.db_path)
    app = create_app(settings)
    assert app.title != ""
