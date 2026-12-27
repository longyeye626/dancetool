"""**作业路由**（建 / 列 / 看 / 回写状态与进度 · **stage 机**）。

⚠️ **stage 机是「不许跳级 / 不许回退」**（方案 §5.4「崩溃后要知道从哪继续」）：
跳级 = 假装做完没做的事；回退 = 状态标签与事实不符 → 两者都**拒绝**。

⚠️ **并发下同样成立**（审计 **BA4** · TOCTOU）：并发回写**不许**把 stage 写回旧值
（→ **比较并交换**：`UPDATE … WHERE id = ? AND stage = ?` + 检查受影响行数）。
本文件的两个并发用例用**可复现的读写交错**（不靠运气）→ 顺序错 → **必红**。

⚠️ **「只写调用方明确提供的列」**（审计 **BC1** · P2）：旧写法把**陈旧读值**无条件写回
→ 并发下 `status` 可从 `running` **倒退**到 `queued` → **同一条作业可被两个 worker 重复领取**
（**不报错**）→ 本文件的三条用例分别钉住「未提供不改」「陈旧回写被拒」
「同一条不得被两个 worker 持有」。
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tool_api import Settings, create_app, db, repository
from tool_api.clock import FixedClock
from tool_api.repository import claim_next_job, create_job, recover_stale_jobs, update_job
from tool_api.stages import JobStatusTransitionError, StageTransitionError

#: 固定时间戳（回写只写 `updated_at` → 用它做断言）。
NOW: str = "2026-12-27T12:00:00+00:00"


def _new_job(client: TestClient, queue: str = "inference") -> dict[str, object]:
    """建一条作业。

    :param client: 测试客户端
    :param queue: 队列
    :returns: 作业行
    """
    response = client.post(
        "/api/jobs",
        json={
            "source_kind": "url",
            "source": "https://example.com/clip",
            "queue": queue,
            "title": "样例作业",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_a_new_job_is_queued_on_the_requested_queue(client: TestClient) -> None:
    """**新作业入队**即 `queued` · `imported` · `progress = 0`。"""
    job = _new_job(client, queue="export")
    assert job["queue"] == "export"
    assert job["status"] == "queued"
    assert job["stage"] == "imported"
    assert job["progress"] == 0.0
    assert job["out_dir"] == f"jobs/{job['id']}"


def test_the_job_list_can_be_filtered_by_status_and_queue(client: TestClient) -> None:
    """**列表筛选**（状态 / 队列）—— 实施计划 §6.3 的 `GET /api/jobs?status=&queue=`。"""
    _new_job(client, queue="inference")
    _new_job(client, queue="export")
    inference = client.get("/api/jobs", params={"queue": "inference"}).json()
    assert [job["queue"] for job in inference] == ["inference"]
    queued = client.get("/api/jobs", params={"status": "queued"}).json()
    assert len(queued) == 2
    done = client.get("/api/jobs", params={"status": "done"}).json()
    assert done == []


def test_the_job_progress_can_be_written_back(client: TestClient) -> None:
    """**状态与进度回写**（前端轮询 `/api/jobs` 就能看到推进）。"""
    job = _new_job(client)
    response = client.patch(f"/api/jobs/{job['id']}", json={"stage": "decoded", "progress": 0.2})
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["stage"] == "decoded"
    assert updated["progress"] == 0.2
    assert client.get(f"/api/jobs/{job['id']}").json()["stage"] == "decoded"


def test_the_stage_machine_accepts_the_next_stage(client: TestClient) -> None:
    """**一格一格往前**是允许的（正控制）。"""
    job = _new_job(client)
    for stage in ("decoded", "beats_done", "pose_done"):
        response = client.patch(f"/api/jobs/{job['id']}", json={"stage": stage})
        assert response.status_code == 200, response.text
        assert response.json()["stage"] == stage


def test_the_stage_machine_refuses_to_skip_a_stage(client: TestClient) -> None:
    """**跳级 → 拒绝**（`imported` 直接跳到 `pose_done` 不许）。

    ⚠️ **判据分型**：**拒绝型**（反例 = 跳级的那次调用）。
    """
    job = _new_job(client)
    response = client.patch(f"/api/jobs/{job['id']}", json={"stage": "pose_done"})
    assert response.status_code == 409, response.text
    assert "跳级" in response.json()["detail"]
    assert client.get(f"/api/jobs/{job['id']}").json()["stage"] == "imported"


def test_the_stage_machine_refuses_to_go_back(client: TestClient) -> None:
    """**回退 → 拒绝**（状态标签与事实不符 = 审计 AF3 / Y8 同族）。"""
    job = _new_job(client)
    client.patch(f"/api/jobs/{job['id']}", json={"stage": "decoded"})
    response = client.patch(f"/api/jobs/{job['id']}", json={"stage": "imported"})
    assert response.status_code == 409, response.text
    assert "回退" in response.json()["detail"]
    assert client.get(f"/api/jobs/{job['id']}").json()["stage"] == "decoded"


def test_an_unknown_job_is_reported_as_not_found(client: TestClient) -> None:
    """**不存在的作业 → 404**（不许静默返回空）。"""
    assert client.get("/api/jobs/job_does_not_exist").status_code == 404


def test_a_progress_value_outside_the_range_is_refused(client: TestClient) -> None:
    """**进度越界 → 拒绝**（0 ~ 1 是取值机的一部分）。"""
    job = _new_job(client)
    assert client.patch(f"/api/jobs/{job['id']}", json={"progress": 1.5}).status_code == 422


def _seed_job(db_path: Path, job_id: str = "job_race") -> None:
    """建一条作业（`stage = imported`）。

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


