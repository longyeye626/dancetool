"""**导出那一格**（实施计划 **§11** · 阶段 ⑧ · **T27**）的判据。

⚠️ **判据分型**：

* 「导出产物**落 staging**」= **许可型**（必须发生）；
* 「产物**登记进 `job_files`**（路径**相对**）」= **许可型**；
* 「`reviewed → exported` 走**既有状态机**」= **拒绝型**（跳级 / 回退被拒）；
* 「产物缺了 → **先补跑那一格**」= **许可型**（审计 **CA3** 的导出侧）；
* 「导出页**必须**走共享层的 `drawFormation`」= **拒绝型**（源码级 · R10）。

⚠️ **本文件不依赖浏览器、不依赖 ffmpeg**：导出驱动**注入**（`run_export` 替换成
  「把四件产物写进 staging」的替身）→ 单测只考**接线**（落点 / 登记 / 状态机 / 判据）。

⚠️ **真跑 Playwright + ffmpeg** 的那部分在 `test_worker_export_integration.py`
（**可选集成测试** · 默认**跳过并打印原因**）。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import make_worker, seed_job
from pipeline.export import EXPORT_ARTIFACTS, export_staging_dir
from pipeline.store import Workspace
from tool_api import db, repository
from tool_api.clock import FixedClock
from tool_worker import handlers

#: 素材 id（**格式**由 schema 的 `id` 约束）。
MATERIAL_ID: str = "cam_song__music_show__edit01"


def _seed_material(db_path: Path, material_id: str, *, status: str = "reviewed") -> None:
    """建一条素材（状态位可注入）。

    :param db_path: 库文件
    :param material_id: 素材 id
    :param status: 状态位
    """
    with db.session(db_path) as conn:
        conn.execute(
            "INSERT INTO materials (id, song, artist, version_type, status, path, source_url,"
            " license, license_evidence, reviewer, reviewed_at, source_captured_at,"
            " content_kind, stage_rotation, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                material_id,
                "cam_song",
                "某组合",
                "music_show",
                status,
                f"materials/{material_id}",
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


def _write_package(workspace: Workspace, material_id: str) -> Path:
    """把一份**最小**的 `package.json` 写进素材目录。

    :param workspace: 工作区
    :param material_id: 素材 id
    :returns: 包路径
    """
    material_dir = workspace.ensure_material(material_id)
    package = material_dir / "package.json"
    package.write_text('{"schema_version": 1}\n', encoding="utf-8", newline="\n")
    return package


def _fake_export(workspace: Workspace, material_id: str) -> None:
    """**导出驱动的替身**（把四件产物写进 staging）。

    :param workspace: 工作区
    :param material_id: 素材 id
    """
    target = export_staging_dir(workspace, material_id)
    target.mkdir(parents=True, exist_ok=True)
    for _kind, filename in EXPORT_ARTIFACTS:
        (target / filename).write_bytes(b"fake-export-product\n")


@pytest.fixture
def export_env(
    db_path: Path, workspace: Workspace, clock: FixedClock, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Workspace]:
    """**导出那一格的环境**（素材 + 包 + 替身驱动）。

    :param db_path: 库文件
    :param workspace: 工作区
    :param clock: 固定时钟
    :param monkeypatch: pytest 的补丁器
    :returns: （库文件 · 工作区）
    """
    _seed_material(db_path, MATERIAL_ID)
    _write_package(workspace, MATERIAL_ID)
    monkeypatch.setattr(
        handlers,
        "run_export",
        lambda **kwargs: _fake_export(kwargs["workspace"], kwargs["material_id"]),
    )
    return db_path, workspace


def test_the_export_products_land_in_staging_not_in_materials(
    db_path: Path,
    export_env: tuple[Path, Workspace],
    clock: FixedClock,
) -> None:
    """**导出产物落 `staging/<material_id>/`**（**不碰** `materials/`）。

    ⚠️ **为什么**：计划 §5.3 + §11.5 → 导出产物**待人工确认后 publish**
    → 落 `materials/` = **提前发布**（且**不报错**）。

    ⚠️ **反例**：把落点改成 `materials/<id>/` → 本用例**红**。
    """
    _db, workspace = export_env
    seed_job(
        db_path, job_id="job_export", queue="export", stage="reviewed", material_id=MATERIAL_ID
    )
    worker = make_worker(db_path=db_path, workspace=workspace, clock=clock, queue="export")
    worker.run_once()

    staging = export_staging_dir(workspace, MATERIAL_ID)
    for _kind, filename in EXPORT_ARTIFACTS:
        assert (staging / filename).is_file(), f"导出产物没落在 staging：{filename}"
        material_copy = workspace.materials_root / MATERIAL_ID / filename
        assert not material_copy.exists(), f"导出产物**不许**进素材目录：{filename}"


def test_the_export_products_are_registered_in_job_files(
    db_path: Path,
    export_env: tuple[Path, Workspace],
    clock: FixedClock,
) -> None:
    """**导出那一格的产物登记进 `job_files`**（审计 **CA3** 的硬条件）。

    ⚠️ **为什么**：断点续跑判据（「`jobs.stage` + 登记的产物是否齐全」）**看不见**导出那一格
    → 导出产物被人删了也**不知道** → **白跑一遍**（**不报错**）。

    ⚠️ **反例**：把导出那一格从 `_STAGE_ARTIFACTS` 里去掉 → 本用例**红**。
    """
    _db, workspace = export_env
    seed_job(
        db_path, job_id="job_export", queue="export", stage="reviewed", material_id=MATERIAL_ID
    )
    worker = make_worker(db_path=db_path, workspace=workspace, clock=clock, queue="export")
    worker.run_once()

    with db.session(db_path) as conn:
        listed = repository.list_job_files(conn, "job_export")
    kinds = {row["kind"] for row in listed}
    for kind, _filename in EXPORT_ARTIFACTS:
        assert kind in kinds, f"导出产物 {kind} **没有**被登记（审计 CA3）"
    for row in listed:
        path = str(row["path"])
        assert not path.startswith("/"), "登记的路径**相对**工作区根目录"
        assert ".." not in path.split("/"), "登记的路径**不许**含 `..`"
        assert path.startswith("staging/"), f"导出产物的登记路径应在 staging 下：{path}"
        assert (workspace.root / path).is_file(), f"登记的路径**必须**指向真实文件：{path}"


def test_the_artifact_kinds_can_be_mapped_back_to_the_export_stage() -> None:
    """**产物类别能反查回产出它的那一格**（断点续跑判据的**反查表**）。

    ⚠️ **反例**：把导出那一格从 `_STAGE_ARTIFACTS` 里去掉 → 反查表**没有**那几类
    → 续跑判据**找不到**该补跑哪一格 → 本用例**红**。
    """
    for kind, _filename in EXPORT_ARTIFACTS:
        assert handlers.ARTIFACT_HANDLERS.get(kind) == "export", (
            f"产物类别 {kind} 反查不到导出那一格（审计 CA3）"
        )
    assert handlers.stage_artifacts("export", Path("staging/x")) != (), (
        "导出那一格**必须**有产物清单（审计 CA3 的硬条件）"
    )


def test_the_material_status_moves_from_reviewed_to_exported(
    db_path: Path,
    export_env: tuple[Path, Workspace],
    clock: FixedClock,
) -> None:
    """**`reviewed → exported`**（走**既有状态机**）。

    ⚠️ **反例**：导出成功却**不改**状态位 → 素材库里它**还是**「已审核」
    → 下游（发布）**看不到**它导出过 → 本用例**红**。
    """
    _db, workspace = export_env
    seed_job(
        db_path, job_id="job_export", queue="export", stage="reviewed", material_id=MATERIAL_ID
    )
    worker = make_worker(db_path=db_path, workspace=workspace, clock=clock, queue="export")
    worker.run_once()

    with db.session(db_path) as conn:
        material = repository.get_material(conn, MATERIAL_ID)
    assert material is not None
    assert str(material["status"]) == "exported", "导出成功后状态位**必须**是 exported"


def test_a_skipped_status_transition_is_refused(
    db_path: Path,
    workspace: Workspace,
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**`draft → exported` 是跳级** → **当场拒**（既有状态机）。

    ⚠️ **反例**：不管状态位直接写成 `exported` → 没过人工审核的素材**也**能导出
    → 本用例**红**。
    """
    _seed_material(db_path, MATERIAL_ID, status="draft")
    _write_package(workspace, MATERIAL_ID)
    monkeypatch.setattr(
        handlers,
        "run_export",
        lambda **kwargs: _fake_export(kwargs["workspace"], kwargs["material_id"]),
    )
    seed_job(
        db_path, job_id="job_export", queue="export", stage="reviewed", material_id=MATERIAL_ID
    )
    worker = make_worker(db_path=db_path, workspace=workspace, clock=clock, queue="export")
    outcome = worker.run_once()
    assert outcome is not None
    assert outcome.result == "failed", "跳级的状态迁移**必须**被拒"

    with db.session(db_path) as conn:
        material = repository.get_material(conn, MATERIAL_ID)
    assert material is not None
    assert str(material["status"]) == "draft", "被拒的迁移**不许**改状态位"


