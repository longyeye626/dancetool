"""**人工清错**（**显式入口** · 审计 **BG1** · P3）。

**BG1 的要害**：第五十八轮 **BF1** 之后，「**已被领用**」的作业上
**任何写 `jobs` 行的路径**都要带「本次领用的凭据」（`expected_lease_epoch`）
→ **人工**（工具前端的使用者）**拿不出凭据** → 「人工清错」这条需求**无路可走**
→ 「失败原因擦不掉」被**堵死**。

→ 本文件守**那条可执行路径**：**显式入口** `repository.clear_job_error`
+ 独立端点 `POST /api/jobs/{id}/clear-error`（与「重试」**同款**）。

⚠️ **三道防线**（照 `requeue_job` 的口径来）：
① `expected_status` CAS（比较基准 = **调用方读到的旧值**）→ 陈旧 → **409**；
② **只许从 `failed` 出发** → 别的状态 → **422**；
③ **递增 `lease_epoch`** → 陈旧持有者的凭据**立刻作废**。

⚠️ **它不改 `status`** → **不碰状态机** → **终态出边保持为空**
→ **不是**「第二个绕过状态机的入口」。
"""

from __future__ import annotations

from pathlib import Path
from typing import get_args

import pytest
from fastapi.testclient import TestClient
from tool_api import db, repository
from tool_api.models import JobClearErrorRequest
from tool_api.repository import claim_next_job, clear_job_error, create_job, update_job
from tool_api.stages import CLEAR_ERROR_SOURCES, JOB_STATUSES

#: 固定时间戳。
NOW: str = "2026-12-27T12:00:00+00:00"
#: 稍晚的时刻。
LATER: str = "2026-12-27T12:10:00+00:00"

#: **「人工清错」的起点白名单**（**实施方定的口径** · 审计 **BG1** · P3）。
#:
#: ⚠️ **为什么写在测试里**：守门要**对集合本身守**（审计 **BI7**）
#: → 「白名单该是什么」是一条**独立的口径** → 不能从被测代码里**现取**
#: （现取 = 恒真断言 = 守门收窄）。
EXPECTED_CLEAR_ERROR_SOURCES: tuple[str, ...] = ("failed",)


def _parametrized_refused_states() -> tuple[str, ...]:
    """取出「非失败态被拒」那条用例的**参数集**（审计 **BI7**）。

    ⚠️ **为什么用「标记自省」而不是「收集结果」**（照 **BG2** 的做法）：收集结果依赖
    pytest 的收集与筛选（只跑一条时**收集不到** → **假红**）→ 标记是**函数自身**的属性
    → 与「跑哪几条」无关 → **只跑这一条**也能判红。

    :returns: 参数集（被拒的状态名）
    """
    marks = [
        mark
        for mark in test_clearing_the_error_from_a_state_that_is_not_a_failure_is_refused.pytestmark
        if mark.name == "parametrize"
    ]
    assert marks, "非失败态被拒的用例必须带 parametrize 标记（审计 BI7）"
    values = marks[0].args[1]
    assert isinstance(values, list | tuple), "parametrize 的参数集必须是序列"
    return tuple(str(value) for value in values)


def _seed_job(db_path: Path, job_id: str = "job_clear") -> None:
    """建一条作业（`stage = imported` · `lease_epoch = 0`）。

    :param db_path: 库文件
    :param job_id: 作业 id
    """
    with db.session(db_path) as conn:
        create_job(
            conn,
            job_id=job_id,
            title="样例",
            source_kind="url",
            source="https://example.com/clip",
            queue="inference",
            out_dir=f"jobs/{job_id}",
            now=NOW,
        )


def _failed_job(db_path: Path, job_id: str = "job_clear") -> None:
    """造一条**失败**的作业（`status='failed'` · `error='boom'` · 世代 = 1）。

    :param db_path: 库文件
    :param job_id: 作业 id
    """
    with db.session(db_path) as conn:
        assert claim_next_job(conn, queue="inference", now=NOW) is not None
        update_job(
            conn,
            job_id,
            status="failed",
            expected_status="running",
            expected_lease_epoch=1,
            error="boom",
            now=NOW,
        )


