"""**worker 的产物登记**（`job_files`）与**断点续跑判据**的判据（**T20-B1**）。

⚠️ **判据分型**：

* 「跑完一格 → **产物被登记**」= **许可型**（必须发生）；
* 「登记的产物**缺了** → **先补跑那一格**」= **许可型**（必须发生）；
* 「`jobs.stage` **不许回退**」= **拒绝型**（补跑**不许**改 stage）。
"""

from __future__ import annotations

from pathlib import Path

from conftest import make_worker, recording_handlers, seed_job
from pipeline.store import Workspace
from tool_api import db, repository
from tool_api.clock import FixedClock


def test_the_worker_registers_the_products_of_each_stage(
    db_path: Path, workspace: Workspace, clock: FixedClock
) -> None:
    """**跑完一格 → 那一格的产物被登记**（`job_files` 表 · **T20-B1**）。

    ⚠️ **反例**：把登记那一步去掉 → 表**永远是空的** → 「有表没人写」
    → 断点续跑判据**没有依据** → 本用例**红**。

    :param db_path: 库文件
    :param workspace: 工作区
    :param clock: 固定时钟
    """
    seed_job(db_path, job_id="job_w", stage="decoded")
    ran: list[str] = []
    worker = make_worker(
        db_path=db_path,
        workspace=workspace,
        clock=clock,
        handlers=recording_handlers(ran, products={"beats": "beats.json", "pose": "pose.json"}),
    )
    worker.run_once()

    with db.session(db_path) as connection:
        listed = repository.list_job_files(connection, "job_w")
    kinds = {row["kind"] for row in listed}
    assert "beats" in kinds, "节拍那一格的产物**必须**被登记"
    assert "pose" in kinds, "姿态那一格的产物**必须**被登记"
    for row in listed:
        assert not str(row["path"]).startswith("/"), "登记的路径**相对**工作区根目录"
        assert (workspace.root / str(row["path"])).is_file()


def test_a_missing_registered_product_is_rerun_before_continuing(
    db_path: Path, workspace: Workspace, clock: FixedClock
) -> None:
    """**登记的产物缺了 → 先补跑那一格**（计划 §5.2 的断点续跑判据）。

    ⚠️ **为什么**：`jobs.stage` 只说明「走到哪一格」→ 那一格的产物
    **可能已经不在** → 续跑会**接着往下跑** → 后面每一格都**缺上游产物**
    → 白跑一遍。

    ⚠️ **反例**：把判据去掉 → 节拍那一格**不会补跑** → 本用例**红**。

    :param db_path: 库文件
    :param workspace: 工作区
    :param clock: 固定时钟
    """
    seed_job(db_path, job_id="job_w", stage="beats_done")
    # ⚠️ **登记了一个「其实不在」的产物**（模拟「产物被人删了」）
    with db.session(db_path) as connection:
        repository.write_job_file(
            connection,
            job_id="job_w",
            kind="beats",
            path="jobs/job_w/beats.json",
        )
    ran: list[str] = []
    worker = make_worker(
        db_path=db_path,
        workspace=workspace,
        clock=clock,
        handlers=recording_handlers(ran, products={"beats": "beats.json", "pose": "pose.json"}),
    )
    worker.run_once()

    assert ran.index("beats") < ran.index("pose"), "缺产物的那一格**必须先补跑**"
    assert (workspace.root / "jobs" / "job_w" / "beats.json").is_file()


def test_rerunning_a_missing_product_does_not_move_the_stage_backwards(
    db_path: Path, workspace: Workspace, clock: FixedClock
) -> None:
    """**补跑不许把 `jobs.stage` 写回去**（阶段机**不许回退**）。

    ⚠️ **为什么**：`jobs.stage` 是**单调**的（`assert_stage_transition`）
    → 补跑时写回旧 stage → **当场拒**（409 / 冲突）→ 作业**跑不下去**。

    :param db_path: 库文件
    :param workspace: 工作区
    :param clock: 固定时钟
    """
    seed_job(db_path, job_id="job_w", stage="beats_done")
    with db.session(db_path) as connection:
        repository.write_job_file(
            connection,
            job_id="job_w",
            kind="beats",
            path="jobs/job_w/beats.json",
        )
    ran: list[str] = []
    worker = make_worker(
        db_path=db_path,
        workspace=workspace,
        clock=clock,
        handlers=recording_handlers(ran, products={"beats": "beats.json", "pose": "pose.json"}),
    )
    worker.run_once()

    with db.session(db_path) as connection:
        row = repository.get_job(connection, "job_w")
    assert row is not None
    assert str(row["stage"]) == "reviewed", "补跑**不许**把 stage 写回去（阶段机不许回退）"
    assert str(row["status"]) == "done"
