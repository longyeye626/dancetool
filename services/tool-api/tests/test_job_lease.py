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

import functools
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

import pytest
from fastapi.testclient import TestClient
from tool_api import db, repository
from tool_api.repository import (
    claim_next_job,
    create_job,
    recover_stale_jobs,
    requeue_job,
    update_job,
)
from tool_api.stages import JOB_STATUS_TRANSITIONS, JobStatusTransitionError

#: 固定时间戳。
NOW: str = "2026-12-27T12:00:00+00:00"
#: 稍晚的时刻（模拟「另一个进程在稍后做崩溃恢复」）。
LATER: str = "2026-12-27T12:10:00+00:00"

#: 终态的**唯一真相源**（三个终态 · 审计 **BG2**）。
#:
#: ⚠️ **为什么单独抽出来**：终态集合本身就是**判据**（不是测试应用的型参）
#: → 只有它被一处定义，下面的**守门用例**与**集合守门用例**才能共用同一份口径。
TERMINAL_STATUSES: tuple[str, ...] = ("done", "failed", "canceled")

#: 被拒的回写做过的**逐列比对**（审计 **BG5**）。
_ROW_CHECKS: list[str] = []

_F = TypeVar("_F", bound=Callable[..., Any])


def assert_row_untouched(
    before: dict[str, Any],
    after: dict[str, Any],
    *,
    what: str,
) -> None:
    """**被拒的回写不许在库里留下任何痕迹**（审计 **BG5** · P3）。

    ⚠️ **为什么只写在这一处**：这条判据写在两个地方 = 几处大小不一
    → 一处收紧、一处放松 → 「几处不一致」。这里收口径（逐列比对）。

    ⚠️ **为什么还要护一个装饰器**（审计 **BG5** 的落点）：
    判据一旦被**静默删掉**（把逐列比对换成更弱的断言）→ **没有任何用例会红**
    → 守门被收窄而**无人察觉**。装饰器负责强制「挂了它的用例**必须真的调用过**」。

    :param before: 拒绝**之前**的那一行
    :param after: 拒绝**之后**的那一行
    :param what: 描述用（拒绝的是哪一次回写）
    """
    differing = sorted(
        column for column in set(before) | set(after) if before.get(column) != after.get(column)
    )
    _ROW_CHECKS.append(what)
    assert not differing, (
        f"{what}：被拒的回写在库里留下了痕迹（不同的列 = {differing}）"
        "（审计 BG5：被拒的回写必须一字未动）"
    )


def requires_row_untouched_check(func: _F) -> _F:
    """装饰器：挂了它的用例**必须**真的做了「被拒的回写不许留痕」的逐列比对。

    ⚠️ **为什么要有它**（审计 **BG5**）：判据被删掉时必须**当场红**。

    :param func: 被装饰的用例
    :returns: 装饰后的用例
    """

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        before = len(_ROW_CHECKS)
        result = func(*args, **kwargs)
        assert len(_ROW_CHECKS) > before, (
            f"用例 {func.__name__} 必须调用 assert_row_untouched"
            "（审计 BG5：「被拒的回写不许留下任何痕迹」"
            "这条判据不许被静默删掉）"
        )
        return result

    return wrapper  # type: ignore[return-value]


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