def _api_job(client: TestClient) -> dict[str, object]:
    """在 API 层建一条作业。

    :param client: 测试客户端
    :returns: 作业行
    """
    response = client.post(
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


def test_clearing_the_error_of_a_failed_job_keeps_the_status_and_bumps_the_generation(
    tmp_path: Path,
) -> None:
    """**人工清错**：清空 `error` · **`status` 不变** · **世代递增**（审计 **BG1** · P3）。

    ⚠️ **为什么 `status` 不许变**：作业**确实**失败了 → 状态标签**必须**与事实相符；
    清错擦的是**失败原因**，不是「假装它没失败」→ 想让它重跑走**另一个**显式入口
    （`requeue_job` · 审计 **BE3**）→ **不改 `status` = 不碰状态机 = 终态出边保持为空**。

    ⚠️ **反例 ①**：把 `clear_job_error` 里的 `status = 'queued'` 加回去
    → 本用例**红**（清错变成了第二个绕过状态机的入口）。
    ⚠️ **反例 ②**：去掉 `lease_epoch = lease_epoch + 1` → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)
    _failed_job(db_path)

    with db.session(db_path) as conn:
        cleared = clear_job_error(conn, "job_clear", expected_status="failed", now=LATER)
    assert cleared["error"] is None, "人工清错必须真的清空失败原因（审计 BG1）"
    assert cleared["status"] == "failed", "人工清错不许改 status（它不碰状态机）"
    assert cleared["stage"] == "imported", "人工清错不许动 stage"
    assert float(cleared["progress"]) == 0.0, "人工清错不许动 progress"
    assert int(cleared["lease_epoch"]) == 2, (
        "人工清错必须递增世代（陈旧持有者的凭据立刻作废 · 审计 BG1）"
    )
    assert cleared["updated_at"] == LATER, "人工清错必须刷新 updated_at"


@pytest.mark.parametrize(
    "expected_status",
    [status for status in JOB_STATUSES if status not in EXPECTED_CLEAR_ERROR_SOURCES],
)
def test_clearing_the_error_from_a_state_that_is_not_a_failure_is_refused(
    tmp_path: Path,
    expected_status: str,
) -> None:
    """**人工清错只许从 `failed` 出发**（拒绝型 · 审计 **BG1** / **BI7** · P3）。

    ⚠️ **为什么逐个状态来**（审计 **BI7** 的要害）：旧写法**只**抽了 `queued` 一个
    代表 → 把白名单**放宽**（例如加上 `done`）→ **全仓仍全绿** → 那条防线**没有反例**
    → 将来谁把它改宽了**没有任何守门会红**。

    ⚠️ **参数集 = 「取值机里除白名单以外的全部状态」**（**照 BG2「对集合本身守」的做法**）
    → **少一个状态没查** → 下面那条「参数集恰好覆盖」的断言**红**。

    ⚠️ **反例**：把 `CLEAR_ERROR_SOURCES` 放宽到含 `done` / `canceled` / `queued`
    → 「清错」变成一个**通用改作业**的后门 → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn:
        before = repository.get_job(conn, "job_clear")
    assert before is not None

    with db.session(db_path) as conn, pytest.raises(ValueError, match="failed"):
        clear_job_error(conn, "job_clear", expected_status=expected_status, now=LATER)

    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_clear")
    assert after is not None
    assert after["error"] is None
    assert after["status"] == "queued"


def test_the_clear_error_source_whitelist_is_exactly_the_failed_state() -> None:
    """**「人工清错」的起点白名单**必须**恰好**是 `failed`（审计 **BI7** · P3）。

    ⚠️ **为什么要「对集合本身守」**：只断言「`queued` 被拒」→ 白名单**放宽**没人管
    → 「清错」能作用在**非失败**的作业上 → 它会**擦掉失败原因**并**递增租约世代**
    → 正在跑的作业的持有者**下一次回写被拒** → 作业**假失败**（**界面与事实不符**）。

    ⚠️ **三道断言**：
    ① **白名单本身** = `("failed",)`（**不多不少**）；
    ② **拒绝型用例的参数集**恰好覆盖「取值机里除白名单以外的全部状态」（**少一个就红**）；
    ③ **API 层的取值**（`Literal`）与**库层的白名单**一致（**两处不许各写一份**）。

    ⚠️ **反例（审计方的 RG3）**：把 `CLEAR_ERROR_SOURCES` 放宽到含 `done`
    → ① **红**（白名单变了）→ ② **红**（`done` 现在不再被拒）。
    """
    assert CLEAR_ERROR_SOURCES == EXPECTED_CLEAR_ERROR_SOURCES, (
        "「人工清错」的起点白名单必须恰好是 ('failed',)（不多不少 · 审计 BI7）"
        f"，实际是 {CLEAR_ERROR_SOURCES}"
    )

    parametrized = _parametrized_refused_states()
    assert set(parametrized) == set(JOB_STATUSES) - set(EXPECTED_CLEAR_ERROR_SOURCES), (
        "拒绝型用例必须逐个覆盖取值机里除白名单以外的全部状态（少一个就红 · 审计 BI7）"
        f"，实际参数集 = {parametrized}"
    )

    allowed = get_args(JobClearErrorRequest.model_fields["expected_status"].annotation)
    assert set(allowed) == set(CLEAR_ERROR_SOURCES), (
        "API 层的取值与库层的白名单必须一致（两处不许各写一份 · 审计 BI7）"
        f"，API = {allowed} / 库层 = {CLEAR_ERROR_SOURCES}"
    )


def test_clearing_the_error_with_a_stale_expected_status_is_refused(tmp_path: Path) -> None:
    """**人工清错的比较基准 = 调用方读到的旧值** → 不匹配 → **当场拒**（审计 **BG1**）。

    ⚠️ **反例**：把 WHERE 里的 `AND status = ?` 去掉 → 「谁都能清别人的作业」
    → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    # 调用方以为它已经失败了，但它其实还在队列里 → CAS 落空 → 当场拒
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        clear_job_error(conn, "job_clear", expected_status="failed", now=LATER)

    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_clear")
    assert after is not None
    assert after["status"] == "queued", "被拒的清错不许改状态"
    assert int(after["lease_epoch"]) == 0, "被拒的清错不许递增世代"


def test_clearing_the_error_invalidates_the_stale_holder_credential(tmp_path: Path) -> None:
    """**人工清错递增世代** → 陈旧持有者的回写**当场被拒**（审计 **BG1** · P3）。

    ⚠️ **为什么这是承重的**：清错的窗口里，陈旧的持有者若还能回写
    → 它会把 `error` 又写回去 → **人工清错白做**（**不报错**）。

    ⚠️ **反例**：去掉 `lease_epoch = lease_epoch + 1` → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)
    _failed_job(db_path)

    with db.session(db_path) as conn:
        cleared = clear_job_error(conn, "job_clear", expected_status="failed", now=LATER)
    assert int(cleared["lease_epoch"]) == 2

    # 陈旧持有者（世代 = 1）回写 → 必须被拒
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(
            conn,
            "job_clear",
            progress=0.9,
            expected_lease_epoch=1,
            now=LATER,
        )

    with db.session(db_path) as conn:
        after = repository.get_job(conn, "job_clear")
    assert after is not None
    assert float(after["progress"]) == 0.0, "陈旧持有者把进度写回去了（审计 BG1）"
    assert after["error"] is None, "陈旧持有者把失败原因写回来了（审计 BG1）"


