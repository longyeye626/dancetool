"""**断点续跑 · 崩溃恢复 · 租约世代（BE2）· 失败处理**（T20）。

⚠️ **断点续跑**（计划 §6.5 的 DoD）：「故意杀掉 worker → 重启后**从上次 stage 继续**」
→ 本文件用「**模拟崩溃**」（处理器抛 `KeyboardInterrupt` → **不是** `Exception`
→ worker 的 `except Exception` **抓不到** → 模拟「进程死了」）来复现。

⚠️ **崩溃恢复**（审计 **BD1**）：`recover_stale_jobs` 是**唯一**的
「`running → queued`」入口 → 它**同时递增租约世代**（审计 **BE2**）。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import LATER, NOW, make_worker, recording_handlers, seed_job
from tool_api import db, repository


def _stale_worker(
    db_path: Path,
    workspace: object,
    clock: object,
    *,
    queue: str = "inference",
    handlers: dict[str, object] | None = None,
    stale_after: float = 300.0,
) -> object:
    """造一个「僵死判据为 0 秒」的 worker（启动即做崩溃恢复）。

    :param db_path: 库文件
    :param workspace: 工作区
    :param clock: 固定时钟
    :param queue: 队列
    :param handlers: 处理器映射
    :param stale_after: 僵死判据（秒）
    :returns: worker
    """
    return make_worker(
        db_path=db_path,
        workspace=workspace,  # type: ignore[arg-type]
        clock=clock,  # type: ignore[arg-type]
        queue=queue,
        handlers=handlers,  # type: ignore[arg-type]
        stale_after=stale_after,
    )


def test_a_job_runs_through_every_stage_of_its_queue(
    db_path: Path,
    workspace: object,
    clock: object,
) -> None:
    """**一条作业跑完整条推理轨**（五个阶段 → `reviewed` → `done`）。

    ⚠️ **反例**：让 worker **只跑一格**就退出 → 作业永远停在中间 → 本用例**红**。
    """
    seed_job(db_path)
    ran: list[str] = []
    worker = make_worker(
        db_path=db_path,
        workspace=workspace,  # type: ignore[arg-type]
        clock=clock,  # type: ignore[arg-type]
        handlers=recording_handlers(ran),
    )
    outcome = worker.run_once()
    assert outcome is not None
    assert outcome.result == "done"
    assert ran == ["ingest", "beats", "pose", "candidates", "assemble"]

    with db.session(db_path) as conn:
        job = repository.get_job(conn, "job_w")
    assert job is not None
    assert job["status"] == "done"
    # ⚠️ **推理轨的最后一格 = 组包**（**T21-B1**）→ 作业停在 `reviewed`。
    assert job["stage"] == "reviewed"
    assert job["progress"] == 1.0


def test_the_worker_resumes_from_the_stage_it_stopped_at(
    db_path: Path,
    workspace: object,
    clock: object,
) -> None:
    """**断点续跑**：崩溃 → 恢复 → **从下一格继续** → **产物齐全**。

    ⚠️ **这是计划 §6.5 的 DoD**：「故意杀掉 worker → 重启后从上次 stage 继续」。

    ⚠️ **反例 ①**：让 worker **从头再跑一遍**（不看 `stage`）→ 已完成的阶段**重跑**
    → 产物被覆盖、耗时翻倍 → 本用例**红**（断言「第一格**没有**再跑」）。
    ⚠️ **反例 ②**：让崩溃恢复**不保留 `stage`** → 续跑时**从头开始** → 本用例**红**。
    """
    seed_job(db_path)
    products = {
        "ingest": "ingest.json",
        "beats": "beats.json",
        "pose": "pose.json",
        "candidates": "candidates.json",
    }
    first_ran: list[str] = []
    crashing = make_worker(
        db_path=db_path,
        workspace=workspace,  # type: ignore[arg-type]
        clock=clock,  # type: ignore[arg-type]
        handlers=recording_handlers(first_ran, products=products, crash_at="beats"),
    )
    # 「进程死了」→ `KeyboardInterrupt` 逃出 worker（它只抓 `Exception`）
    with pytest.raises(KeyboardInterrupt):
        crashing.run_once()
    assert first_ran == ["ingest", "beats"], "崩溃点不对"

    with db.session(db_path) as conn:
        stopped = repository.get_job(conn, "job_w")
    assert stopped is not None
    assert stopped["status"] == "running", "崩溃后作业应停在 running"
    assert stopped["stage"] == "decoded", "崩溃前那一格已完成 → stage 应已推进"

    # 重启 worker → 启动时的崩溃恢复把僵死的作业退回 queued（**保留 stage**）
    second_ran: list[str] = []
    restarted = make_worker(
        db_path=db_path,
        workspace=workspace,  # type: ignore[arg-type]
        clock=clock,  # type: ignore[arg-type]
        handlers=recording_handlers(second_ran, products=products),
        stale_after=0.0,
    )
    # `run()` = **启动时的崩溃恢复** + 领活 → 这正是「重启 worker」那条路径
    processed = restarted.run()
    assert processed == 1, "重启后的 worker 必须处理那一条作业"
    assert second_ran == ["beats", "pose", "candidates", "assemble"], "续跑必须跳过已完成的阶段"

    with db.session(db_path) as conn:
        job = repository.get_job(conn, "job_w")
    assert job is not None
    assert job["status"] == "done"
    assert job["stage"] == "reviewed"

    # **产物齐全**
    job_dir = workspace.ensure_job("job_w")  # type: ignore[attr-defined]
    for filename in products.values():
        assert (job_dir / filename).is_file(), f"缺产物：{filename}"


def test_the_crash_recovery_is_the_only_way_back_to_queued(
    db_path: Path,
    workspace: object,
    clock: object,
) -> None:
    """**`running → queued` 只走崩溃恢复**（审计 **BD1** · P2）。

    ⚠️ **反例**：让普通回写也能把 `running` 写回 `queued` → **两个绕过点**
    → 「终态一旦写入就不许被覆盖」的承诺破掉 → 本用例**红**。
    """
    seed_job(db_path)
    with db.session(db_path) as conn:
        claimed = repository.claim_next_job(conn, queue="inference", now=NOW)
    assert claimed is not None

    with db.session(db_path) as conn, pytest.raises(repository.JobStatusTransitionError):
        repository.update_job(
            conn,
            "job_w",
            status="queued",
            expected_status="running",
            expected_lease_epoch=int(claimed["lease_epoch"]),
            now=NOW,
        )


def test_the_recovery_resets_the_job_and_keeps_its_stage(
    db_path: Path,
    workspace: object,
    clock: object,
) -> None:
    """**崩溃恢复**把僵死的作业退回 `queued` 且**保留 `stage`**（计划 §6.2）。

    ⚠️ **反例**：恢复时**顺手把 `stage` 清成 `imported`** → 续跑**从头开始**
    → 已做的活白做 → 本用例**红**。
    """
    seed_job(db_path)
    ran: list[str] = []
    crashing = make_worker(
        db_path=db_path,
        workspace=workspace,  # type: ignore[arg-type]
        clock=clock,  # type: ignore[arg-type]
        handlers=recording_handlers(ran, crash_at="pose"),
    )
    with pytest.raises(KeyboardInterrupt):
        crashing.run_once()

    recovered = _stale_worker(
        db_path,
        workspace,
        clock,
        stale_after=0.0,
    ).recover_stale_jobs()  # type: ignore[attr-defined]
    assert recovered == ["job_w"]

    with db.session(db_path) as conn:
        job = repository.get_job(conn, "job_w")
    assert job is not None
    assert job["status"] == "queued"
    assert job["stage"] == "beats_done", "崩溃恢复必须保留 stage（从该 stage 续跑）"


def test_a_stale_holder_cannot_commit_after_a_recovery_and_a_reclaim(
    db_path: Path,
    workspace: object,
    clock: object,
) -> None:
    """**恢复 → 重新领取 → 陈旧持有者提交不上去**（审计 **BE2** · P3 · **结果级**）。

    ⚠️ **这就是 BE2 的判据**：旧写法（CAS 只比 `status`）下，A 的陈旧回写**被接受**
    → **同一条作业被两个 worker 同时持有** → 本用例**红**。
    """
    seed_job(db_path)
    with db.session(db_path) as conn:
        claimed_a = repository.claim_next_job(conn, queue="inference", now=NOW)
    assert claimed_a is not None
    epoch_a = int(claimed_a["lease_epoch"])

    # 崩溃恢复（世代 +1）→ B 重新领取（世代再 +1）
    with db.session(db_path) as conn:
        assert repository.recover_stale_jobs(
            conn, queue="inference", stale_before=LATER, now=LATER
        ) == ["job_w"]
    with db.session(db_path) as conn:
        claimed_b = repository.claim_next_job(conn, queue="inference", now=LATER)
    assert claimed_b is not None
    epoch_b = int(claimed_b["lease_epoch"])
    assert epoch_b > epoch_a

    # A 拿着**已经作废**的凭据来提交 → **必须被拒**
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        repository.update_job(
            conn,
            "job_w",
            status="done",
            expected_status="running",
            expected_lease_epoch=epoch_a,
            now=LATER,
        )
    with db.session(db_path) as conn:
        job = repository.get_job(conn, "job_w")
    assert job is not None
    assert job["status"] == "running", "陈旧持有者的回写不许被接受（BE2）"


def test_a_worker_that_lost_the_lease_does_not_touch_the_job(
    db_path: Path,
    workspace: object,
    clock: object,
) -> None:
    """**worker 发现租约丢了** → **放弃回写**（不改这条作业的状态）。

    ⚠️ **反例**：让它**照写不误** → 陈旧持有者把**别人**的作业标成 `done`
    → **BD1 的标题后果** → 本用例**红**。
    """
    seed_job(db_path)
    with db.session(db_path) as conn:
        claimed = repository.claim_next_job(conn, queue="inference", now=NOW)
    assert claimed is not None
    stale = dict(claimed)

    # 另一个进程恢复 + 重新领取 → 世代变了
    with db.session(db_path) as conn:
        assert repository.recover_stale_jobs(
            conn, queue="inference", stale_before=LATER, now=LATER
        ) == ["job_w"]
    with db.session(db_path) as conn:
        assert repository.claim_next_job(conn, queue="inference", now=LATER) is not None

    worker = make_worker(
        db_path=db_path,
        workspace=workspace,  # type: ignore[arg-type]
        clock=clock,  # type: ignore[arg-type]
        handlers=recording_handlers([]),
    )
    outcome = worker.process(stale)
    assert outcome.result == "lost_lease"

    with db.session(db_path) as conn:
        job = repository.get_job(conn, "job_w")
    assert job is not None
    assert job["status"] == "running", "租约丢了也不许改这条作业"


def test_a_failing_stage_marks_the_job_as_failed_with_the_reason(
    db_path: Path,
    workspace: object,
    clock: object,
) -> None:
    """**阶段失败 → `status = failed` + `error` 记录**（**不许**吞异常）。

    ⚠️ **反例**：把异常**吞掉**（`except Exception: pass`）→ 作业永远停在 `running`
    → 用户只看到「转圈」→ 本用例**红**。
    """
    seed_job(db_path)

    def boom(context: object) -> None:
        raise RuntimeError("转码炸了")

    handlers = recording_handlers([])
    handlers["ingest"] = boom  # type: ignore[assignment]
    worker = make_worker(
        db_path=db_path,
        workspace=workspace,  # type: ignore[arg-type]
        clock=clock,  # type: ignore[arg-type]
        handlers=handlers,
    )
    outcome = worker.run_once()
    assert outcome is not None
    assert outcome.result == "failed"
    assert "转码炸了" in (outcome.error or "")

    with db.session(db_path) as conn:
        job = repository.get_job(conn, "job_w")
        logs = repository.list_job_logs(conn, "job_w")
    assert job is not None
    assert job["status"] == "failed"
    assert "转码炸了" in str(job["error"])
    assert any(log["level"] == "error" for log in logs)


def test_the_error_can_be_cleared_after_a_failure(
    db_path: Path,
    workspace: object,
    clock: object,
) -> None:
    """**`error` 可清空**（审计 **BA5** 口径：「未提供」≠「显式 null」）。

    ⚠️ **反例**：把 `error` 的「未提供」当成「显式 null」→ **失败原因擦不掉**
    → 重试成功后作业仍显示「失败：boom」→ **状态标签与事实不符** → 本用例**红**。
    """
    seed_job(db_path)
    with db.session(db_path) as conn:
        claimed = repository.claim_next_job(conn, queue="inference", now=NOW)
    assert claimed is not None
    with db.session(db_path) as conn:
        failed = repository.update_job(
            conn,
            "job_w",
            status="failed",
            error="boom",
            expected_status="running",
            expected_lease_epoch=int(claimed["lease_epoch"]),
            now=NOW,
        )
    assert failed["error"] == "boom"

    with db.session(db_path) as conn:
        cleared = repository.update_job(
            conn,
            "job_w",
            error=None,
            # ⚠️ **审计 BF1**：清空失败原因**也是**写 `jobs` 行 → 作业已被领用
            #   → **必须带凭据**（不然任何调用方都能擦掉别人的失败原因 → 界面与事实不符）。
            expected_lease_epoch=int(claimed["lease_epoch"]),
            now=NOW,
        )
    assert cleared["error"] is None, "失败原因擦不掉（BA5）"


def test_the_worker_leaves_a_trail_in_the_job_logs(
    db_path: Path,
    workspace: object,
    clock: object,
) -> None:
    """**worker 的每一步都留痕**（`job_logs` · 方案 §5.4）。

    ⚠️ **反例**：把 `write_job_log` 去掉 → 「它到底做到哪一步」**查不到**
    → 「崩溃后从上次继续」**说不清** → 本用例**红**。
    """
    seed_job(db_path)
    worker = make_worker(
        db_path=db_path,
        workspace=workspace,  # type: ignore[arg-type]
        clock=clock,  # type: ignore[arg-type]
        handlers=recording_handlers([]),
    )
    worker.run_once()

    with db.session(db_path) as conn:
        logs = repository.list_job_logs(conn, "job_w")
    messages = [str(log["message"]) for log in logs]
    assert any("领到了作业" in message for message in messages)
    assert any("开始阶段" in message for message in messages)
    assert any("阶段" in message and "完成" in message for message in messages)
    assert all(log["job_id"] == "job_w" for log in logs)
    assert all(log["created_at"] for log in logs)