@pytest.mark.parametrize("terminal", TERMINAL_STATUSES)
@requires_row_untouched_check
def test_the_terminal_states_still_have_no_outgoing_edges(tmp_path: Path, terminal: str) -> None:
    """**三个终态的出边都保持为空**（审计 **BE3** · P3 / **BF4** · P2 / **BG2** · P3）。

    ⚠️ **为什么必须逐个跑**（审计 **BF4**）：原断言**只举 `failed`**
    → 给 `done` 或 `canceled` 加一条出边（`("queued",)`）→ **仓内全部测试仍全绿**
    → 终态作业可被普通回写拖回队列 → **终态不再终态**（**不报错**）。

    ⚠️ **它守哪几条**（审计 **BG6** 的留痕要求）：
    · **守**「三个终态**逐个**没有出边」；
    · **不守**「读-改-写不会互相覆盖」→ 那是 `test_jobs_api.py` 里
      `test_a_concurrent_read_modify_write_never_overwrites_the_other_writer` 的职责；
    · **守**「被拒的回写不许留下任何痕迹」→ 由**共担的** `assert_row_untouched` 承担
      （装饰器强制本用例**必须**调用它 · 审计 **BG5**）。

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

    # 拒之前的快照（**逐列比对**的基准 · 审计 BG5）
    with db.session(db_path) as conn:
        before = repository.get_job(conn, "job_lease")
    assert before is not None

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

    # 被拒的回写不许留下任何痕迹（终态**仍然是**终态 · **一字未动**）
    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_lease")
    assert after is not None
    assert after["status"] == terminal, f"{terminal} 被拖回了别的状态（审计 BF4）"
    assert_row_untouched(before, after, what=f"{terminal} 的出边被拒")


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


# ── BG1 ~ BG5（第五十九轮的六条 P3 里的五条） ─────────────────────────────────

# ── BG2：终态**集合**本身的守门 ───────────────────────────────────────────────


def _parametrized_terminal_states() -> tuple[str, ...]:
    """取出终态出边用例的**参数集**（审计 **BG2**）。

    ⚠️ **为什么用「标记自省」而不是「收集结果」**：收集结果依赖 pytest 的收集与筛选
    （只跑一条时**收集不到** → **假红**）→ 标记是**函数自身**的属性
    → 与「跑哪几条」无关 → **只跑这一条**也能判红。

    :returns: 参数集（终态名）
    """
    marks = [
        mark
        for mark in test_the_terminal_states_still_have_no_outgoing_edges.pytestmark
        if mark.name == "parametrize"
    ]
    assert marks, "终态出边用例必须带 parametrize 标记（审计 BG2）"
    values = marks[0].args[1]
    assert isinstance(values, list | tuple), "parametrize 的参数集必须是序列"
    return tuple(str(value) for value in values)


def test_the_terminal_state_set_is_exactly_three_and_every_one_of_them_has_no_outgoing_edge() -> (
    None
):
    """**终态的集合本身**必须被守（审计 **BG2** · P3）—— 不是只查三个具名的。

    ⚠️ **为什么要有这条**（审计 **BG2** 的落点）：原守门**逐个点**查三个终态
    → **组合变异**（把守门收窄 + 给某个终态开一条边）→ **全仓全绿**
    → 终态不再终态（**不报错**）→ 所以要**对集合本身守**：
    ① **终态键的集合**恰好是 `{done, failed, canceled}`（**不多不少**）；
    ② **每一个**终态的出边都是空；
    ③ 终态出边用例的**参数集**恰好覆盖这三个（**少一个就红**）。

    ⚠️ **反例（组合变异）**：给 `done` 加一条 `("queued",)`
    → ① 立刻**红**（终态键的集合变成 {failed, canceled}）。
    """
    states_with_no_outgoing_edges = {
        status for status, edges in JOB_STATUS_TRANSITIONS.items() if not edges
    }
    assert states_with_no_outgoing_edges == set(TERMINAL_STATUSES), (
        "终态键的集合必须恰好是 {done, failed, canceled}（不多不少）"
        f"，实际是 {sorted(states_with_no_outgoing_edges)}（审计 BG2）"
    )
    for terminal in TERMINAL_STATUSES:
        assert JOB_STATUS_TRANSITIONS[terminal] == (), (
            f"终态 {terminal} 的出边必须为空（审计 BG2 / BF4）"
        )
    assert set(_parametrized_terminal_states()) == set(TERMINAL_STATUSES), (
        "终态出边用例必须逐个覆盖三个终态（少一个就红 · 审计 BG2）"
        f"，实际参数集 = {_parametrized_terminal_states()}"
    )


# ── BG3：缺凭据当场拒的**诊断分支** ───────────────────────────────────────────


def test_the_missing_credential_diagnosis_names_the_lease_and_differs_from_a_generation_mismatch(
    tmp_path: Path,
) -> None:
    """**缺凭据当场拒**的**诊断分支**必须守（审计 **BG3** · P3 · **BH2** 整改）。

    ⚠️ **为什么它是判据**：两种拒因（「**没带凭据**」与「**世代不符**」）**语义不同**
    → 诊断必须**区分得开** → 否则排障信息失真（**不产出错误数据**）。

    ⚠️ **守的是「结构性事实」，不是中文措辞**（审计 **BH2** · P3）：
    · **拒因码**（`JobConflictError.reason` · 机器可读）→ 两种拒因**可区分**；
    · **字段名** `expected_lease_epoch`（调用方**必须带上的那个字段**）；
    · **错误类型**（`JobConflictError` → **409** · 不许退化成 `ValueError` / 500）。
    ⚠️ **中文措辞不许写进断言** → 措辞打磨不该让守门变红（**BH2** 的原病灶）。

    ⚠️ **反例 ①**：把 `_raise_write_conflict` 里那条「缺凭据」的分支改成 `if False:`
    → 拒的行为不变、只丢诊断 → 本用例**红**（拒因码退化成 `write_conflict`
    · 诊断里不再点名 `expected_lease_epoch`）。
    ⚠️ **反例 ②**：把诊断文案改成**不含字段名的通用文案** → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn:
        assert claim_next_job(conn, queue="inference", now=NOW) is not None

    # ① 没带凭据 → 拒因码 = 缺凭据 · 诊断点名 expected_lease_epoch
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError) as missing:
        update_job(conn, "job_lease", progress=0.5, now=LATER)
    missing_error = missing.value
    assert type(missing_error) is repository.JobConflictError, (
        f"缺凭据必须抛 JobConflictError（409），实际 {type(missing_error).__name__}"
    )
    assert missing_error.reason == repository.CONFLICT_REASON_MISSING_CREDENTIAL, (
        f"缺凭据的拒因码必须是 {repository.CONFLICT_REASON_MISSING_CREDENTIAL}，"
        f"实际 {missing_error.reason!r}"
    )
    assert "expected_lease_epoch" in str(missing_error), (
        f"缺凭据的诊断必须点名字段名 expected_lease_epoch：{missing_error}"
    )

    # ② 世代不符 → 拒因码 = 世代不符 · **与 ① 可区分**（靠码，不靠措辞）
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError) as mismatch:
        update_job(conn, "job_lease", progress=0.5, expected_lease_epoch=0, now=LATER)
    mismatch_error = mismatch.value
    assert type(mismatch_error) is repository.JobConflictError, (
        f"世代不符必须抛 JobConflictError（409），实际 {type(mismatch_error).__name__}"
    )
    assert mismatch_error.reason == repository.CONFLICT_REASON_LEASE_GENERATION_MISMATCH, (
        f"世代不符的拒因码必须是 {repository.CONFLICT_REASON_LEASE_GENERATION_MISMATCH}，"
        f"实际 {mismatch_error.reason!r}"
    )
    assert mismatch_error.reason != missing_error.reason, (
        "两种拒因必须**可区分**（缺凭据 ≠ 世代不符 · 审计 BG3 / BH2）"
    )


