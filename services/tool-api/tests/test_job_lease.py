"""**租约世代（`lease_epoch`）· 重试入口**（审计 **BE2** / **BE3** · P3）。

**BE2 —— 崩溃恢复入口仍可让两个 worker 同时持有同一条作业**：

`status` 的比较并交换**只比一个值** → 「**恢复 → 重新领取**」之后，库里的 `status`
又回到**同一个值**（`running`）→ **恢复前**那个持有者（陈旧持有者）拿手里的
`expected_status='running'` 回写**照样被接受** → **同一条作业被两个 worker 同时持有**
（BD1 的标题后果仍可达）。

→ 解法 = **租约世代**（`jobs.lease_epoch`）：领取与恢复**各自 +1**；
回写**必须**带上「**本次领用的凭据**」（`expected_lease_epoch`）→ **陈旧持有者被拒**。

**BE3 —— 「重试」在单调状态机下无合法迁移**：

终态出边为空 → `failed → queued` 走普通回写**必被拒** → 实现者只可能**绕过状态机**
→ **第二个绕过点**。→ 解法 = **显式入口** `repository.requeue_job`（与崩溃恢复同款）
→ **终态出边保持为空**。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from tool_api import db, repository
from tool_api.repository import (
    claim_next_job,
    create_job,
    recover_stale_jobs,
    requeue_job,
    update_job,
)
from tool_api.stages import JobStatusTransitionError

#: 固定时间戳。
NOW: str = "2026-12-27T12:00:00+00:00"
#: 稍晚的时刻（模拟「另一个进程在稍后做崩溃恢复」）。
LATER: str = "2026-12-27T12:10:00+00:00"


def _seed_job(db_path: Path, job_id: str = "job_lease", queue: str = "inference") -> None:
    """建一条作业（`stage = imported` · `lease_epoch = 0`）。

    :param db_path: 库文件
    :param job_id: 作业 id
    :param queue: 队列
    """
    with db.session(db_path) as conn:
        create_job(
            conn,
            job_id=job_id,
            title="样例",
            source_kind="url",
            source="https://example.com/clip",
            queue=queue,
            out_dir=f"jobs/{job_id}",
            now=NOW,
        )


# ── BE2 ───────────────────────────────────────────────────────────────────


def test_claiming_a_job_bumps_the_lease_epoch(tmp_path: Path) -> None:
    """**领取**必须递增租约世代（`lease_epoch`）（审计 **BE2** · P3）。

    ⚠️ **反例**：把领取里的 `lease_epoch = lease_epoch + 1` 去掉 → 世代号永远是 0
    → 本用例**红**（陈旧持有者与新持有者**世代相同** → 挡不住）。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn:
        claimed = claim_next_job(conn, queue="inference", now=NOW)
    assert claimed is not None
    assert int(claimed["lease_epoch"]) == 1, "领取必须把世代号 +1（它就是「本次领用的凭据」）"