def test_a_missing_product_is_still_registered(
    db_path: Path,
    export_env: tuple[Path, Workspace],
    clock: FixedClock,
) -> None:
    """**「该格应有却没有的产物」也登记**（审计 **CA3** 的导出侧）。

    ⚠️ **为什么**：旧写法「文件不在就跳过」→ 那一格在 `job_files` 里**没有登记**
    → 断点续跑判据**分不开**「这一格本来就没产物」与「产物被人删了」
    → 续跑**直接往下跑** → 后面每一格**缺上游产物** → **白跑一遍**（**不报错**）。

    ⚠️ **反例**：把「缺的那一件」**跳过不登记** → 本用例**红**。
    """
    _db, workspace = export_env
    seed_job(
        db_path, job_id="job_export", queue="export", stage="reviewed", material_id=MATERIAL_ID
    )

    def partial_export(context: object) -> None:
        """**只产出三件**的导出处理器（模拟「有一件没出来」）。"""
        job_context = context
        target = export_staging_dir(job_context.workspace, MATERIAL_ID)
        target.mkdir(parents=True, exist_ok=True)
        for _kind, filename in EXPORT_ARTIFACTS[:-1]:
            (target / filename).write_bytes(b"partial\n")

    worker = make_worker(
        db_path=db_path,
        workspace=workspace,
        clock=clock,
        queue="export",
        handlers={"export": partial_export},
    )
    worker.run_once()

    with db.session(db_path) as conn:
        listed = repository.list_job_files(conn, "job_export")
    kinds = {str(row["kind"]) for row in listed}
    assert kinds == {kind for kind, _filename in EXPORT_ARTIFACTS}, (
        "导出那一格的产物清单**必须**全登记（含缺的那一件）"
    )
    missing = [row for row in listed if not (workspace.root / str(row["path"])).is_file()]
    assert len(missing) == 1, "缺的那一件**也要**登记（审计 CA3 的导出侧）"