def test_the_api_missing_credential_detail_names_the_lease(client: TestClient) -> None:
    """**API 层**：409 的 **detail** 必须带**机器可读的拒因码** + 字段名（审计 **BG3** / **BH2**）。

    ⚠️ **守的是「结构性事实」**：**HTTP 状态码**（409）+ **拒因码**（**不锁措辞**）
    + **字段名** `expected_lease_epoch` + **与另一条拒因可区分**。

    ⚠️ **反例 ①**：把那条诊断分支改掉（`if False:`）→ detail 退化成通用文案
    → 拒因码不再是「缺凭据」· 字段名也不在 → 本用例**红**。
    ⚠️ **反例 ②**：把诊断文案改成**不含字段名的通用文案** → 本用例**红**。
    """
    job = _api_job(client)
    job_id = str(job["id"])
    db_path = client.app.state.settings.db_path

    with db.session(db_path) as conn:
        assert claim_next_job(conn, queue="inference", now=NOW) is not None

    response = client.patch(f"/api/jobs/{job_id}", json={"progress": 0.9})
    assert response.status_code == 409, response.text
    detail = str(response.json()["detail"])
    assert repository.CONFLICT_REASON_MISSING_CREDENTIAL in detail, (
        "409 的 detail 必须带机器可读的拒因码 "
        f"{repository.CONFLICT_REASON_MISSING_CREDENTIAL}：{detail}"
    )
    assert "expected_lease_epoch" in detail, (
        f"409 的 detail 必须点名字段名 expected_lease_epoch：{detail}"
    )

    # ② 世代不符 → 同一端点、同一状态码，但**拒因码不同**（可区分）
    stale = client.patch(
        f"/api/jobs/{job_id}",
        json={"progress": 0.9, "expected_lease_epoch": 0},
    )
    assert stale.status_code == 409, stale.text
    stale_detail = str(stale.json()["detail"])
    assert repository.CONFLICT_REASON_LEASE_GENERATION_MISMATCH in stale_detail, (
        "409 的 detail 必须带拒因码 "
        f"{repository.CONFLICT_REASON_LEASE_GENERATION_MISMATCH}：{stale_detail}"
    )
    assert repository.CONFLICT_REASON_MISSING_CREDENTIAL not in stale_detail, (
        f"两种拒因必须可区分（世代不符的 detail 里不许出现缺凭据的码）：{stale_detail}"
    )