def test_the_clear_error_endpoint_clears_the_failure_reason(client: TestClient) -> None:
    """**`POST /api/jobs/{id}/clear-error`** 真的清掉失败原因（审计 **BG1** · API 层）。

    ⚠️ **反例**：把端点里的 `clear_job_error` 换成普通回写 → 已被领用的作业
    → **409** → 本用例**红**（那条路**走不通**）。
    """
    job = _api_job(client)
    job_id = str(job["id"])

    failed = client.patch(
        f"/api/jobs/{job_id}",
        json={"status": "failed", "expected_status": "queued", "error": "boom"},
    )
    assert failed.status_code == 200, failed.text

    cleared = client.post(
        f"/api/jobs/{job_id}/clear-error",
        json={"expected_status": "failed"},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["error"] is None, "人工清错必须真的清空失败原因"
    assert cleared.json()["status"] == "failed", "人工清错不许改 status"


def test_the_clear_error_endpoint_refuses_a_stale_expected_status(client: TestClient) -> None:
    """**清错端点的比较基准 = 调用方读到的旧值** → 不匹配 **409**（审计 **BG1**）。

    ⚠️ **反例**：把端点里的 `expected_status` 传给仓储层时丢掉 → CAS 落空
    → 要么误清、要么误拒 → 本用例**红**。
    """
    job = _api_job(client)
    job_id = str(job["id"])

    # 作业还在 `queued` → 调用方却以为它已经失败 → CAS 落空 → **409**
    stale = client.post(
        f"/api/jobs/{job_id}/clear-error",
        json={"expected_status": "failed"},
    )
    assert stale.status_code == 409, stale.text
    assert client.get(f"/api/jobs/{job_id}").json()["status"] == "queued"


def test_the_clear_error_endpoint_refuses_a_state_that_is_not_a_failure(client: TestClient) -> None:
    """**清错端点只许从失败态出发** → 别的状态 **422**（拒绝型 · 审计 **BG1**）。"""
    job = _api_job(client)
    job_id = str(job["id"])

    refused = client.post(
        f"/api/jobs/{job_id}/clear-error",
        json={"expected_status": "done"},
    )
    assert refused.status_code == 422, refused.text