def test_recovering_a_stale_job_bumps_the_lease_epoch(tmp_path: Path) -> None:
    """**崩溃恢复**必须递增租约世代（审计 **BE2** · P3）。

    ⚠️ **反例**：把恢复里的 `lease_epoch = lease_epoch + 1` 去掉 → 陈旧持有者的凭据
    **仍然有效** → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn:
        claimed = claim_next_job(conn, queue="inference", now=NOW)
    assert claimed is not None

    with db.session(db_path) as conn:
        recovered = recover_stale_jobs(conn, queue="inference", stale_before=LATER, now=LATER)
    assert recovered == ["job_lease"]

    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_lease")
    assert after is not None
    assert int(after["lease_epoch"]) == 2, "恢复必须把世代号 +1（陈旧持有者的凭据立刻作废）"


def test_a_stale_holder_cannot_write_back_after_a_recovery_and_a_reclaim(tmp_path: Path) -> None:
    """**恢复 → 重新领取 → 陈旧持有者的回写必须被拒**（审计 **BE2** · P3 · **结果级**）。

    ⚠️ **这条是 BE2 的判据本身**：旧写法（CAS 只比 `status`）下，第四步**被接受**
    → **同一条作业被两个 worker 同时持有** → BD1 的标题后果仍可达。

    ⚠️ **反例 ①**：把 `update_job` 的 WHERE 里的 `lease_epoch = ?` 去掉
    → 陈旧回写**被接受** → 本用例**红**。
    ⚠️ **反例 ②**：把「缺凭据 / 世代不符」的当场拒去掉 → 同上 → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    # ① worker A 领走作业 → 拿到世代号
    with db.session(db_path) as conn:
        claimed_a = claim_next_job(conn, queue="inference", now=NOW)
    assert claimed_a is not None
    epoch_a = int(claimed_a["lease_epoch"])

    # ② A 静默 → 另一个进程做崩溃恢复（世代号 +1 → A 的凭据作废）
    with db.session(db_path) as conn:
        assert recover_stale_jobs(conn, queue="inference", stale_before=LATER, now=LATER) == [
            "job_lease"
        ]

    # ③ worker B 领走**同一条**（世代号再 +1）
    with db.session(db_path) as conn:
        claimed_b = claim_next_job(conn, queue="inference", now=LATER)
    assert claimed_b is not None
    assert claimed_b["id"] == "job_lease"
    epoch_b = int(claimed_b["lease_epoch"])
    assert epoch_b > epoch_a, "重新领取必须换一个世代号"

    # ④ A 拿**自己那个已经作废的**世代号回写终态 → **必须被拒**
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(
            conn,
            "job_lease",
            status="done",
            expected_status="running",
            expected_lease_epoch=epoch_a,
            now=LATER,
        )
    with db.session(db_path) as conn:
        after_a = repository.get_job(conn, "job_lease")
    assert after_a is not None
    assert after_a["status"] == "running", "陈旧持有者的回写不许被接受（BE2）"

    # ⑤ B 拿**最新**世代号回写 → **被接受**（防线不许把正常回写也拒掉）
    with db.session(db_path) as conn:
        updated = update_job(
            conn,
            "job_lease",
            status="done",
            expected_status="running",
            expected_lease_epoch=epoch_b,
            now=LATER,
        )
    assert updated["status"] == "done"


def test_a_stale_holder_without_the_credential_is_refused(tmp_path: Path) -> None:
    """**没带凭据的陈旧持有者**也必须被拒（审计 **BE2** · P3）。

    ⚠️ **为什么这条也要**：若「缺凭据」被**放行**（例如兜底成「不校验」）
    → 陈旧持有者只要**不带** `expected_lease_epoch` 就能绕过整个世代防线 → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn:
        assert claim_next_job(conn, queue="inference", now=NOW) is not None

    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(
            conn,
            "job_lease",
            status="done",
            expected_status="running",
            now=LATER,
        )
    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_lease")
    assert after is not None
    assert after["status"] == "running"


def test_a_stale_holder_cannot_advance_the_stage_either(tmp_path: Path) -> None:
    """**陈旧持有者的 stage 回写**也必须被拒（审计 **BE2** · P3）。

    ⚠️ **为什么 stage 也要守**：只守 `status` 的话，陈旧持有者仍能**把 stage 写回去**
    → 阶段错乱（BD1 的原始后果之一）→ 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn:
        claimed_a = claim_next_job(conn, queue="inference", now=NOW)
    assert claimed_a is not None
    epoch_a = int(claimed_a["lease_epoch"])

    with db.session(db_path) as conn:
        assert recover_stale_jobs(conn, queue="inference", stale_before=LATER, now=LATER) == [
            "job_lease"
        ]
    with db.session(db_path) as conn:
        assert claim_next_job(conn, queue="inference", now=LATER) is not None

    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(
            conn,
            "job_lease",
            stage="decoded",
            expected_lease_epoch=epoch_a,
            now=LATER,
        )
    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_lease")
    assert after is not None
    assert after["stage"] == "imported", "陈旧持有者不许推进 stage（BE2）"


