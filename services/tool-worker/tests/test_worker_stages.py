"""**阶段调度 · 两条轨 · 命令行入口**（T20）。

⚠️ **「分轨」必须真的有并发**（方案 §5.2）→ **两个队列各领各的**：
一个推理 worker **不许**领走导出作业 → 本文件把它**钉死**。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import make_worker, recording_handlers, seed_job
from tool_api import db, repository
from tool_worker.cli import build_parser
from tool_worker.contracts import JobContext
from tool_worker.stages import EXPORT_STEPS, INFERENCE_STEPS, QUEUE_STEPS


def test_the_cli_exposes_both_queues() -> None:
    """**两个 `--queue` 入口都在**（方案 §5.2「两个独立进程」）。

    ⚠️ **反例**：把 `export` 从 `QUEUES` 里去掉 → 导出的活**没人领**
    → 作业永远卡在 `queued` → 本用例**红**。
    """
    parser = build_parser()
    for queue in ("inference", "export"):
        args = parser.parse_args(["--queue", queue])
        assert args.queue == queue


def test_the_queue_argument_is_required() -> None:
    """**`--queue` 必填**（不许「不指定就领全部」）。

    ⚠️ **反例**：把 `required=True` 去掉 → 一个 worker 会**同时**领两条队列的活
    → 导出几分钟**堵住**推理（方案 §5.2 的原病灶）→ 本用例**红**。
    """
    with pytest.raises(SystemExit):
        build_parser().parse_args([])


def test_the_two_queues_have_separate_stage_plans() -> None:
    """**两条轨的阶段计划不同**（导出轨从 `reviewed` 起）。

    ⚠️ **反例**：把导出轨的起点也写成 `imported` → 导出 worker 会去跑推理的活
    → 两轨**串行**了 → 本用例**红**。
    """
    assert INFERENCE_STEPS[0].stage == "imported"
    assert EXPORT_STEPS[0].stage == "reviewed"
    # ⚠️ **推理轨的最后一格 = 组包**（**T21-B1**）：`candidates_done` → `reviewed`。
    assert INFERENCE_STEPS[-1].next_stage == "reviewed"
    assert EXPORT_STEPS[-1].next_stage == "exported"
    assert set(QUEUE_STEPS) == {"inference", "export"}


def test_the_inference_plan_walks_the_stage_machine_without_skipping() -> None:
    """**推理轨的阶段计划**与 stage 机**逐格对齐**（不许跳级 / 不许回退）。

    ⚠️ **反例**：把某一格的 `next_stage` 改掉 → 阶段机**当场拒**
    （`StageTransitionError`）→ 本用例**红**。
    """
    stages = [step.stage for step in INFERENCE_STEPS]
    for index, step in enumerate(INFERENCE_STEPS):
        if index + 1 < len(INFERENCE_STEPS):
            assert step.next_stage == INFERENCE_STEPS[index + 1].stage
    assert stages == ["imported", "decoded", "beats_done", "pose_done", "candidates_done"]
    assert all(
        stages[index + 1] == INFERENCE_STEPS[index].next_stage for index in range(len(stages) - 1)
    )


def test_a_worker_only_claims_its_own_queue(
    db_path: Path,
    workspace: object,
    clock: object,
) -> None:
    """**推理 worker 不许领导出作业**（反之亦然）。

    ⚠️ **反例**：让领取时**不看 `queue`** → 两个 worker 抢对方的活
    → 导出几分钟**堵住**推理（方案 §5.2 的原病灶）→ 本用例**红**。
    """
    seed_job(db_path, job_id="job_infer", queue="inference")
    seed_job(db_path, job_id="job_export", queue="export", stage="reviewed")

    ran: list[str] = []
    inference = make_worker(
        db_path=db_path,
        workspace=workspace,  # type: ignore[arg-type]
        clock=clock,  # type: ignore[arg-type]
        queue="inference",
        handlers=recording_handlers(ran),
    )
    inference.run_once()
    assert ran == ["ingest", "beats", "pose", "candidates", "assemble"], (
        "推理 worker 领了导出作业的活（它只该领 inference 那条）"
    )

    with db.session(db_path) as conn:
        export_job = repository.get_job(conn, "job_export")
    assert export_job is not None
    assert export_job["status"] == "queued", "导出作业被推理 worker 领走了"


def test_the_export_worker_starts_at_the_reviewed_stage(
    db_path: Path,
    workspace: object,
    clock: object,
) -> None:
    """**导出 worker 从 `reviewed` 起跑**（方案 §5.2 的导出轨）。

    ⚠️ **反例**：让导出轨也从 `imported` 起 → 导出 worker 会**重跑推理**
    → 产物互相覆盖 → 本用例**红**。
    """
    seed_job(db_path, job_id="job_export", queue="export", stage="reviewed")
    ran: list[str] = []
    worker = make_worker(
        db_path=db_path,
        workspace=workspace,  # type: ignore[arg-type]
        clock=clock,  # type: ignore[arg-type]
        queue="export",
        handlers=recording_handlers(ran),
    )
    worker.run_once()
    assert ran == ["export"]

    with db.session(db_path) as conn:
        job = repository.get_job(conn, "job_export")
    assert job is not None
    assert job["stage"] == "exported"
    assert job["status"] == "done"


def test_the_real_export_handler_fails_loudly_instead_of_faking_success(
    db_path: Path,
    workspace: object,
    clock: object,
) -> None:
    """**真处理器**撞上未实现 → **明确失败 + 留痕**（审计 **BF5** · P2）。

    ⚠️ **为什么必须用真处理器**（`build_default_handlers()`）：仓里原来那条用例
    「阶段不属于本轨 → 明确失败」用的是**记录型假处理器** → **碰不到**真处理器
    → 把 `handle_export` 换成「写个空产物就返回」（**假装做完**）
    → **仓内全部测试仍全绿** → 导出轨作业被标成 `status='done'` + `stage='exported'`
    → **界面显示「导出完成」而其实什么都没导出** → **谎报完成**（**不报错**）。

    ⚠️ **这一条现在考的是「前置条件不满足」**（**T27 已落地**）：作业**没关联素材**
    → 真处理器**当场拒** → 明确失败 + 留痕 + **stage 不许推进**。

    ⚠️ **反例 ①**：把 `handle_export` 换成「写个空产物就返回」→ 本用例**红**。
    ⚠️ **反例 ②**：把那个异常**吞掉**（`except StageInputMissingError: pass`）
    → 本用例**红**。
    ⚠️ **反例 ③**：让失败**不留痕**（不写 `job_logs` 的 error 行）→ 本用例**红**。
    """
    seed_job(db_path, job_id="job_export", queue="export", stage="reviewed")
    worker = make_worker(
        db_path=db_path,
        workspace=workspace,  # type: ignore[arg-type]
        clock=clock,  # type: ignore[arg-type]
        queue="export",
        handlers=None,  # ⚠️ **真处理器**（`build_default_handlers()`）
    )
    outcome = worker.run_once()
    assert outcome is not None
    assert outcome.result == "failed"
    assert "没有关联素材" in (outcome.error or ""), outcome.error

    with db.session(db_path) as conn:
        job = repository.get_job(conn, "job_export")
        logs = repository.list_job_logs(conn, "job_export")
    assert job is not None
    assert job["status"] == "failed", "导出轨谎报完成（审计 BF5）"
    assert job["stage"] == "reviewed", "stage 不许被推进到 exported（审计 BF5）"
    assert "没有关联素材" in str(job["error"])
    assert any(log["level"] == "error" for log in logs), "失败没有留痕（审计 BF5）"

    # **没有产物被写成「已完成」**
    job_dir = workspace.ensure_job("job_export")  # type: ignore[attr-defined]
    assert not any(job_dir.iterdir()), "导出轨写出了「已完成」的产物（审计 BF5）"


def test_a_job_in_a_stage_outside_the_queue_is_failed_loudly(
    db_path: Path,
    workspace: object,
    clock: object,
) -> None:
    """**阶段不属于本轨** → **明确失败 + 留痕**（不许假装做完）。

    ⚠️ **反例**：让它**静默跳过** → 作业永远停在 `running` → **没人知道它卡住了**
    → 本用例**红**。
    """
    seed_job(db_path, job_id="job_export", queue="export", stage="imported")
    worker = make_worker(
        db_path=db_path,
        workspace=workspace,  # type: ignore[arg-type]
        clock=clock,  # type: ignore[arg-type]
        queue="export",
        handlers=recording_handlers([]),
    )
    outcome = worker.run_once()
    assert outcome is not None
    assert outcome.result == "failed"
    assert "不在 export 轨的处理范围内" in (outcome.error or "")

    with db.session(db_path) as conn:
        job = repository.get_job(conn, "job_export")
        logs = repository.list_job_logs(conn, "job_export")
    assert job is not None
    assert job["status"] == "failed"
    assert job["error"] is not None
    assert any("不在 export 轨的处理范围内" in str(log["message"]) for log in logs)


# ── T21：机位角从**素材行**一路传到阶段上下文 ──────────────────────────────


def _seed_material_with_camera_angle(
    db_path: Path,
    material_id: str,
    stage_rotation: float,
) -> None:
    """建一条素材（带**机位角**）。

    :param db_path: 库文件
    :param material_id: 素材 id
    :param stage_rotation: 机位角（弧度）
    """
    with db.session(db_path) as conn:
        conn.execute(
            "INSERT INTO materials (id, song, version_type, status, path, source_url, license,"
            " license_evidence, reviewer, reviewed_at, source_captured_at, stage_rotation,"
            " created_at, updated_at) VALUES (?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                material_id,
                material_id.split("__")[0],
                material_id.split("__")[1],
                f"materials/{material_id}",
                "https://example.com/source",
                "owned",
                "license/authorization.eml",
                "tester",
                "2026-12-27T12:00:00+00:00",
                "2026-12-27T12:00:00+00:00",
                stage_rotation,
                "2026-12-27T12:00:00+00:00",
                "2026-12-27T12:00:00+00:00",
            ),
        )


def test_the_stage_context_carries_the_camera_angle_of_the_linked_material(
    db_path: Path,
    workspace: object,
    clock: object,
) -> None:
    """**机位角从素材行传到阶段上下文**（方案 §5.4 · **T21**）。

    ⚠️ **为什么这条承重**：机位角**只**落在 `materials.stage_rotation`（素材级字段）
    → 作业顺着 `material_id` 读它 → **导入时选的那一档真的被用上**。

    ⚠️ **反例**：worker 继续拿 **0** 顶替（T20 的旧写法）→ 用户选的机位被**静默忽略**
    → 8 点方位整体错位且**不报错** → 本用例**红**。
    """
    material_id = "cam_song__fancam__edit01"
    _seed_material_with_camera_angle(db_path, material_id, 1.5707963267948966)
    seed_job(db_path, job_id="job_cam", queue="inference", material_id=material_id)

    seen: list[float] = []

    def capture(context: JobContext) -> None:
        seen.append(context.stage_rotation)

    worker = make_worker(
        db_path=db_path,
        workspace=workspace,  # type: ignore[arg-type]
        clock=clock,  # type: ignore[arg-type]
        queue="inference",
        handlers={
            "ingest": capture,
            "beats": capture,
            "pose": capture,
            "candidates": capture,
            "export": capture,
        },
    )
    worker.run_once()

    assert seen, "处理器一个都没跑（用例没测到东西）"
    for value in seen:
        assert value == pytest.approx(1.5707963267948966), (
            "阶段上下文必须带着**素材行上的机位角**（不是 0）"
        )


def test_a_job_without_a_linked_material_uses_the_front_camera_angle(
    db_path: Path,
    workspace: object,
    clock: object,
) -> None:
    """**没有关联素材 → 机位角 = 0**（镜头正对舞台前方）→ **不许猜**。

    ⚠️ **反例**：没有素材时随便取一个角 → 导入物机会被**静默旋转**
    → 8 点方位错位且**不报错** → 本用例**红**。
    """
    seed_job(db_path, job_id="job_nocam", queue="inference")
    seen: list[float] = []

    def capture(context: JobContext) -> None:
        seen.append(context.stage_rotation)

    worker = make_worker(
        db_path=db_path,
        workspace=workspace,  # type: ignore[arg-type]
        clock=clock,  # type: ignore[arg-type]
        queue="inference",
        handlers={
            "ingest": capture,
            "beats": capture,
            "pose": capture,
            "candidates": capture,
            "export": capture,
        },
    )
    worker.run_once()

    assert seen, "处理器一个都没跑（用例没测到东西）"
    for value in seen:
        assert value == 0.0, "没有关联素材时机位角必须是 0（镜头正对舞台前方）"
