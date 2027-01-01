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

import os
import shutil
import time
from pathlib import Path
from typing import Any, cast

import pytest
from conftest import make_worker, seed_job
from pipeline.export import EXPORT_ARTIFACTS, export_staging_dir
from pipeline.store import Workspace
from tool_api import db, repository
from tool_api.clock import FixedClock
from tool_worker import handlers
from tool_worker.export_runner import ExportRunnerError, node_executable, run_export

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


def test_the_driver_failure_message_is_not_lost(
    tmp_path: Path,
    workspace: Workspace,
) -> None:
    """**驱动失败的中文报错不许丢**（编码口径 · 审计 **CC1 · P1** 的连带病灶）。

    ⚠️ **病灶**：`subprocess.run(..., text=True)` 不带 `encoding`
    → 用的是**系统默认编码**（本机 = GBK）→ 驱动写的 **UTF-8** 中文报错**解不出来**
    → 读取线程崩 → `completed.stderr` 变成 `None` → 报错正文**整个丢掉**
    → 只剩一句 `AttributeError: 'NoneType' object has no attribute 'strip'`
    → **看不出真因**（与「失败不许静默」直接冲突）。

    ⚠️ **反例**：把 `encoding="utf-8"` 删掉 → 本用例**红**。
    """
    if shutil.which("node") is None:
        pytest.skip("本机没有 node（导出驱动要用它跑）")
    script = tmp_path / "fake_driver.mjs"
    script.write_text(
        "process.stderr.write('导出失败：输出文件已存在\\n');\nprocess.exit(1);\n",
        encoding="utf-8",
        newline="\n",
    )
    with pytest.raises(ExportRunnerError) as caught:
        run_export(
            workspace=workspace,
            material_id=MATERIAL_ID,
            script=script,
            node=node_executable(),
            ffmpeg="ffmpeg",
        )
    assert "导出失败" in str(caught.value), (
        f"驱动的中文报错**必须**原样带出来（现在只有：{caught.value}）"
    )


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


#: **「上一轮」产物的时间戳**（很早 → 模拟「重导出时旧产物留在原地」）。
OLD_TIMESTAMP: float = 1_600_000_000.0


def _write_stale_products(workspace: Workspace, material_id: str) -> None:
    """写下**上一轮**的四件产物（**旧时间戳**）。

    ⚠️ **为什么必须把 mtime 调到很早**：文件系统的时间戳**有粒度**
    （Linux 的 inode 时间戳按 tick 更新）→ 「刚刚写下的旧文件」与「本轮写的文件」
    可能落在**同一个 tick** → 判据分不出来 → 这里把旧产物的 mtime **调到很早**。

    :param workspace: 工作区
    :param material_id: 素材 id
    """
    target = export_staging_dir(workspace, material_id)
    target.mkdir(parents=True, exist_ok=True)
    for _kind, filename in EXPORT_ARTIFACTS:
        path = target / filename
        path.write_bytes(b"previous-round\n")
        os.utime(path, (OLD_TIMESTAMP, OLD_TIMESTAMP))


def _write_products_not_older_than_the_run(workspace: Workspace, material_id: str) -> None:
    """写下「上一轮」的四件产物，但把 mtime 设到**未来**（= **不早于**导出开始）。

    ⚠️ **为什么必须造出「不早于」**：旧的新鲜度判据是「产物的 mtime **早于**戳」
      → mtime **不早于**戳时（旧判据**分不出来**的那一类）→ 旧判据**放行**
      → **旧产物冒充新产物**（状态位说谎 · **不报错**）。
      「**同一粒度**」（≈ 1 ms · 审计 **CF1 · P3**）是这一类的**特例**
      → 用「未来时间戳」把这一类**确定地**造出来（不靠运气碰粒度）。

    :param workspace: 工作区
    :param material_id: 素材 id
    """
    target = export_staging_dir(workspace, material_id)
    target.mkdir(parents=True, exist_ok=True)
    future = time.time() + 3600.0
    for _kind, filename in EXPORT_ARTIFACTS:
        path = target / filename
        path.write_bytes(b"previous-round\n")
        os.utime(path, (future, future))