# ── BG4：「只刷 `updated_at` 也要凭据」 ──────────────────────────────────────


@requires_row_untouched_check
def test_a_write_that_only_refreshes_the_updated_at_also_needs_the_credential(
    tmp_path: Path,
) -> None:
    """**一列都不写（只刷 `updated_at`）也要凭据**（审计 **BG4** · P3 · **承重**）。

    ⚠️ **为什么它是承重的**：`updated_at` 是**崩溃恢复的僵死判据**的时钟来源
    → 非持有者刷新它 → 能把**僵死判据顶掉** → 别人正在跑的作业被误判成僵死 → 被重置
    → **不报错**。

    ⚠️ **BH1（P3）**：这条被拒路径的**诊断**也必须有守门 → 诊断必须带
    **机器可读的拒因码** + 点名**字段名** `expected_lease_epoch`
    → 且**与「租约世代已变」那条可区分**（靠拒因码，**不靠措辞**）。

    ⚠️ **反例 ①**：把 `needs_credential` 里的 `or not written_columns` 去掉
    → 本用例**红**。
    ⚠️ **反例 ②**：只在 `update_job` 里去掉（`_raise_write_conflict` 保留）
    → 本用例**红**。
    ⚠️ **反例 ③（BH1）**：把 `_raise_write_conflict` 里那条「缺凭据」的分支改成
    `if False:` → 拒的行为不变、只丢诊断 → 本用例**红**。
    ⚠️ **反例 ④（BH1）**：把诊断文案改成**不含字段名的通用文案** → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn:
        assert claim_next_job(conn, queue="inference", now=NOW) is not None

    with db.session(db_path) as conn:
        before = repository.get_job(conn, "job_lease")
    assert before is not None

    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError) as rejected:
        update_job(conn, "job_lease", now=LATER)

    # ⚠️ **BH1**：这条被拒路径的**诊断**必须有守门（拒因码 + 字段名 + 与另一条可区分）。
    rejected_error = rejected.value
    assert rejected_error.reason == repository.CONFLICT_REASON_MISSING_CREDENTIAL, (
        "「只刷 updated_at」的拒因码必须是 "
        f"{repository.CONFLICT_REASON_MISSING_CREDENTIAL}，实际 {rejected_error.reason!r}"
        "（审计 BH1）"
    )
    assert "expected_lease_epoch" in str(rejected_error), (
        "「只刷 updated_at」的诊断必须点名字段名 expected_lease_epoch："
        f"{rejected_error}（审计 BH1）"
    )
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError) as mismatch:
        update_job(conn, "job_lease", now=LATER, expected_lease_epoch=0)
    assert mismatch.value.reason != rejected_error.reason, (
        "「只刷 updated_at」的诊断必须与「租约世代已变」**可区分**（审计 BH1）"
    )

    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_lease")
    assert after is not None
    assert after["updated_at"] == before["updated_at"], (
        "被拒的「只刷 updated_at」不许刷新 updated_at（它会顶掉僵死判据 · 审计 BG4）"
    )
    assert_row_untouched(before, after, what="只刷 updated_at 的回写")


# ── BG5：「被拒的回写不许留下任何痕迹」 ───────────────────────────────────────


@requires_row_untouched_check
def test_a_rejected_write_back_leaves_the_row_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**被拒的回写不许留下任何痕迹**（审计 **BG5** · P3）—— **逐列比对**。

    覆盖**三条**拒绝路径（每一条之后：那一行**一字未动**）：
    ① **缺凭据**（已被领用 → 不带 `expected_lease_epoch`）；
    ② **世代不符**（带了一个已经作废的世代号）；
    ③ **窄窗**（读到的旧值说「没被领用」，中途被领取 → 回写仍被拒）。

    ⚠️ **反例 ①**：把 `assert_row_untouched` 换成只比一列 → 本用例**红**。
    ⚠️ **反例 ②**：把本用例里的逐列比对整段删掉 → **装饰器**当场**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn:
        assert claim_next_job(conn, queue="inference", now=NOW) is not None

    # ① 缺凭据
    with db.session(db_path) as conn:
        before = repository.get_job(conn, "job_lease")
    assert before is not None
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(conn, "job_lease", progress=0.5, now=LATER)
    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_lease")
    assert after is not None
    assert_row_untouched(before, after, what="缺凭据的回写")

    # ② 世代不符
    with db.session(db_path) as conn:
        before = repository.get_job(conn, "job_lease")
    assert before is not None
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(conn, "job_lease", progress=0.5, expected_lease_epoch=0, now=LATER)
    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_lease")
    assert after is not None
    assert_row_untouched(before, after, what="世代不符的回写")

    # ③ 窄窗（审计 BF2 的那条路径）：先读到「没被领用」，中途被领取 → 回写仍被拒
    _seed_job(db_path, job_id="job_narrow")
    with db.session(db_path) as conn:
        stale_snapshot = repository.get_job(conn, "job_narrow")
    assert stale_snapshot is not None
    assert int(stale_snapshot["lease_epoch"]) == 0

    with db.session(db_path) as conn:
        assert claim_next_job(conn, queue="inference", now=NOW) is not None
    with db.session(db_path) as conn:
        before = repository.get_job(conn, "job_narrow")
    assert before is not None

    real_get_job = repository.get_job
    calls = {"count": 0}

    def stale_read(conn: object, job_id: str) -> dict[str, object] | None:
        calls["count"] += 1
        row = real_get_job(conn, job_id)  # type: ignore[arg-type]
        if calls["count"] == 1:
            return dict(stale_snapshot)  # type: ignore[arg-type]
        return row  # type: ignore[return-value]

    monkeypatch.setattr(repository, "get_job", stale_read)

    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(conn, "job_narrow", progress=0.7, now=LATER)

    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_narrow")
    assert after is not None
    assert_row_untouched(before, after, what="窄窗里的回写")


def test_the_row_untouched_guard_really_compares_every_column() -> None:
    """**守门自身**的自检（审计 **BG5**）：逐列比对**真的**在比（不是恒真）。

    ⚠️ **为什么要有这条**：守门被削弱（只比一列 / 恒真）→ 必须**当场红**。

    ⚠️ **反例**：把 `assert_row_untouched` 里的 `differing` 改成空列表
    → 本用例**红**。
    """
    before = {"status": "failed", "progress": 0.0, "error": "boom", "updated_at": NOW}
    after = {"status": "failed", "progress": 0.5, "error": "boom", "updated_at": NOW}
    with pytest.raises(AssertionError):
        assert_row_untouched(before, after, what="自检（只差 progress）")

    identical = dict(before)
    assert_row_untouched(before, identical, what="自检（完全相同）")
