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
from tool_api.repository import claim_next_job, create_job, update_job
from tool_api.stages import StageTransitionError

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
        json={"status": "running", "progress": 0.4, "error": "boom"},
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
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)
    statements: list[str] = []
    with db.session(db_path) as conn:
        conn.set_trace_callback(statements.append)
        update_job(conn, "job_race", progress=0.5, now=NOW)
    updates = [sql for sql in statements if sql.strip().upper().startswith("UPDATE JOBS")]
    assert len(updates) == 1, f"一次回写应当只发一条 UPDATE：{updates}"
    sql = updates[0]
    assert "status" not in sql, f"未提供 status 却写了 status 列：{sql}"
    assert "error" not in sql, f"未提供 error 却写了 error 列：{sql}"
    assert "stage" not in sql, f"未提供 stage 却写了 stage 列：{sql}"


def test_a_stale_status_write_back_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**拿陈旧 `status` 回写 → 当场被拒**（审计 **BC1** · P2 · **比较并交换**）。

    ⚠️ **反例**：把 `status` 的 WHERE 条件（`AND status = ?`）去掉 → 陈旧回写**成功**
    → `running` 被写回 `queued` → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed_job(db_path)

    reader = _PausedReader(monkeypatch)
    outcome: dict[str, object] = {}

    def writer() -> None:
        connection = db.connect(db_path)
        try:
            outcome["job"] = update_job(connection, "job_race", status="queued", now=NOW)
        except Exception as exc:  # 记下来给断言看
            outcome["error"] = exc
        finally:
            connection.close()

    thread = threading.Thread(target=writer)
    reader.pause(thread)
    thread.start()
    reader.wait_until_read()

    # 另一个写者把 status 改成 'running'（卡住的写者手里**还是旧值** 'queued'）
    with db.session(db_path) as conn:
        update_job(conn, "job_race", status="running", now=NOW)

    reader.release()
    thread.join(timeout=30)
    assert not thread.is_alive(), "写者线程没结束"

    assert "error" in outcome, "陈旧 status 回写竟然成功了（比较并交换失效 · 审计 BC1）"
    assert isinstance(outcome["error"], repository.JobConflictError)
    with db.session(db_path) as conn:
        final = repository.get_job(conn, "job_race")
    assert final is not None
    assert final["status"] == "running", "status 被写回了旧值（审计 BC1）"


def test_a_job_held_by_one_worker_can_never_be_held_by_another(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**同一条作业不得被两个 worker 同时持有**（审计 **BC1** · P2）。

    ⚠️ **触发条件**：A 把作业置为 `running`（领取）；B（另一个 worker 的回写 / 前端轮询）
    **只提供 `progress`** → 旧写法把 B **读到旧值**的 `status`（`queued`）写回
    → `status` 从 `running` **倒退**到 `queued` → `claim_next_job` **又**领到这条作业
    → **两个 worker 同时处理同一条作业**（**不报错**）。

    ⚠️ **反例**：把 `update_job` 改回「读-改-写」的整体覆盖 → 本用例**红**。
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
    assert "error" not in outcome, "只提供 progress 的回写不该被拒"

    with db.session(db_path) as conn:
        final = repository.get_job(conn, "job_race")
        again = claim_next_job(conn, queue="inference", now=NOW)
    assert final is not None
    assert final["status"] == "running", "status 从 running 倒退到了 queued（审计 BC1）"
    assert final["progress"] == 0.5
    assert again is None, "同一条作业又被领了一次（两个 worker 同时持有它）"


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
    client.patch(f"/api/jobs/{job['id']}", json={"status": "failed", "error": "boom"})
    assert client.get(f"/api/jobs/{job['id']}").json()["error"] == "boom"

    cleared = client.patch(f"/api/jobs/{job['id']}", json={"error": None})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["error"] is None

    # **没写 `error`** → 不许动它（未提供 ≠ 显式 null）
    client.patch(f"/api/jobs/{job['id']}", json={"error": "boom"})
    client.patch(f"/api/jobs/{job['id']}", json={"progress": 0.5})
    assert client.get(f"/api/jobs/{job['id']}").json()["error"] == "boom"