class _PausedReader:
    """把某个线程的「读作业」**卡住** → 制造**可复现**的读写交错（不靠运气）。

    ⚠️ **为什么要它**：并发探针若靠「两个线程同时跑」的运气 → 顺序不定 →
    用例**时而红时而绿** → 等于没有守门。这里让写者**读完就停**，
    由主线程**确定性地**插进另一个写者 → 交错顺序**每次都一样**。
    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """接管 `repository.get_job`（只在目标线程里卡住**第一次**读）。

        :param monkeypatch: pytest 的 monkeypatch 夹具
        """
        self._reached = threading.Event()
        self._release = threading.Event()
        self._target: threading.Thread | None = None
        real_get_job = repository.get_job

        def patched(conn: sqlite3.Connection, job_id: str) -> dict[str, object] | None:
            row = real_get_job(conn, job_id)
            in_target = self._target is not None and threading.current_thread() is self._target
            if in_target and not self._reached.is_set():
                self._reached.set()
                assert self._release.wait(timeout=10), "写者没有被释放（测试卡住了）"
            return row

        monkeypatch.setattr(repository, "get_job", patched)

    def pause(self, thread: threading.Thread) -> None:
        """指定要卡住哪个线程。

        :param thread: 目标线程
        """
        self._target = thread

    def wait_until_read(self) -> None:
        """等目标线程读完那一行。"""
        assert self._reached.wait(timeout=10), "写者没有读到作业行"

    def release(self) -> None:
        """放行目标线程。"""
        self._release.set()


def test_a_stale_write_back_cannot_regress_the_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**并发回写不许把 stage 写回旧值**（审计 **BA4** · TOCTOU）。

    ⚠️ **反例**：把「`stage` 未指定时也把读到的旧 stage 写回去」的旧写法放回来
    → 卡住的写者手里是 `'decoded'` → 它写回时**盖掉**别人刚推进的 `'beats_done'`
    → **stage 回退**（状态标签与事实不符）→ 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)
    with db.session(db_path) as conn:
        update_job(conn, "job_race", stage="decoded", now=NOW)

    reader = _PausedReader(monkeypatch)
    outcome: dict[str, object] = {}

    def writer() -> None:
        connection = db.connect(db_path)
        try:
            outcome["job"] = update_job(connection, "job_race", progress=0.5, now=NOW)
        except Exception as exc:  # 记下来给断言看
            outcome["error"] = exc
        finally:
            connection.close()

    thread = threading.Thread(target=writer)
    reader.pause(thread)
    thread.start()
    reader.wait_until_read()

    # 另一个写者先把 stage 推进一格（卡住的写者手里**还是旧值** `'decoded'`）
    with db.session(db_path) as conn:
        update_job(conn, "job_race", stage="beats_done", now=NOW)

    reader.release()
    thread.join(timeout=30)
    assert not thread.is_alive(), "写者线程没结束"

    with db.session(db_path) as conn:
        final = repository.get_job(conn, "job_race")
    assert final is not None
    assert final["stage"] == "beats_done", "并发回写把 stage 写回了旧值（审计 BA4）"
    assert final["progress"] == 0.5


def test_two_concurrent_stage_writers_leave_exactly_one_winner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**两个写者并发推进同一条作业 → 只有一个成功，另一个被拒**（比较并交换）。

    ⚠️ **反例**：把 UPDATE 的 `AND stage = ?` 去掉 → 第二个写者也「成功」
    → **两个写者都以为自己是赢家** → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    reader = _PausedReader(monkeypatch)
    outcome: dict[str, object] = {}

    def writer() -> None:
        connection = db.connect(db_path)
        try:
            outcome["job"] = update_job(connection, "job_race", stage="decoded", now=NOW)
        except Exception as exc:  # 记下来给断言看
            outcome["error"] = exc
        finally:
            connection.close()

    thread = threading.Thread(target=writer)
    reader.pause(thread)
    thread.start()
    reader.wait_until_read()

    # 另一个连接先推进（它看到的是 `'imported'` → `'decoded'` 合法）
    with db.session(db_path) as conn:
        update_job(conn, "job_race", stage="decoded", now=NOW)

    reader.release()
    thread.join(timeout=30)
    assert not thread.is_alive(), "写者线程没结束"

    assert "error" in outcome, "并发写者竟然也成功了（比较并交换失效 · 审计 BA4）"
    assert isinstance(outcome["error"], StageTransitionError)
    with db.session(db_path) as conn:
        final = repository.get_job(conn, "job_race")
    assert final is not None
    assert final["stage"] == "decoded"


def test_a_write_back_that_omits_a_column_never_changes_it(client: TestClient) -> None:
    """**「未提供」的列不许被改**（审计 **BC1** · P2 · **API 层**）。

    ⚠️ **反例**：把 `update_job` 改回「读-改-写」的整体覆盖（未提供的列写回**陈旧读值**）
    → 这里的 `status` 被写回 `queued`、`error` 被擦成 `None` → 本用例**红**。
    """
    job = _new_job(client)
    client.patch(
        f"/api/jobs/{job['id']}",
        json={
            "status": "running",
            "expected_status": "queued",
            "progress": 0.4,
            "error": "boom",
        },
    )
    response = client.patch(f"/api/jobs/{job['id']}", json={"progress": 0.6})
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["progress"] == 0.6
    assert updated["status"] == "running", "没提供 status 却把它改掉了（审计 BC1）"
    assert updated["error"] == "boom", "没提供 error 却把它擦掉了（审计 BC1）"


def test_the_update_writes_only_the_columns_that_were_provided(tmp_path: Path) -> None:
    """**未提供的列根本不出现在 UPDATE 语句里**（审计 **BC1** · P2 · **库层证据**）。

    ⚠️ **反例**：把 SET 子句改回「三列都写」（`status` / `progress` / `error`）
    → `status` 与 `error` 重新出现在 SQL 里 → 本用例**红**。

    ⚠️ **`progress` 也在这一格**（审计 **BD3** · P3）：审计方实测
    「`progress` 未提供时也把陈旧旧值写回 → **存活**」→ 本用例把**四种组合**都钉住：
    只给 `progress` / 只给 `stage` / 只给 `error` / 一个都不给。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    def _update_sql(**kwargs: object) -> str:
        statements: list[str] = []
        with db.session(db_path) as conn:
            conn.set_trace_callback(statements.append)
            update_job(conn, "job_race", now=NOW, **kwargs)  # type: ignore[arg-type]
        updates = [sql for sql in statements if sql.strip().upper().startswith("UPDATE JOBS")]
        assert len(updates) == 1, f"一次回写应当只发一条 UPDATE：{updates}"
        return updates[0]

    # ① 只给 progress
    sql = _update_sql(progress=0.5)
    assert "status" not in sql, f"未提供 status 却写了 status 列：{sql}"
    assert "error" not in sql, f"未提供 error 却写了 error 列：{sql}"
    assert "stage" not in sql, f"未提供 stage 却写了 stage 列：{sql}"

    # ② 只给 stage → **progress 也不许出现**（审计 BD3）
    sql = _update_sql(stage="decoded")
    assert "progress" not in sql, f"未提供 progress 却写了 progress 列：{sql}"
    assert "status" not in sql, f"未提供 status 却写了 status 列：{sql}"
    assert "error" not in sql, f"未提供 error 却写了 error 列：{sql}"

    # ③ 只给 error
    sql = _update_sql(error="boom")
    assert "progress" not in sql, f"未提供 progress 却写了 progress 列：{sql}"
    assert "status" not in sql, f"未提供 status 却写了 status 列：{sql}"

    # ④ 一个都不给 → 只剩 updated_at
    sql = _update_sql()
    assert "progress" not in sql, f"未提供 progress 却写了 progress 列：{sql}"
    assert "status" not in sql, f"未提供 status 却写了 status 列：{sql}"
    assert "error" not in sql, f"未提供 error 却写了 error 列：{sql}"
    assert "stage" not in sql, f"未提供 stage 却写了 stage 列：{sql}"


