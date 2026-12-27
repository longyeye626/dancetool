"""**需求与设置的最小可用 CRUD**（方案 §5.4 的 `requests` / `settings` 表）。

⚠️ `requests` 表**现在就要建**（反馈闭环在阶段 ⑩，但**记录必须从第一天开始**）。
"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_a_request_can_be_created_and_updated(client: TestClient) -> None:
    """**新建需求 → 更新状态**。"""
    response = client.post(
        "/api/requests",
        json={
            "song": "sample_song",
            "requester": "某位舞者",
            "source_channel": "wechat",
        },
    )
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["status"] == "open"
    assert created["notified_at"] is None

    updated = client.patch(
        f"/api/requests/{created['id']}",
        json={"status": "planned", "notified_at": "2026-12-27T13:00:00+00:00"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "planned"
    assert updated.json()["notified_at"] == "2026-12-27T13:00:00+00:00"

    listed = client.get("/api/requests", params={"status": "planned"}).json()
    assert len(listed) == 1


def test_the_settings_can_be_written_and_read(client: TestClient) -> None:
    """**设置读写**。"""
    assert client.put("/api/settings/theme", json={"value": "dark"}).status_code == 200
    assert client.get("/api/settings/theme").json() == {"key": "theme", "value": "dark"}
    listed = client.get("/api/settings").json()
    assert listed == [{"key": "theme", "value": "dark"}]


def test_an_unknown_setting_is_reported_as_not_found(client: TestClient) -> None:
    """**不存在的设置 → 404**。"""
    assert client.get("/api/settings/nothing").status_code == 404


def test_the_health_endpoint_reports_the_version(client: TestClient) -> None:
    """**存活检查**（实施计划 §6.3 的 `GET /api/health`）。"""
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["version"]


def test_the_notified_at_field_can_be_cleared_explicitly(client: TestClient) -> None:
    """**`notified_at` 能被显式清空**（审计 **BA5** · 同类字段）。

    ⚠️ **反例**：把「未提供」与「显式 null」混为一谈 → 本用例**红**。
    """
    created = client.post(
        "/api/requests",
        json={"song": "sample_song", "requester": "某位舞者", "source_channel": "wechat"},
    ).json()
    client.patch(
        f"/api/requests/{created['id']}", json={"notified_at": "2026-12-27T13:00:00+00:00"}
    )
    cleared = client.patch(f"/api/requests/{created['id']}", json={"notified_at": None})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["notified_at"] is None
