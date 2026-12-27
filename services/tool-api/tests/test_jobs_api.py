"""**作业路由**（建 / 列 / 看 / 回写状态与进度 · **stage 机**）。

⚠️ **stage 机是「不许跳级 / 不许回退」**（方案 §5.4「崩溃后要知道从哪继续」）：
跳级 = 假装做完没做的事；回退 = 状态标签与事实不符 → 两者都**拒绝**。
"""

from __future__ import annotations

from fastapi.testclient import TestClient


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