def test_every_update_refreshes_the_updated_at_column(tmp_path: Path) -> None:
    """**每一次回写都必须刷新 `updated_at`**（审计 **BD3** · P3）。

    ⚠️ **为什么它是硬约束**：计划 §6.2 的**崩溃恢复**判据就是
    「`status='running'` 且 `updated_at` 超过 5 分钟」→ `updated_at` 不刷新
    → **全部在跑的作业**都被误判为僵死 → **批量重置**。

    ⚠️ **反例**：把 `updated_at` 从 SET 子句里去掉 → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    later = "2026-12-27T13:30:00+00:00"
    statements: list[str] = []
    with db.session(db_path) as conn:
        conn.set_trace_callback(statements.append)
        update_job(conn, "job_race", progress=0.5, now=later)
    updates = [sql for sql in statements if sql.strip().upper().startswith("UPDATE JOBS")]
    assert len(updates) == 1
    assert "updated_at" in updates[0], f"每次回写都必须刷新 updated_at：{updates[0]}"

    with db.session(db_path) as conn:
        final = repository.get_job(conn, "job_race")
    assert final is not None
    assert final["updated_at"] == later, "updated_at 没有刷新成这次写入的时刻"


def test_a_progress_value_outside_the_range_is_refused_by_the_repository(tmp_path: Path) -> None:
    """**`progress` 的取值域 = 0..1**（审计 **BD3** · P3 · 仓储层**当场拒**）。

    ⚠️ **口径**：计划 §6.2「进度写库：progress 0..1」→ 仓储层**当场拒**越界值
    （库里另有 CHECK 兜底 → **双层防御**；这一层把**拒绝的时机**钉住）。

    ⚠️ **反例**：把仓储层的取值域检查去掉 → 本用例**红**（只剩库里的 CHECK → 变成 409）。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn, pytest.raises(ValueError, match="progress"):
        update_job(conn, "job_race", progress=1.5, now=NOW)

    with db.session(db_path) as conn:
        final = repository.get_job(conn, "job_race")
    assert final is not None
    assert final["progress"] == 0.0, "被拒的回写不许留下任何痕迹"