def test_a_job_that_was_never_claimed_needs_no_credential(tmp_path: Path) -> None:
    """**从没被领过的作业**（`lease_epoch == 0`）写 `status` **不要求**凭据。

    ⚠️ **为什么要有这条**：若「一律要求凭据」→ 「刚建好的作业」连第一次 stage 回写
    都写不了 → worker 第一步就**卡死** → 本用例**红**（这是「别把守卫做成阻塞」的对偶）。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn:
        updated = update_job(
            conn,
            "job_lease",
            stage="decoded",
            status="running",
            expected_status="queued",
            now=NOW,
        )
    assert updated["stage"] == "decoded"
    assert updated["status"] == "running"


# ── BF1 / BF2 ──────────────────────────────────────────────────────────────
#
# ⚠️ **BF1**：租约凭据的作用域曾经**只对** `status` / `stage` → `progress` / `error`
# **裸奔** → **陈旧持有者能改写别人的作业**（`error` = **失败原因** → **擦得掉**
# → **界面显示与事实不符** · **不报错**）。
# ⚠️ **BF2**：「这条作业已被领用了吗」这个**前提判定**曾经用**函数现读值**
# → **窄窗 CAS 复发**（审计 BD1 揭过的那个坑）→ 判定必须交给**写的那一刻**。


def _claim_then_lose_the_lease(db_path: Path) -> tuple[int, int]:
    """领一次 → 崩溃恢复 → 再领一次 → 返回（陈旧持有者的世代号 · 当前持有者的世代号）。

    :param db_path: 库文件
    :returns: （陈旧持有者的世代号 · 当前持有者的世代号）
    """
    with db.session(db_path) as conn:
        claimed_a = claim_next_job(conn, queue="inference", now=NOW)
    assert claimed_a is not None
    epoch_a = int(claimed_a["lease_epoch"])
    with db.session(db_path) as conn:
        assert recover_stale_jobs(conn, queue="inference", stale_before=LATER, now=LATER) == [
            "job_lease"
        ]
    with db.session(db_path) as conn:
        claimed_b = claim_next_job(conn, queue="inference", now=LATER)
    assert claimed_b is not None
    epoch_b = int(claimed_b["lease_epoch"])
    assert epoch_b > epoch_a, "重新领取必须换一个世代号"
    return epoch_a, epoch_b


def test_a_stale_holder_cannot_write_the_progress(tmp_path: Path) -> None:
    """**陈旧持有者写 `progress`** 也必须被拒（审计 **BF1** · P2）。

    ⚠️ **为什么必须守**：凭据要求曾经**只对** `status` / `stage` → `progress` **裸奔**
    → 陈旧持有者能改写别人的进度 → **界面显示与事实不符**（**不报错**）。

    ⚠️ **反例 ①**：把 `progress` 从 `repository._CREDENTIAL_SCOPE` 里去掉
    → 「已被领用 → 不许无凭据地写 `progress`」**失效** → 本用例**红**。
    ⚠️ **反例 ②**：把 WHERE 里的租约条件去掉 → 同上 → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)
    epoch_a, _epoch_b = _claim_then_lose_the_lease(db_path)

    # ① 陈旧持有者拿着**已经作废的凭据**写 progress → 必须被拒
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(conn, "job_lease", progress=0.9, expected_lease_epoch=epoch_a, now=LATER)

    # ② **完全不带凭据**写 progress → 也必须被拒（BF1：凭据要求覆盖**任何**写 jobs 行的路径）
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(conn, "job_lease", progress=0.9, now=LATER)

    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_lease")
    assert after is not None
    assert float(after["progress"]) == 0.0, "progress 被陈旧持有者改写了（审计 BF1）"


def test_a_stale_holder_cannot_write_the_error(tmp_path: Path) -> None:
    """**陈旧持有者写 `error`** 也必须被拒（审计 **BF1** · P2）。

    ⚠️ **`error` 尤其危险**：它是**失败原因** → 陈旧持有者能把它**擦掉 / 改写**
    → **界面显示与事实不符**（**不报错**）→ 这是审计 **BA5** 「失败原因擦不掉」的反面。

    ⚠️ **反例 ①**：把 `error` 从 `repository._CREDENTIAL_SCOPE` 里去掉 → 本用例**红**。
    ⚠️ **反例 ②**：把 WHERE 里的租约条件去掉 → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)
    epoch_a, _epoch_b = _claim_then_lose_the_lease(db_path)

    # ① 陈旧持有者拿着**已经作废的凭据**写 error → 必须被拒
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(
            conn,
            "job_lease",
            error="被别人改写",
            expected_lease_epoch=epoch_a,
            now=LATER,
        )

    # ② **完全不带凭据**写 error → 也必须被拒
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(conn, "job_lease", error="被别人改写", now=LATER)

    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_lease")
    assert after is not None
    assert after["error"] is None, "失败原因被陈旧持有者改写了（审计 BF1）"


def test_a_holder_without_the_credential_cannot_advance_the_stage_either(tmp_path: Path) -> None:
    """**不带凭据**推进 `stage` 也必须被拒（审计 **BF1** · P2）。

    ⚠️ **与「陈旧凭据」那条各守一个分支**：
    · `test_a_stale_holder_cannot_advance_the_stage_either` 守「**凭据作废**」的分支；
    · 本条守「**根本没有凭据**」的分支（`stage` 曾经**不在**凭据作用域里）。

    ⚠️ **反例 ①**：把 `stage` 从 `repository._CREDENTIAL_SCOPE` 里去掉 → 本用例**红**。
    ⚠️ **反例 ②**：把 WHERE 里的租约条件去掉 → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)
    _epoch_a, _epoch_b = _claim_then_lose_the_lease(db_path)

    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(conn, "job_lease", stage="decoded", now=LATER)

    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_lease")
    assert after is not None
    assert after["stage"] == "imported", "stage 被无凭据的写者推进了（审计 BF1）"