def test_the_export_refuses_products_that_are_not_older_than_the_run_start(
    db_path: Path,
    workspace: Workspace,
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**旧产物的 mtime 不早于导出开始** → **必须**判失败（审计 **CF1 · P3** · 拒绝型）。

    ⚠️ **病灶**：新鲜度判据原来靠「产物的 mtime **早于**戳」比较
      → **漏过窗口 = 一个 mtime 粒度**（≈ **1 ms**）→ 旧产物与戳**同粒度**时
      **判成新鲜** → **旧产物冒充新产物**（状态位说谎 · **不报错**）。
    → 现在**导出前先删**四件产物 → 导出后「**在不在**」=「**是不是本轮的**」。

    ⚠️ **反例**：去掉「导出前先删产物」这一步 → 本用例**红**。
    """
    _seed_material(db_path, MATERIAL_ID)
    _write_package(workspace, MATERIAL_ID)
    _write_products_not_older_than_the_run(workspace, MATERIAL_ID)

    def no_op_export(**_kwargs: Any) -> None:
        """**什么都不产出**的导出（模拟「驱动没写出东西」）。"""
        return

    monkeypatch.setattr(handlers, "run_export", no_op_export)
    seed_job(
        db_path, job_id="job_export", queue="export", stage="reviewed", material_id=MATERIAL_ID
    )
    worker = make_worker(db_path=db_path, workspace=workspace, clock=clock, queue="export")
    outcome = worker.run_once()
    assert outcome is not None
    assert outcome.result == "failed", (
        "旧产物冒充新产物（mtime 不早于导出开始）→ 作业**必须**明确失败（审计 CF1）"
    )

    with db.session(db_path) as conn:
        material = repository.get_material(conn, MATERIAL_ID)
    assert material is not None
    assert str(material["status"]) == "reviewed", "没真导出 → 状态位**不许**推进"


def test_the_previous_products_are_removed_before_the_export_runs(
    db_path: Path,
    workspace: Workspace,
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**导出开始时上一轮的产物已经不在了**（审计 **CF1 · P3** · 拒绝型）。

    ⚠️ **为什么要有这一条**：判据的**承重**在「**导出前先删**」
      → 不许只靠「导出后看 mtime」（那有一条 **≈ 1 ms** 的漏过窗口）。
    → 替身导出在**开跑那一刻**检查产物目录 → 断言**上一轮的产物已经不在**。

    ⚠️ **反例**：去掉「导出前先删产物」这一步 → 本用例**红**。
    """
    _seed_material(db_path, MATERIAL_ID)
    _write_package(workspace, MATERIAL_ID)
    _write_stale_products(workspace, MATERIAL_ID)
    present_at_start: list[bool] = []

    def probing_export(**kwargs: Any) -> None:
        """记录「开跑那一刻产物在不在」，再写出本轮的四件产物。"""
        target = export_staging_dir(
            cast(Workspace, kwargs["workspace"]), cast(str, kwargs["material_id"])
        )
        present_at_start.append(
            any((target / filename).exists() for _kind, filename in EXPORT_ARTIFACTS)
        )
        _fake_export(cast(Workspace, kwargs["workspace"]), cast(str, kwargs["material_id"]))

    monkeypatch.setattr(handlers, "run_export", probing_export)
    seed_job(
        db_path, job_id="job_export", queue="export", stage="reviewed", material_id=MATERIAL_ID
    )
    worker = make_worker(db_path=db_path, workspace=workspace, clock=clock, queue="export")
    outcome = worker.run_once()
    assert outcome is not None
    assert outcome.result == "done", "本轮真产出了产物 → 作业**必须**成功"
    assert present_at_start == [False], (
        f"导出开始时**上一轮的产物必须已经不在**（审计 CF1 · P3）—— 实测在不在 = {present_at_start}"
    )


def test_the_export_refuses_products_that_are_not_from_this_run(
    db_path: Path,
    workspace: Workspace,
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**旧产物冒充新产物** → **明确失败**（审计 **CC1 · P1** · 拒绝型）。

    ⚠️ **病灶**：重导出时 ffmpeg **拒覆盖**（还报退出码 0）→ 旧产物**原地不动**
    → 「四件产物齐全」这条判据对着**上一轮**的文件**照样通过**
    → 素材状态位被推进到 `exported`，而内容**根本没重导**（**不报错**）。

    ⚠️ **反例**：把「产物新鲜度」这条判据去掉 → 本用例**红**。
    """
    _seed_material(db_path, MATERIAL_ID)
    _write_package(workspace, MATERIAL_ID)
    _write_stale_products(workspace, MATERIAL_ID)

    def no_op_export(**_kwargs: Any) -> None:
        """**什么都不产出**的导出（模拟「ffmpeg 拒覆盖 · 驱动却「成功」」）。"""
        return

    monkeypatch.setattr(handlers, "run_export", no_op_export)
    seed_job(
        db_path, job_id="job_export", queue="export", stage="reviewed", material_id=MATERIAL_ID
    )
    worker = make_worker(db_path=db_path, workspace=workspace, clock=clock, queue="export")
    outcome = worker.run_once()
    assert outcome is not None
    assert outcome.result == "failed", "旧产物冒充新产物 → 作业**必须**明确失败"

    with db.session(db_path) as conn:
        material = repository.get_material(conn, MATERIAL_ID)
    assert material is not None
    assert str(material["status"]) == "reviewed", "没真导出 → 状态位**不许**推进"


def test_a_second_export_of_the_same_material_succeeds_and_rewrites_the_products(
    db_path: Path,
    workspace: Workspace,
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**对同一素材第二次导出** → **成功** · 产物**被重写**（审计 **CC1 · P1** · 许可型）。

    ⚠️ **这是仓里原先没有的那条守门**：第一次导出能过，**不代表「重导出」能过**
    → 「登记了 ≠ 会被做 ≠ 会被验」的第三格。

    ⚠️ **反例**：去掉 ffmpeg 的 `-y`（或去掉新鲜度判据）→ 第二次导出**拿不到新产物**
    → 本用例**红**。
    """
    _seed_material(db_path, MATERIAL_ID)
    _write_package(workspace, MATERIAL_ID)
    rounds: list[int] = [0]

    def counting_export(**kwargs: Any) -> None:
        """**每轮写不同内容**的导出（用来证明产物**真的被重写**了）。"""
        rounds[0] += 1
        target = export_staging_dir(
            cast(Workspace, kwargs["workspace"]), cast(str, kwargs["material_id"])
        )
        target.mkdir(parents=True, exist_ok=True)
        for _kind, filename in EXPORT_ARTIFACTS:
            (target / filename).write_bytes(f"round-{rounds[0]}\n".encode())

    monkeypatch.setattr(handlers, "run_export", counting_export)
    staging = export_staging_dir(workspace, MATERIAL_ID)
    snapshots: list[bytes] = []
    for job_id in ("job_export_1", "job_export_2"):
        seed_job(db_path, job_id=job_id, queue="export", stage="reviewed", material_id=MATERIAL_ID)
        worker = make_worker(db_path=db_path, workspace=workspace, clock=clock, queue="export")
        outcome = worker.run_once()
        assert outcome is not None
        assert outcome.result == "done", f"第 {job_id} 次导出**必须**成功"
        snapshots.append((staging / "landscape.mp4").read_bytes())

    assert snapshots[0] != snapshots[1], "第二次导出**必须**重写产物（不许拿旧的充数）"

    with db.session(db_path) as conn:
        material = repository.get_material(conn, MATERIAL_ID)
    assert material is not None
    assert str(material["status"]) == "exported", "导出成功后状态位**必须**是 exported"


def test_the_status_advance_refuses_to_overwrite_a_concurrent_change(
    db_path: Path,
    workspace: Workspace,
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**导出期间状态被别人改掉** → **不许覆盖**（审计 **CC3 · P3** · 拒绝型）。

    ⚠️ **病灶**：导出跑几分钟 → 这段时间里状态被别人改成 `taken_down`
    → 旧写法「无条件 UPDATE」把别人的决定**盖回** `exported`（**不报错**）。

    ⚠️ **反例**：把状态推进改回「无条件 UPDATE」→ 本用例**红**。
    """
    _seed_material(db_path, MATERIAL_ID)
    _write_package(workspace, MATERIAL_ID)

    def export_then_take_down(**kwargs: Any) -> None:
        """导出**之后**把素材下架（模拟「导出期间别人改了状态位」）。"""
        _fake_export(cast(Workspace, kwargs["workspace"]), cast(str, kwargs["material_id"]))
        with db.session(db_path) as conn:
            repository.set_material_status(
                conn,
                MATERIAL_ID,
                "taken_down",
                clock.now().isoformat(),
                workspace=workspace,
            )

    monkeypatch.setattr(handlers, "run_export", export_then_take_down)
    seed_job(
        db_path, job_id="job_export", queue="export", stage="reviewed", material_id=MATERIAL_ID
    )
    worker = make_worker(db_path=db_path, workspace=workspace, clock=clock, queue="export")
    outcome = worker.run_once()
    assert outcome is not None
    assert outcome.result == "failed", "状态被别人改过 → 作业**必须**明确失败"

    with db.session(db_path) as conn:
        material = repository.get_material(conn, MATERIAL_ID)
    assert material is not None
    assert str(material["status"]) == "taken_down", "**不许**把别人的状态盖回去"