def test_the_export_refuses_when_the_package_is_missing(
    db_path: Path,
    workspace: Workspace,
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**素材包里没有 `package.json`** → **明确失败**（不谎报完成）。

    ⚠️ **反例**：没有包也照样「导出成功」→ 产物是**空的** → 本用例**红**。
    """
    _seed_material(db_path, MATERIAL_ID)
    monkeypatch.setattr(
        handlers,
        "run_export",
        lambda **kwargs: _fake_export(kwargs["workspace"], kwargs["material_id"]),
    )
    seed_job(
        db_path, job_id="job_export", queue="export", stage="reviewed", material_id=MATERIAL_ID
    )
    worker = make_worker(db_path=db_path, workspace=workspace, clock=clock, queue="export")
    outcome = worker.run_once()
    assert outcome is not None
    assert outcome.result == "failed", "没有素材包**不许**导出成功"


def test_the_formation_png_goes_through_the_shared_draw_formation() -> None:
    """**`formation.png` 走共享层的 `drawFormation`**（R10 · **第二个消费者**）。

    ⚠️ **为什么这条要紧**：各画一套 = 方位文案与箭头**打架**、且**不报错**
    → 「工具台画的队形图」与「导出的队形图」**不是同一张**。

    ⚠️ **反例**：在工具端另画一份 → 本用例**红**。
    """
    page = (
        Path(__file__).resolve().parents[3] / "tool-web" / "src" / "export" / "main.ts"
    ).read_text(encoding="utf-8")
    assert "drawFormation" in page, "导出页**必须**调共享层的 `drawFormation`（R10）"
    assert "from '@material/material/player'" in page, (
        "导出页**必须**从共享层导入（不许自己另画一份）"
    )