def test_the_credential_requirement_is_decided_at_write_time_not_by_the_stale_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**「已被领用了吗」由写的那一刻判**（审计 **BF2** · P2 · **窄窗反例**）。

    ⚠️ **窄窗怎么造出来的**（**确定性**，不靠运气）：
    ① 调用方在**领取之前**读到那一行（`lease_epoch = 0`）；
    ② **另一个 worker 领取了它**（世代 +1）；
    ③ 本次回写**仍然拿着那份陈旧读值**当前提 → 若判定用**函数现读值**
    → 「已被领用吗」的答案**按旧读值**走 → 缺凭据那条拒**不触发**
    → 回写**被接受** → **两个持有者同时推进同一条作业**（审计 BE2 的标题后果仍可达）。

    ⚠️ **反例 ①**：把「是否已被领用」的判定挪回**函数现读值**
    （即：WHERE 里不带租约条件、只在 Python 侧判）→ 本用例**红**。
    ⚠️ **反例 ②**：把 WHERE 里的租约条件去掉 → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    # ① 读到「还没被领用」的那一行（**读**发生在领取之前）
    with db.session(db_path) as conn:
        stale_snapshot = repository.get_job(conn, "job_lease")
    assert stale_snapshot is not None
    assert int(stale_snapshot["lease_epoch"]) == 0

    # ② 另一个 worker 领取了它（世代 +1）
    with db.session(db_path) as conn:
        assert claim_next_job(conn, queue="inference", now=NOW) is not None

    # ③ 让 `update_job` 的**第一次读**拿到那份陈旧快照（复现窄窗）
    real_get_job = repository.get_job
    calls = {"count": 0}

    def stale_read(conn: object, job_id: str) -> dict[str, object] | None:
        calls["count"] += 1
        row = real_get_job(conn, job_id)  # type: ignore[arg-type]
        if calls["count"] == 1:
            return dict(stale_snapshot)  # type: ignore[arg-type]
        return row  # type: ignore[return-value]

    monkeypatch.setattr(repository, "get_job", stale_read)

    # ④ 拿着陈旧前提的回写 → **必须被拒**（判定发生在写的那一刻）
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(conn, "job_lease", stage="decoded", now=LATER)

    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_lease")
    assert after is not None
    assert after["stage"] == "imported", "窄窗里的陈旧回写被接受了（审计 BF2）"
    assert int(after["lease_epoch"]) == 1


def test_the_api_refuses_a_write_without_the_credential_on_a_claimed_job(client: object) -> None:
    """**API 层**：作业已被领用时，不带凭据的写 → **409**（审计 **BF1** · P2）。

    ⚠️ **不许退化成 500**（审计 **BD4** 已实测过「删掉映射 → 409 变 500」那条反例）
    → 本条把 `progress` / `error` 两条**裸奔**的路径**钉在 409 上**。

    ⚠️ **反例**：把 `JobConflictError` → 409 的映射删掉 → 本用例**红**。
    """
    job = _api_job(client)
    job_id = str(job["id"])
    db_path = client.app.state.settings.db_path  # type: ignore[attr-defined]

    with db.session(db_path) as conn:
        assert claim_next_job(conn, queue="inference", now=NOW) is not None

    progress = client.patch(f"/api/jobs/{job_id}", json={"progress": 0.9})  # type: ignore[attr-defined]
    assert progress.status_code == 409, f"缺凭据的 progress 必须是 409，不是 500：{progress.text}"
    error = client.patch(f"/api/jobs/{job_id}", json={"error": "被别人改写"})  # type: ignore[attr-defined]
    assert error.status_code == 409, f"缺凭据的 error 必须是 409，不是 500：{error.text}"

    after = client.get(f"/api/jobs/{job_id}").json()  # type: ignore[attr-defined]
    assert float(after["progress"]) == 0.0, "progress 被无凭据地改了（审计 BF1）"
    assert after["error"] is None, "失败原因被无凭据地改了（审计 BF1）"