def test_a_job_conflict_is_mapped_to_409() -> None:
    """**`JobConflictError` → HTTP 409**（审计 **BD4** · P3）。

    ⚠️ **为什么要有这条**：并发冲突从 **409** 变成 **500** → 工具前端**无法区分**
    「这条作业被别人改过了，请刷新」与「服务端炸了」→ 用户只看到一句无意义的「服务器错误」
    （**不报错** —— 错的是**语义**）。

    ⚠️ **反例**：把 `app.py` 里 `JobConflictError` 的那条映射删掉 → 本用例**红**。
    """
    from tool_api.app import _http_error

    error = _http_error(repository.JobConflictError("并发冲突：作业 J1 的 status 已被改动"))
    assert error.status_code == 409, "并发冲突必须是 409，不是 500"


def test_a_stale_status_write_back_is_reported_as_a_conflict(client: TestClient) -> None:
    """**陈旧 `status` 回写 → HTTP 409**（审计 **BE1** · P3 · **API 层** · **真并发冲突**）。

    ⚠️ **BE1 的要害**：这一条**必须真的走到 `JobConflictError` 那条映射**
    → 场景 = 「**陈旧基准 + 合法迁移**」：先把作业推到 `running`（合法迁移 `queued → running`），
    再拿**陈旧的** `expected_status='queued'` 回写 `running`（**也合法**：`queued → running`）
    → **穿过**状态机 → 落到**比较并交换** → 落空 → **`JobConflictError`** → **409**。

    ⚠️ **反例 ①（BE1 揭出来的洞）**：把目标状态写成 `'done'` → 迁移 `queued → done` **不合法**
    → 被**状态机先拒**（`JobStatusTransitionError`）→ **走的是另一条映射**
    → 本用例**红**（旧写法**根本没碰到** `JobConflictError` → 删掉那条映射时**它也不红**）。
    ⚠️ **反例 ②**：把 `JobConflictError` 的 409 映射删掉 → 冲突变成 **500** → 本用例**红**。
    ⚠️ **反例 ③**：把 detail 里的「并发冲突」三个字删掉 → 分辨不出是哪一条映射 → 本用例**红**。
    """
    job = _new_job(client)
    first = client.patch(
        f"/api/jobs/{job['id']}",
        json={"status": "running", "expected_status": "queued"},
    )
    assert first.status_code == 200, first.text

    stale = client.patch(
        f"/api/jobs/{job['id']}",
        json={"status": "running", "expected_status": "queued"},
    )
    assert stale.status_code == 409, f"陈旧回写必须是 409，不是 500：{stale.text}"
    assert "并发冲突" in stale.json()["detail"], (
        f"detail 必须点名「并发冲突」（否则分辨不出是哪一条映射）：{stale.text}"
    )
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "running"


def test_a_status_write_back_that_breaks_the_state_machine_is_reported_as_a_conflict(
    client: TestClient,
) -> None:
    """**非法迁移的陈旧回写 → HTTP 409**（审计 **BE1** · P3 · **API 层** · **另一条映射**）。

    ⚠️ **为什么必须留着这一条**：它守的是 **`JobStatusTransitionError` → 409** 那条映射
    （删掉那条映射 → 非法迁移变成 **500** → 本用例**红**）。
    ⚠️ **它与上一条各守一条映射** —— **两条都要在**（审计 **BE1** 的原文：
    「两条断言各守一条映射，缺一不可」）。
    """
    job = _new_job(client)
    first = client.patch(
        f"/api/jobs/{job['id']}",
        json={"status": "running", "expected_status": "queued"},
    )
    assert first.status_code == 200, first.text

    stale = client.patch(
        f"/api/jobs/{job['id']}",
        json={"status": "done", "expected_status": "queued"},
    )
    assert stale.status_code == 409, f"非法迁移必须是 409，不是 500：{stale.text}"
    assert "不许迁移" in stale.json()["detail"], stale.text
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "running"


def test_writing_a_status_without_the_expected_old_value_is_refused_by_the_api(
    client: TestClient,
) -> None:
    """**写 `status` 不带 `expected_status` → 400**（审计 **BD1** · P2 · API 层）。

    ⚠️ **反例**：让 API 层「缺了就用现读值兜底」→ 本用例**红**。
    """
    job = _new_job(client)
    response = client.patch(f"/api/jobs/{job['id']}", json={"status": "running"})
    assert response.status_code == 400, response.text
    assert "expected_status" in response.json()["detail"]
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "queued"


