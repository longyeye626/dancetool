"""**导出那一格的状态推进 = 条件更新（CAS）**（审计 **CC3 · P3**）。

⚠️ **病灶**：导出要跑**几分钟** → 这段时间里素材的状态**可能被别人改掉**
（例如 `PATCH /api/materials/{id}/status` → `taken_down`）
→ 旧写法「跑完导出再**无条件** UPDATE」= **TOCTOU**
→ 我们的写**把别人的决定盖回去**（**不报错**）。

⚠️ **本文件守三件事**：

① **推进成功**时状态位真的变成 `exported`（许可型）；
② **状态已被别人改过**时 → **受影响行数为 0** → 返回 `False` → 调用方**明确失败**
   （**不许**覆盖别人的决定 · 拒绝型）；
③ **期望状态只许 `reviewed`** → 别的值**当场拒**（拒绝型）。

⚠️ **判据分型**：① = **许可型**；②③ = **拒绝型**。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from tool_api import db, repository

#: 素材 id（**格式**由 schema 的 `id` 约束）。
MATERIAL_ID: str = "cas_song__music_show__edit01"

#: 固定时间戳（建行用）。
NOW: str = "2026-12-27T12:00:00+00:00"


def _seed_material(db_path: Path, *, status: str) -> None:
    """建一条素材（状态位可注入）。

    :param db_path: 库文件
    :param status: 状态位
    """
    with db.session(db_path) as conn:
        conn.execute(
            "INSERT INTO materials (id, song, artist, version_type, status, path, source_url,"
            " license, license_evidence, reviewer, reviewed_at, source_captured_at,"
            " content_kind, stage_rotation, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                MATERIAL_ID,
                "cas_song",
                "某组合",
                "music_show",
                status,
                f"materials/{MATERIAL_ID}",
                "https://example.com/source",
                "owned",
                "license/authorization.eml",
                "tester",
                "2026-12-27T12:00:00+00:00",
                "2026-12-27T12:00:00+00:00",
                "editorial",
                0.0,
                "2026-12-27T12:00:00+00:00",
                "2026-12-27T12:00:00+00:00",
            ),
        )


def test_the_cas_advances_reviewed_to_exported(tmp_path: Path) -> None:
    """**条件更新**把 `reviewed` 推进到 `exported`（许可型）。

    ⚠️ **反例**：把条件更新改成「无条件 UPDATE」→ 本用例**仍绿**
    → 所以**必须**有下面那条「状态已被改过」的用例（**反例不许只写一半**）。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_material(db_path, status="reviewed")

    with db.session(db_path) as conn:
        advanced = repository.compare_and_set_material_status_to_exported(
            conn,
            MATERIAL_ID,
            expected_status="reviewed",
            now=NOW,
        )
    assert advanced is True, "状态没被别人改过 → 条件更新**必须**改到"

    with db.session(db_path) as conn:
        material = repository.get_material(conn, MATERIAL_ID)
    assert material is not None
    assert str(material["status"]) == "exported"


def test_the_cas_refuses_when_the_status_has_already_changed(tmp_path: Path) -> None:
    """**状态已被别人改过** → **受影响行数为 0** → **不许**覆盖（拒绝型）。

    ⚠️ **反例**：把条件更新改成「无条件 UPDATE」→ 本用例**红**
    → 别人的 `taken_down` 被我们的写**盖回** `exported`（**不报错**）。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_material(db_path, status="taken_down")

    with db.session(db_path) as conn:
        advanced = repository.compare_and_set_material_status_to_exported(
            conn,
            MATERIAL_ID,
            expected_status="reviewed",
            now=NOW,
        )
    assert advanced is False, "状态已被别人改过 → 条件更新**必须**拒绝（不许覆盖）"

    with db.session(db_path) as conn:
        material = repository.get_material(conn, MATERIAL_ID)
    assert material is not None
    assert str(material["status"]) == "taken_down", "**不许**把别人的状态盖回去"


def test_the_cas_refuses_any_other_source_status(tmp_path: Path) -> None:
    """**期望状态只许 `reviewed`** → 别的值**当场拒**（拒绝型）。

    ⚠️ **为什么**：导出那一格只走 `reviewed → exported` → 别的起点**都是非法的**
    → **当场拒**比「悄悄改状态」好（状态标签不许与事实不符）。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_material(db_path, status="draft")

    with db.session(db_path) as conn, pytest.raises(ValueError):
        repository.compare_and_set_material_status_to_exported(
            conn,
            MATERIAL_ID,
            expected_status="draft",
            now=NOW,
        )