# ── BE3 ───────────────────────────────────────────────────────────────────


def test_retrying_a_failed_job_goes_back_to_queued(tmp_path: Path) -> None:
    """**重试**：`failed → queued`（审计 **BE3** · P3 · **显式入口**）。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn:
        assert claim_next_job(conn, queue="inference", now=NOW) is not None
        update_job(
            conn,
            "job_lease",
            status="failed",
            expected_status="running",
            expected_lease_epoch=1,
            error="boom",
            now=NOW,
        )

    with db.session(db_path) as conn:
        requeued = requeue_job(conn, "job_lease", expected_status="failed", now=LATER)
    assert requeued["status"] == "queued"
    assert requeued["error"] is None, "重试必须清空 error（BA5：失败原因擦得掉）"
    assert int(requeued["lease_epoch"]) == 2, "重试必须递增世代号（与崩溃恢复同一道防线）"


def test_retrying_from_a_state_that_is_not_a_failure_is_refused(tmp_path: Path) -> None:
    """**重试只许从 `failed` / `canceled` 出发**（审计 **BE3** · P3 · **拒绝型**）。

    ⚠️ **反例**：把 `REQUEUE_SOURCES` 放宽到含 `done` → 「已完成」的作业被拖回队列
    → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn:
        assert claim_next_job(conn, queue="inference", now=NOW) is not None
        update_job(
            conn,
            "job_lease",
            status="done",
            expected_status="running",
            expected_lease_epoch=1,
            now=NOW,
        )

    with db.session(db_path) as conn, pytest.raises(ValueError, match="failed"):
        requeue_job(conn, "job_lease", expected_status="done", now=LATER)
    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_lease")
    assert after is not None
    assert after["status"] == "done", "被拒的重试不许留下任何痕迹"


def test_retrying_with_a_stale_expected_status_is_refused(tmp_path: Path) -> None:
    """**重试的比较基准 = 调用方读到的旧值**（审计 **BE3** · P3）。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn:
        assert claim_next_job(conn, queue="inference", now=NOW) is not None
        update_job(
            conn,
            "job_lease",
            status="failed",
            expected_status="running",
            expected_lease_epoch=1,
            now=NOW,
        )

    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        requeue_job(conn, "job_lease", expected_status="canceled", now=LATER)
    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_lease")
    assert after is not None
    assert after["status"] == "failed"


@pytest.mark.parametrize("terminal", ["done", "failed", "canceled"])
def test_the_terminal_states_still_have_no_outgoing_edges(tmp_path: Path, terminal: str) -> None:
    """**三个终态的出边都保持为空**（审计 **BE3** · P3 / **BF4** · P2）。

    ⚠️ **为什么必须逐个跑**（审计 **BF4**）：原断言**只举 `failed`**
    → 给 `done` 或 `canceled` 加一条出边（`("queued",)`）→ **仓内全部测试仍全绿**
    → 终态作业可被普通回写拖回队列 → **终态不再终态**（**不报错**）。

    ⚠️ **反例 ①**：给 `done` 加一条 `("queued",)` → 本用例**红**。
    ⚠️ **反例 ②**：给 `canceled` 加一条 `("queued",)` → 本用例**红**。
    ⚠️ **反例 ③**：给 `failed` 加一条 `("queued",)` → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn:
        assert claim_next_job(conn, queue="inference", now=NOW) is not None
        update_job(
            conn,
            "job_lease",
            status=terminal,
            expected_status="running",
            expected_lease_epoch=1,
            now=NOW,
        )

    # 终态 → `queued`：**没有合法迁移** → 必须被状态机拒
    with db.session(db_path) as conn, pytest.raises(JobStatusTransitionError):
        update_job(
            conn,
            "job_lease",
            status="queued",
            expected_status=terminal,
            expected_lease_epoch=1,
            now=LATER,
        )

    # 被拒的回写不许留下任何痕迹（终态**仍然是**终态）
    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_lease")
    assert after is not None
    assert after["status"] == terminal, f"{terminal} 被拖回了别的状态（审计 BF4）"