def test_a_stale_status_write_back_from_an_earlier_call_is_refused(tmp_path: Path) -> None:
    """**跨调用间隙**的陈旧 `status` 回写 → 当场被拒**（审计 **BD1** · P2 · **真 CAS**）。

    ⚠️ **这一格是第五十六轮的核心**：旧写法的 WHERE 旧值取自**函数自己那一刻的读**
    → 只挡住「函数内那一瞬」的并发 → **调用方跨调用间隙持有的陈旧值照样被接受**
    → `status` 从 `running` **倒退**到 `queued` → **同一条作业被两个 worker 同时持有**。

    ⚠️ **本用例是「跨调用」的**（**不是**「构造出来让守卫触发」的同函数内自检）：
    ① 调用方**读到** `status = 'queued'`（这一读发生在**另一次调用**里）
    → ② **另一个调用**把 `status` 改成 `'running'`
    → ③ 调用方**拿那个陈旧旧值回写** → **必须被拒**，且**库里不许被覆盖**。

    ⚠️ **反例 ①**：把比较基准改回「函数现读值」（`current["status"]`）
    → WHERE 变成 `status = 'running'` → 陈旧回写**成功** → 本用例**红**。
    ⚠️ **反例 ②**：去掉 `expected_status` 的校验（拿现读值兜底）→ 同上 → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    # ① 调用方读到旧值（**另一次调用**里的读）
    with db.session(db_path) as conn:
        observed = repository.get_job(conn, "job_race")
    assert observed is not None
    assert observed["status"] == "queued"

    # ② 另一个调用把 status 推进到 'running'
    with db.session(db_path) as conn:
        update_job(conn, "job_race", status="running", expected_status="queued", now=NOW)

    # ③ 调用方拿**陈旧旧值**回写 → 必须被拒
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(conn, "job_race", status="running", expected_status="queued", now=NOW)

    with db.session(db_path) as conn:
        final = repository.get_job(conn, "job_race")
    assert final is not None
    assert final["status"] == "running", "陈旧回写覆盖了别人的推进成果（审计 BD1）"


def test_a_cancelled_job_can_never_be_overwritten_by_a_later_write_back(
    tmp_path: Path,
) -> None:
    """**取消不许被静默改成 `done`**（审计 **BD1** · P2）。

    ⚠️ **两格都要守**：
    ① **陈旧前提**：worker 拿着取消**之前**读到的 `status` 回写 `done` → **被拒**；
    ② **终态语义**：即使 worker 重新读到了 `canceled`，`canceled → done` 也**不合法** → **被拒**。
    （第 ② 格靠**单调状态机**；第 ① 格靠**比较并交换**。）

    ⚠️ **反例 ①**：把比较基准改回「函数现读值」→ 第 ① 格被吞 → 本用例**红**。
    ⚠️ **反例 ②**：把 `canceled` 从终态里放出来（允许 `canceled → done`）→ 第 ② 格被吞 → **红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn:
        update_job(conn, "job_race", status="running", expected_status="queued", now=NOW)
        # 取消（计划 §6.2「取消：写 status='canceled'」）
        update_job(conn, "job_race", status="canceled", expected_status="running", now=NOW)

    # ① worker 拿着**取消之前**读到的旧值回写 'done' → 必须被拒
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(conn, "job_race", status="done", expected_status="running", now=NOW)

    # ② worker 重新读到了 'canceled' → 'canceled → done' 仍然**不合法** → 必须被拒
    with db.session(db_path) as conn, pytest.raises(JobStatusTransitionError):
        update_job(conn, "job_race", status="done", expected_status="canceled", now=NOW)

    with db.session(db_path) as conn:
        final = repository.get_job(conn, "job_race")
    assert final is not None
    assert final["status"] == "canceled", "取消被静默覆盖了（审计 BD1）"


def test_the_same_job_is_never_handed_to_a_second_worker(tmp_path: Path) -> None:
    """**同一条作业不得被两个 worker 同时持有**（审计 **BD1** · P2 · **结果级**）。

    ⚠️ **触发链**（审计方实测的那条）：A 领取作业（`queued → running`）
    → 另一个写者**拿陈旧的 `queued` 回写**（旧写法被接受）→ `status` **倒退**
    → `claim_next_job` **又把同一条交给第二个 worker** → **两个 worker 同时处理同一条作业**。

    ⚠️ **反例**：把比较基准改回「函数现读值」（或去掉期望旧值校验）→ 陈旧回写**被接受**
    → 本用例**红**（第二次领取**拿到了同一条**）。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    # 另一个写者**先**读到旧值（'queued'）
    with db.session(db_path) as conn:
        observed = repository.get_job(conn, "job_race")
    assert observed is not None
    assert observed["status"] == "queued"

    # A 领取这条作业（'queued' → 'running'）
    with db.session(db_path) as conn:
        claimed = claim_next_job(conn, queue="inference", now=NOW)
    assert claimed is not None
    assert claimed["status"] == "running"

    # 陈旧写者拿**旧值**回写 → 必须被拒
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(conn, "job_race", status="queued", expected_status="queued", now=NOW)

    with db.session(db_path) as conn:
        final = repository.get_job(conn, "job_race")
        again = claim_next_job(conn, queue="inference", now=NOW)
    assert final is not None
    assert final["status"] == "running", "status 从 running 倒退到了 queued（审计 BD1）"
    assert again is None, "同一条作业又被领了一次（两个 worker 同时持有它 · 审计 BD1）"


def test_writing_a_status_without_the_expected_old_value_is_refused(tmp_path: Path) -> None:
    """**写 `status` 必须带上调用方读到的旧值**（审计 **BD1** · P2 · **拒绝型**）。

    ⚠️ **为什么必须「缺了就拒」**：若缺了就用**函数现读值**兜底 → 那就是**窄窗 CAS**
    → 跨调用间隙的陈旧回写**照样被接受** → 回到第五十六轮的病灶。

    ⚠️ **反例**：把「缺 `expected_status` 就拒」改成「用现读值兜底」→ 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn, pytest.raises(ValueError, match="expected_status"):
        update_job(conn, "job_race", status="running", now=NOW)

    with db.session(db_path) as conn:
        final = repository.get_job(conn, "job_race")
    assert final is not None
    assert final["status"] == "queued", "被拒的回写不许留下任何痕迹"


