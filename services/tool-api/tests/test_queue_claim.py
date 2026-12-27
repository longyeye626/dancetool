"""**队列领取的原子性**（实施计划 §6.2 写死的领取方式）。

⚠️ **这一条最贵的失败模式**：「先 SELECT 再 UPDATE」是**竞态**
→ 两个 worker 领到**同一条**作业 → 同一个作业目录被两个进程同时写
→ **不报错**（只是结果乱了）→ 所以领取**必须**是**一条 `UPDATE … RETURNING`**
（且**先 `BEGIN IMMEDIATE`** 拿写锁）→ 本文件用**两个连接同时领**来证伪。
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

import pytest
from tool_api import db
from tool_api.repository import claim_next_job, create_job

#: 固定时间戳（领取只写 `updated_at` → 用它做断言）。
NOW: str = "2026-12-27T12:00:00+00:00"


def _seed(db_path: Path, count: int, queue: str) -> list[str]:
    """塞几条 `queued` 作业。

    :param db_path: 库文件
    :param count: 条数
    :param queue: 队列
    :returns: 作业 id 列表
    """
    ids: list[str] = []
    with db.session(db_path) as conn:
        for index in range(count):
            job_id = f"job_seed_{queue}_{index:02d}"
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
            ids.append(job_id)
    return ids


def test_two_workers_never_claim_the_same_job(tmp_path: Path) -> None:
    """**两个连接同时领 → 只有一个领到**（自造并发探针）。

    ⚠️ **反例**：把领取改写成「先 SELECT 再 UPDATE」→ 两个线程**都**领到同一条 → 变红。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed(db_path, 1, "inference")

    barrier = threading.Barrier(2)
    results: list[str | None] = []
    lock = threading.Lock()

    def worker() -> None:
        connection = db.connect(db_path)
        try:
            barrier.wait(timeout=10)
            claimed = claim_next_job(connection, queue="inference", now=NOW)
            with lock:
                results.append(None if claimed is None else str(claimed["id"]))
        finally:
            connection.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert len(results) == 2, "两个线程都没跑完"
    got = [result for result in results if result is not None]
    assert len(got) == 1, f"同一条作业被领了两次：{results}"
    assert len(set(results)) == 2, f"两个线程领到了同一个结果：{results}"


def test_two_workers_claiming_two_jobs_get_two_different_jobs(tmp_path: Path) -> None:
    """**两条作业 → 两个 worker 各领一条**（不重复、不漏）。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    seeded = _seed(db_path, 2, "inference")

    barrier = threading.Barrier(2)
    results: list[str | None] = []
    lock = threading.Lock()

    def worker() -> None:
        connection = db.connect(db_path)
        try:
            barrier.wait(timeout=10)
            claimed = claim_next_job(connection, queue="inference", now=NOW)
            with lock:
                results.append(None if claimed is None else str(claimed["id"]))
        finally:
            connection.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    got = [result for result in results if result is not None]
    assert len(got) == 2, f"没领满两条：{results}"
    assert set(got) == set(seeded)
    assert len(set(got)) == 2


def test_the_claim_never_hands_out_a_job_of_the_other_queue(tmp_path: Path) -> None:
    """**分轨是真的分轨**（方案 §5.2：导出 worker 不许抢推理的活）。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    _seed(db_path, 1, "export")

    with db.session(db_path) as conn:
        claimed = claim_next_job(conn, queue="inference", now=NOW)
    assert claimed is None, "推理 worker 领到了导出队列的作业"


def test_the_claimed_job_is_marked_as_running(tmp_path: Path) -> None:
    """**领到即 `running`**（状态位与事实一致）。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    seeded = _seed(db_path, 1, "inference")

    with db.session(db_path) as conn:
        claimed = claim_next_job(conn, queue="inference", now=NOW)
        assert claimed is not None
        assert claimed["status"] == "running"
        assert claimed["id"] == seeded[0]
        again = claim_next_job(conn, queue="inference", now=NOW)
    assert again is None, "同一条作业被领了两次"


def test_an_illegal_queue_is_refused(tmp_path: Path) -> None:
    """**非法队列 → 拒绝**（取值机）。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    with db.session(db_path) as conn:
        try:
            claim_next_job(conn, queue="everything", now=NOW)
        except ValueError as exc:
            assert "queue 不合法" in str(exc)
        else:  # pragma: no cover
            raise AssertionError("非法队列竟然领到了作业")


def test_the_database_refuses_an_illegal_stage_value(tmp_path: Path) -> None:
    """**CHECK 约束**真的在库里（不是只靠应用层自觉）。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    with db.session(db_path) as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO jobs (id, source_kind, source, queue, status, stage, out_dir,"
            " created_at, updated_at) VALUES ('job_bad', 'url', 'x', 'inference', 'queued',"
            " 'teleported', 'jobs/job_bad', ?, ?)",
            (NOW, NOW),
        )


def test_the_claim_takes_the_oldest_job_first_within_the_same_second(tmp_path: Path) -> None:
    """**同秒内按插入序领取**（FIFO · 审计 **BA8** · P3）。

    ⚠️ **反例**：把 `ORDER BY created_at, rowid` 改成 `ORDER BY created_at, id`
    → 同秒内按 **id 的字典序** → **先创建的反而后被领** → 队列入队顺序乱 → 本用例**红**。
    ⚠️ **为什么 id 的字典序不可用**：`id` 的尾段是**短随机**（审计 **BA3**）→ 同秒内本就随机。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    with db.session(db_path) as conn:
        create_job(
            conn,
            job_id="job_z_first",
            title="先创建",
            source_kind="url",
            source="https://example.com/clip",
            queue="inference",
            out_dir="jobs/job_z_first",
            now=NOW,
        )
        create_job(
            conn,
            job_id="job_a_second",
            title="后创建",
            source_kind="url",
            source="https://example.com/clip",
            queue="inference",
            out_dir="jobs/job_a_second",
            now=NOW,
        )
    with db.session(db_path) as conn:
        claimed = claim_next_job(conn, queue="inference", now=NOW)
    assert claimed is not None
    assert claimed["id"] == "job_z_first", "同秒内不是 FIFO（按 id 的字典序排了）"