# ── BE3 · API 层 ──────────────────────────────────────────────────────────


def _api_job(client: object) -> dict[str, object]:
    """在 API 层建一条作业。

    :param client: 测试客户端
    :returns: 作业行
    """
    response = client.post(  # type: ignore[attr-defined]
        "/api/jobs",
        json={
            "source_kind": "url",
            "source": "https://example.com/clip",
            "queue": "inference",
            "title": "样例作业",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_the_retry_endpoint_requeues_a_failed_job(client: object) -> None:
    """**`POST /api/jobs/{id}/retry`** 把失败的作业搬回队列（审计 **BE3** · P3 · API 层）。

    ⚠️ **反例**：把端点里的 `requeue_job` 换成普通回写 → 终态出边为空 → **409**
    → 本用例**红**（那条路**走不通**）。
    """
    job = _api_job(client)
    job_id = str(job["id"])

    failed = client.patch(  # type: ignore[attr-defined]
        f"/api/jobs/{job_id}",
        json={"status": "failed", "expected_status": "queued", "error": "boom"},
    )
    assert failed.status_code == 200, failed.text

    retried = client.post(  # type: ignore[attr-defined]
        f"/api/jobs/{job_id}/retry",
        json={"expected_status": "failed"},
    )
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "queued"
    assert retried.json()["error"] is None, "重试必须清空 error（BA5）"


def test_the_retry_endpoint_refuses_a_stale_expected_status(client: object) -> None:
    """**重试端点的比较基准 = 调用方读到的旧值** → 不匹配 **409**（审计 **BE3**）。"""
    job = _api_job(client)
    job_id = str(job["id"])

    failed = client.patch(  # type: ignore[attr-defined]
        f"/api/jobs/{job_id}",
        json={"status": "failed", "expected_status": "queued", "error": "boom"},
    )
    assert failed.status_code == 200, failed.text

    stale = client.post(  # type: ignore[attr-defined]
        f"/api/jobs/{job_id}/retry",
        json={"expected_status": "canceled"},
    )
    assert stale.status_code == 409, stale.text
    assert client.get(f"/api/jobs/{job_id}").json()["status"] == "failed"  # type: ignore[attr-defined]


def test_the_retry_endpoint_refuses_a_state_that_is_not_a_failure(client: object) -> None:
    """**重试端点只许从失败类终态出发** → 别的状态 **422**（拒绝型 · 审计 **BE3**）。"""
    job = _api_job(client)
    job_id = str(job["id"])

    refused = client.post(  # type: ignore[attr-defined]
        f"/api/jobs/{job_id}/retry",
        json={"expected_status": "done"},
    )
    assert refused.status_code == 422, refused.text


# ── job_logs（T20 的写入端住在 tool-api 的数据层） ─────────────────────────


def test_job_logs_can_be_written_and_listed(tmp_path: Path) -> None:
    """**`job_logs` 表有写入端**（方案 §5.4 · T20）。

    ⚠️ **反例**：把 `write_job_log` 的 INSERT 去掉 → 作业日志**一条不留**
    → 「崩溃后从上次继续」**说不清** → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn:
        written = repository.write_job_log(
            conn,
            job_id="job_lease",
            stage="imported",
            level="info",
            message="领到了作业",
            now=NOW,
        )
    assert written["job_id"] == "job_lease"
    assert written["message"] == "领到了作业"

    with db.session(db_path) as conn:
        logs = repository.list_job_logs(conn, "job_lease")
    assert len(logs) == 1
    assert logs[0]["level"] == "info"


def test_job_log_levels_are_checked(tmp_path: Path) -> None:
    """**`job_logs.level` 有取值机**（拒绝型）。

    ⚠️ **反例**：去掉 `level` 的取值检查 → 任意字符串都能写进去 → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn, pytest.raises(ValueError, match="level"):
        repository.write_job_log(
            conn,
            job_id="job_lease",
            stage="imported",
            level="chatty",
            message="x",
            now=NOW,
        )