def test_only_the_crash_recovery_may_send_a_running_job_back_to_queued(tmp_path: Path) -> None:
    """**`running → queued` 只许走显式的崩溃恢复入口**（审计 **BD1** · P2）。

    ⚠️ **为什么不能「一律不许倒退」**：计划 §6.2 的**崩溃恢复**合法地要退回 `queued`
    （保留 `stage`，从该 stage 续跑）→ 所以把它**显式化成独立入口**
    （`repository.recover_stale_jobs`）→ 普通回写**永远不许**走这条路。

    ⚠️ **反例**：把 `running → queued` 放进合法迁移表 → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    with db.session(db_path) as conn:
        update_job(conn, "job_race", status="running", expected_status="queued", now=NOW)

    # 普通回写：'running → queued' → 必须被拒
    with db.session(db_path) as conn, pytest.raises(JobStatusTransitionError):
        update_job(conn, "job_race", status="queued", expected_status="running", now=NOW)

    # 崩溃恢复入口：僵死的 'running'（updated_at 早于判据）→ 重置为 'queued'
    with db.session(db_path) as conn:
        recovered = recover_stale_jobs(
            conn, queue="inference", stale_before="2026-12-27T12:05:00+00:00", now=NOW
        )
        final = repository.get_job(conn, "job_race")
    assert recovered == ["job_race"]
    assert final is not None
    assert final["status"] == "queued"
    assert final["stage"] == "imported", "崩溃恢复要保留 stage（从该 stage 续跑 · 计划 §6.2）"


def test_two_concurrent_status_writers_leave_exactly_one_winner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**两个写者并发改同一条作业的 `status` → 只有一个成功**（真并发那一瞬）。

    ⚠️ **反例**：把 `status` 的 WHERE 条件（`AND status = ?`）去掉 → 两个都「成功」
    → **两个 worker 都以为自己是赢家** → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    reader = _PausedReader(monkeypatch)
    outcome: dict[str, object] = {}

    def writer() -> None:
        connection = db.connect(db_path)
        try:
            outcome["job"] = update_job(
                connection, "job_race", status="running", expected_status="queued", now=NOW
            )
        except Exception as exc:  # 记下来给断言看
            outcome["error"] = exc
        finally:
            connection.close()

    thread = threading.Thread(target=writer)
    reader.pause(thread)
    thread.start()
    reader.wait_until_read()

    # 另一个连接先写（它看到的是 'queued' → 'running' 合法）
    with db.session(db_path) as conn:
        update_job(conn, "job_race", status="running", expected_status="queued", now=NOW)

    reader.release()
    thread.join(timeout=30)
    assert not thread.is_alive(), "写者线程没结束"

    assert "error" in outcome, "并发写者竟然也成功了（比较并交换失效 · 审计 BD1）"
    assert isinstance(outcome["error"], repository.JobConflictError)
    with db.session(db_path) as conn:
        final = repository.get_job(conn, "job_race")
    assert final is not None
    assert final["status"] == "running"


def test_a_job_held_by_one_worker_can_never_be_held_by_another(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**同一条作业不得被两个 worker 同时持有**（审计 **BC1** · P2）。

    ⚠️ **触发条件**：A 把作业置为 `running`（领取）；B（另一个 worker 的回写 / 前端轮询）
    **只提供 `progress`** → 旧写法把 B **读到旧值**的 `status`（`queued`）写回
    → `status` 从 `running` **倒退**到 `queued` → `claim_next_job` **又**领到这条作业
    → **两个 worker 同时处理同一条作业**（**不报错**）。

    ⚠️ **反例**：把 `update_job` 改回「读-改-写」的整体覆盖 → 本用例**红**。

    ⚠️ **审计 BF1 之后语义收紧**（2026-12-28）：作业**已被领用**时，
    **任何写 `jobs` 行的路径**（含只写 `progress`）**都要凭据**
    → B 那次「只提供 `progress`」的回写**当场被拒**（**409** 语义的 `JobConflictError`）
    → 比「status 倒退」**更早**一步就把这条作业挡住。
    → 本用例因此断言「**写被拒**」+「**没被领第二次**」+「**status 没倒退**」。
    ⚠️ **它守哪一条 / 不守哪一条**（审计 **BG6** 的留痕要求 · 2026-12-28）：
    · **它守**：「已被领用的作业上，不带凭据的写**当场被拒**」
      （审计 **BF1**）+「同一条作业**没被领第二次**」；
    · **它不守**：「**读-改-写**不会互相覆盖」→ 那是**同文件**里
      `test_a_concurrent_read_modify_write_never_overwrites_the_other_writer`
      的职责（审计 **BG6** · **独立守门** · 只跑那一条也能拦住该回归）。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    reader = _PausedReader(monkeypatch)
    outcome: dict[str, object] = {}

    def writer() -> None:
        connection = db.connect(db_path)
        try:
            outcome["job"] = update_job(connection, "job_race", progress=0.5, now=NOW)
        except Exception as exc:  # 记下来给断言看
            outcome["error"] = exc
        finally:
            connection.close()

    thread = threading.Thread(target=writer)
    reader.pause(thread)
    thread.start()
    reader.wait_until_read()

    # A 领取这条作业（`queued` → `running`）—— 卡住的写者手里**还是** 'queued'
    with db.session(db_path) as conn:
        claimed = claim_next_job(conn, queue="inference", now=NOW)
    assert claimed is not None
    assert claimed["status"] == "running"

    reader.release()
    thread.join(timeout=30)
    assert not thread.is_alive(), "写者线程没结束"
    # ⚠️ **审计 BF1**：作业**已被领用** → 「只提供 progress」的回写**必须被拒**
    #   （凭据要求覆盖**任何写 jobs 行的路径** → 不许 `progress` / `error` 裸奔）。
    assert "error" in outcome, "已被领用的作业被无凭据地改了（审计 BF1）"
    assert isinstance(outcome["error"], repository.JobConflictError)

    with db.session(db_path) as conn:
        final = repository.get_job(conn, "job_race")
        again = claim_next_job(conn, queue="inference", now=NOW)
    assert final is not None
    assert final["status"] == "running", "status 从 running 倒退到了 queued（审计 BC1）"
    assert float(final["progress"]) == 0.0, "无凭据的写者改动了别人的进度（审计 BF1）"
    assert again is None, "同一条作业又被领了一次（两个 worker 同时持有它）"


def test_a_concurrent_read_modify_write_never_overwrites_the_other_writer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**并发的读-改-写不许互相覆盖**（审计 **BG6** · P3 · **独立守门**）。

    ⚠️ **为什么要有这条**（审计 **BG6** 的落点）：上一轮那条并发用例
    （`test_a_job_held_by_one_worker_can_never_be_held_by_another`）**被改写过**
    → 它的中间断言从「写被接受」改成「写被拒」→ 它**不再守「读-改-写」这个回归**
    （那个职责被**悄悄挪走**了 · 用例名却没变）→ 所以这里**恢复一条独立守门**：
    **只跑这一条**时也能拦住该回归。

    ⚠️ **它守哪一条**：**并发下两个写者不会互相覆盖**（一个写者**只写它明确提供的列**）
    + **同一条作业不会被两个 worker 同时持有**。
    ⚠️ **它不守哪一条**：「已被领用的作业上不带凭据的写被拒」→ 那是 `test_job_lease.py`
    里那几条的职责（审计 **BF1**）；本条**不依赖**它们 → **独立**。

    ⚠️ **反例 ①**：把 `update_job` 改回「读-改-写」的整体覆盖（未提供的列写回**陈旧读值**）
    → 写者 B 把陈旧的 `status='queued'` 写回 → 另一个写者的推进成果被**覆盖**
    → 本用例**红**。
    ⚠️ **反例 ②**：把 WHERE 里的 `lease_epoch = ?` 条件去掉 → 本用例**红**（第二段）。
    ⚠️ **反例 ③**：把「已被领用了吗」的判定挪回**函数现读值**（窄窗 CAS）→ 本用例**红**（第二段）。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    # ── 第一段：两个写者并发推进**同一条**作业 ──────────────────────────────
    reader = _PausedReader(monkeypatch)
    outcome: dict[str, object] = {}

    def writer() -> None:
        connection = db.connect(db_path)
        try:
            outcome["job"] = update_job(connection, "job_race", progress=0.5, now=NOW)
        except Exception as exc:  # 记下来给断言看
            outcome["error"] = exc
        finally:
            connection.close()

    thread = threading.Thread(target=writer)
    reader.pause(thread)
    thread.start()
    reader.wait_until_read()

    # 另一个写者：它**明确提供**了 status / progress / error 三列 → 推进这条作业
    with db.session(db_path) as conn:
        update_job(
            conn,
            "job_race",
            status="running",
            expected_status="queued",
            progress=0.4,
            error="boom",
            now=NOW,
        )

    reader.release()
    thread.join(timeout=30)
    assert not thread.is_alive(), "写者线程没结束"
    assert "error" not in outcome, (
        f"这一段作业**从未被领用** → 并发写者不该被拒：{outcome.get('error')}"
    )

    with db.session(db_path) as conn:
        final = repository.get_job(conn, "job_race")
        again = claim_next_job(conn, queue="inference", now=NOW)
    assert final is not None
    assert final["status"] == "running", (
        "并发写者把另一个写者的 status 覆盖回旧值了（读-改-写回归 · 审计 BG6）"
    )
    assert final["error"] == "boom", "并发写者把另一个写者的 error 擦掉了（审计 BG6）"
    assert float(final["progress"]) == 0.5, "并发写者自己写的 progress 应当写进去（审计 BG6）"
    assert again is None, "同一条作业又被领了一次（两个 worker 同时持有它 · 审计 BG6）"

    # ── 第二段：窄窗 —— 「已被领用了吗」必须由**写的那一刻**判 ────────────────
    _seed_job(db_path, job_id="job_narrow")
    with db.session(db_path) as conn:
        stale_snapshot = repository.get_job(conn, "job_narrow")
    assert stale_snapshot is not None
    assert int(stale_snapshot["lease_epoch"]) == 0

    # 中途被另一个 worker 领取（世代 +1）
    with db.session(db_path) as conn:
        assert claim_next_job(conn, queue="inference", now=NOW) is not None

    # 让回写的**第一次读**拿到那份陈旧快照（复现窄窗）
    real_get_job = repository.get_job
    calls = {"count": 0}

    def stale_read(conn: object, job_id: str) -> dict[str, object] | None:
        calls["count"] += 1
        row = real_get_job(conn, job_id)  # type: ignore[arg-type]
        if calls["count"] == 1:
            return dict(stale_snapshot)  # type: ignore[arg-type]
        return row  # type: ignore[return-value]

    monkeypatch.setattr(repository, "get_job", stale_read)

    # 拿着陈旧前提的回写 → **必须被拒**（判定发生在写的那一刻）
    with db.session(db_path) as conn, pytest.raises(repository.JobConflictError):
        update_job(conn, "job_narrow", progress=0.7, now="2026-12-27T13:30:00+00:00")

    with db.session(db_path) as conn:
        narrow_after = repository.get_job(conn, "job_narrow")
    assert narrow_after is not None
    assert int(narrow_after["lease_epoch"]) == 1
    assert float(narrow_after["progress"]) == 0.0, "窄窗里的陈旧回写被接受了（审计 BG6 / BF2）"
    assert narrow_after["status"] == "running", "窄窗里的陈旧回写被接受了（审计 BG6 / BF2）"


def test_a_restart_in_the_same_second_does_not_collide(
    settings: Settings, fixed_moment: datetime
) -> None:
    """**重启后同一秒建作业不撞**（审计 **BA3** · P3）。

    ⚠️ **反例**：把 id 的尾段改回**进程内自增计数器** → 「重启」后同秒建作业
    → **同一个 id** → 主键冲突 → HTTP 500 → 本用例**红**。
    """
    payload = {
        "source_kind": "url",
        "source": "https://example.com/clip",
        "queue": "inference",
    }
    first = TestClient(create_app(settings, clock=FixedClock(fixed_moment)))
    second = TestClient(create_app(settings, clock=FixedClock(fixed_moment)))
    first_response = first.post("/api/jobs", json=payload)
    second_response = second.post("/api/jobs", json=payload)
    assert first_response.status_code == 201, first_response.text
    assert second_response.status_code == 201, second_response.text
    assert first_response.json()["id"] != second_response.json()["id"]


def test_many_jobs_created_in_the_same_second_get_unique_ids(client: TestClient) -> None:
    """**同一秒建很多作业 → id 互不相同**（审计 **BA3**）。"""
    payload = {
        "source_kind": "url",
        "source": "https://example.com/clip",
        "queue": "inference",
    }
    ids = {client.post("/api/jobs", json=payload).json()["id"] for _ in range(20)}
    assert len(ids) == 20, "同秒建的作业 id 撞了"


def test_a_duplicate_key_is_reported_as_a_conflict() -> None:
    """**同类冲突要有语义**（审计 **BA3**）：`sqlite3.IntegrityError` → **409**（**不是** 500）。

    ⚠️ **反例**：把这条映射删掉 → 主键冲突变成 **500** → 调用方拿不到任何可操作信息。
    """
    from tool_api.app import _http_error

    error = _http_error(sqlite3.IntegrityError("UNIQUE constraint failed: jobs.id"))
    assert error.status_code == 409, "同类冲突必须是 409，不是 500"


def test_the_error_field_can_be_cleared_explicitly(client: TestClient) -> None:
    """**`error` 能被显式清空**（审计 **BA5** · P3）。

    ⚠️ **反例**：把「未提供」与「显式 null」混为一谈 → `{"error": null}` **清不掉**
    → 重试成功后作业仍然显示「失败：boom」→ **状态标签与事实不符** → 本用例**红**。
    """
    job = _new_job(client)
    client.patch(
        f"/api/jobs/{job['id']}",
        json={"status": "failed", "expected_status": "queued", "error": "boom"},
    )
    assert client.get(f"/api/jobs/{job['id']}").json()["error"] == "boom"

    cleared = client.patch(f"/api/jobs/{job['id']}", json={"error": None})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["error"] is None

    # **没写 `error`** → 不许动它（未提供 ≠ 显式 null）
    client.patch(f"/api/jobs/{job['id']}", json={"error": "boom"})
    client.patch(f"/api/jobs/{job['id']}", json={"progress": 0.5})
    assert client.get(f"/api/jobs/{job['id']}").json()["error"] == "boom"
