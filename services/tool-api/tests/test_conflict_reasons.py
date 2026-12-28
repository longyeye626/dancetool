"""**409 的结构化拒因码**（审计 **BK3** · P3 —— 「机器可读」要**真的成立**）。

⚠️ **病灶**：拒因码以前只是 409 响应体 `detail` 的**字符串前缀**
→ **半结构化** → 前端要**解析字符串**才能分流
→ 任何改文案 / 改格式的改动都会**静默打断**分流；
→ 而 `tool-web/src` 里**零消费者** → 「前端能据此分流」**名不副实**。

⚠️ **本文件守三件事**：

① **结构化**：409 的响应体里**带 `reason` 字段**（前端**读字段**、**不解析字符串**）；
② **一一对应**：**每个码只对应一个状态码** · **每个码都能被真的报出来**；
③ **码表同源**：前端拿到的 `GET /api/conflict-reasons` == 代码层那份登记。
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from tool_api import Settings, db
from tool_api.stages import (
    CONFLICT_CATEGORY_INVALID,
    CONFLICT_CATEGORY_STALE,
    CONFLICT_CATEGORY_STATE,
    CONFLICT_REASON_CATEGORIES,
    CONFLICT_REASON_DUPLICATE_MATERIAL,
    CONFLICT_REASON_INTEGRITY_CONFLICT,
    CONFLICT_REASON_LEASE_GENERATION_MISMATCH,
    CONFLICT_REASON_LICENSE_UNKNOWN,
    CONFLICT_REASON_MATERIAL_STATE_CONFLICT,
    CONFLICT_REASON_MATERIAL_STATUS_TRANSITION_INVALID,
    CONFLICT_REASON_MISSING_CREDENTIAL,
    CONFLICT_REASON_STAGE_CONFLICT,
    CONFLICT_REASON_STAGE_TRANSITION_INVALID,
    CONFLICT_REASON_STATUS_CONFLICT,
    CONFLICT_REASON_STATUS_TRANSITION_INVALID,
    CONFLICT_REASON_WRITE_CONFLICT,
)

#: **全部登记在案的拒因码**（**逐个**都要能被报出来）。
ALL_REASONS: tuple[str, ...] = (
    CONFLICT_REASON_STAGE_CONFLICT,
    CONFLICT_REASON_STAGE_TRANSITION_INVALID,
    CONFLICT_REASON_STATUS_TRANSITION_INVALID,
    CONFLICT_REASON_STATUS_CONFLICT,
    CONFLICT_REASON_WRITE_CONFLICT,
    CONFLICT_REASON_LEASE_GENERATION_MISMATCH,
    CONFLICT_REASON_MISSING_CREDENTIAL,
    CONFLICT_REASON_DUPLICATE_MATERIAL,
    CONFLICT_REASON_MATERIAL_STATE_CONFLICT,
    CONFLICT_REASON_MATERIAL_STATUS_TRANSITION_INVALID,
    CONFLICT_REASON_LICENSE_UNKNOWN,
    CONFLICT_REASON_INTEGRITY_CONFLICT,
)

#: **三类**（前端按它分流）。
ALL_CATEGORIES: tuple[str, ...] = (
    CONFLICT_CATEGORY_STALE,
    CONFLICT_CATEGORY_INVALID,
    CONFLICT_CATEGORY_STATE,
)


def _api_job(client: TestClient) -> str:
    """建一条作业（`stage='imported'` · 从未被领用）。

    :param client: 测试客户端
    :returns: 作业 id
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
    return str(response.json()["id"])


def test_the_conflict_body_carries_a_structured_reason_field(client: TestClient) -> None:
    """**409 的响应体带 `reason` 字段**（审计 **BK3** · P3）。

    ⚠️ **反例**：把 `ConflictError` 换回普通的 `HTTPException`
    → 响应体里**没有 `reason`** → 前端又得**解析字符串** → 本用例**红**。
    """
    job_id = _api_job(client)
    response = client.patch(f"/api/jobs/{job_id}", json={"stage": "pose_done"})
    assert response.status_code == 409, response.text
    body = response.json()
    assert body["reason"] == CONFLICT_REASON_STAGE_TRANSITION_INVALID, (
        "409 必须带**结构化**的拒因码（审计 BK3：前端读字段、不解析字符串）"
    )
    # ⚠️ **detail 里的前缀保留**（审计 **BI2** 的守门打的就是它）→ **不破坏**既有契约。
    assert str(body["detail"]).startswith(f"[{CONFLICT_REASON_STAGE_TRANSITION_INVALID}]")


def test_the_conflict_reasons_endpoint_returns_the_backend_mapping(
    client: TestClient,
) -> None:
    """**码表端点 == 代码层那份登记**（审计 **BK3** · P3 · 唯一真相源）。

    ⚠️ **反例**：在端点里**另写一份**码表 → 与代码层**漂移** → 本用例**红**。
    """
    response = client.get("/api/conflict-reasons")
    assert response.status_code == 200, response.text
    assert response.json() == CONFLICT_REASON_CATEGORIES, (
        "端点必须返回代码层那份登记（审计 BK3：前端不许自带一份码表）"
    )


def test_every_registered_reason_has_exactly_one_category() -> None:
    """**每个码都归且只归一类**（审计 **BK3** · P3 · 码与语义一一对应）。

    ⚠️ **反例**：把某个码的类别删掉 → 前端**分不开** → 本用例**红**。
    """
    assert set(CONFLICT_REASON_CATEGORIES) == set(ALL_REASONS), (
        "登记在案的拒因码与码表**必须一一对应**（审计 BK3）"
    )
    for reason, category in CONFLICT_REASON_CATEGORIES.items():
        assert category in ALL_CATEGORIES, (
            f"拒因码 {reason} 的类别 {category!r} 不在三类里（审计 BK3）"
        )


#: **码 → 类别**的**独立写死**的期望映射（审计 **BL3** · **P3**）。
#:
#: ⚠️ **为什么必须「独立写死」**：端点那条用例与代码层**同源** → **恒真**；
#: `test_every_registered_reason_has_exactly_one_category` 只比**键集合**
#: → 改**类别**（码不动）→ **全套守门全绿** → 前端把「**别人改过**」说成
#: 「**你写错了**」→ **无人发现**（审计方的回归变异 **R6** 实测：全绿）。
#:
#: ⚠️ **只写死「分类语义」，不写死文案**：中文措辞一打磨就假红
#: → 这里钉的是**语义决策**（哪个码归哪一类），不是措辞。
EXPECTED_REASON_CATEGORIES: dict[str, str] = {
    # —— 「**别人改过**」（并发 / 陈旧）—— 前端提示「刷新后重试」
    "stage_conflict": "stale",
    "status_conflict": "stale",
    "write_conflict": "stale",
    "lease_generation_mismatch": "stale",
    "missing_lease_credential": "stale",
    # —— 「**你写错了**」（请求本身不合法）—— 前端提示「按当前状态重试」
    "stage_transition_invalid": "invalid",
    "status_transition_invalid": "invalid",
    "material_status_transition_invalid": "invalid",
    # —— 「**状态 / 内容冲突**」（换个对象或先解决前置条件）
    "duplicate_material": "state",
    "material_state_conflict": "state",
    "license_unknown": "state",
    "integrity_conflict": "state",
}


def test_every_reason_code_lands_in_its_expected_category() -> None:
    """**码 → 类别**的**语义**必须与**独立写死**的期望一致（审计 **BL3** · **P3**）。

    ⚠️ **为什么承重**：这条是「**语义**」的唯一守门 —— 端点那条**同源恒真**、
    键集合那条**只比键** → 改**类别**（码不动）→ **全套守门全绿**
    → 前端按类别分流 → 「别人改过」被说成「你写错了」→ **无人发现**。

    ⚠️ **反例**：把 `stage_conflict` 的类别从 `stale` 改成 `invalid`
    → 本用例**红**（审计 BL3）。
    """
    assert CONFLICT_REASON_CATEGORIES == EXPECTED_REASON_CATEGORIES, (
        "码 → 类别的语义与**独立写死**的期望不一致："
        f"实际 {CONFLICT_REASON_CATEGORIES} ≠ 期望 {EXPECTED_REASON_CATEGORIES}"
        "（审计 BL3：前端按类别分流 → 改类别 = 改前端语义）"
    )
    assert set(EXPECTED_REASON_CATEGORIES) == set(ALL_REASONS), (
        "期望映射必须**逐码**覆盖登记在案的拒因码"
        f"（多一个 / 少一个都要红）：{sorted(set(EXPECTED_REASON_CATEGORIES) ^ set(ALL_REASONS))}"
    )


def test_the_reason_codes_are_stable_machine_readable_strings() -> None:
    """**码是稳定的机器可读串**（审计 **BK3** · P3 · 前端要拿它分流）。"""
    for reason in ALL_REASONS:
        assert reason, "拒因码不许是空串"
        assert reason.replace("_", "").isalnum(), f"拒因码只许小写字母 / 数字 / 下划线：{reason!r}"
        assert reason.islower(), f"拒因码只许小写：{reason!r}"


def test_the_conflict_reason_of_a_stale_write_is_reported(
    client: TestClient,
) -> None:
    """**陈旧回写**的 409 带**自己的**码（审计 **BK3** · P3）。"""
    job_id = _api_job(client)
    # ⚠️ **期望旧值给一个「合法但不是库里那个」的值**（'running'）
    # → 状态机**放行**（running → running 合法）→ **比较并交换落空** → 「别人改过」。
    response = client.patch(
        f"/api/jobs/{job_id}",
        json={"status": "running", "expected_status": "running"},
    )
    assert response.status_code == 409, response.text
    assert response.json()["reason"] == CONFLICT_REASON_STATUS_CONFLICT


def test_the_conflict_reason_of_a_missing_credential_is_reported(
    client: TestClient,
    settings: Settings,
) -> None:
    """**缺凭据**的 409 带**自己的**码（审计 **BK3** · P3）。

    ⚠️ **为什么这条重要**：「缺凭据」与「状态被别人改过」**处理方式不同**
    → 前端要能**分开**（审计 BK3 的原话）。
    """
    job_id = _api_job(client)
    with db.session(settings.db_path) as conn:
        conn.execute("UPDATE jobs SET lease_epoch = 1 WHERE id = ?", (job_id,))

    response = client.patch(f"/api/jobs/{job_id}", json={"progress": 0.5})
    assert response.status_code == 409, response.text
    assert response.json()["reason"] == CONFLICT_REASON_MISSING_CREDENTIAL


def test_the_conflict_reason_of_a_lease_mismatch_is_reported(
    client: TestClient,
) -> None:
    """**租约世代已变**的 409 带**自己的**码（审计 **BK3** · P3）。"""
    job_id = _api_job(client)
    response = client.patch(
        f"/api/jobs/{job_id}",
        json={"status": "running", "expected_status": "queued", "expected_lease_epoch": 99},
    )
    assert response.status_code == 409, response.text
    assert response.json()["reason"] == CONFLICT_REASON_LEASE_GENERATION_MISMATCH


def test_the_conflict_reason_of_a_duplicate_material_is_reported(
    client: TestClient,
    material_payload: dict[str, str],
) -> None:
    """**素材 id 撞了**的 409 带**自己的**码（审计 **BK3** · P3）。"""
    assert client.post("/api/materials", json=material_payload).status_code == 201
    response = client.post("/api/materials", json=material_payload)
    assert response.status_code == 409, response.text
    assert response.json()["reason"] == CONFLICT_REASON_DUPLICATE_MATERIAL


def test_the_conflict_reason_of_a_material_state_conflict_is_reported(
    client: TestClient,
    material_payload: dict[str, str],
) -> None:
    """**素材没审核过就导出**的 409 带**自己的**码（审计 **BK3** · P3）。"""
    assert client.post("/api/materials", json=material_payload).status_code == 201
    response = client.post(f"/api/materials/{material_payload['id']}/export")
    assert response.status_code == 409, response.text
    assert response.json()["reason"] == CONFLICT_REASON_MATERIAL_STATE_CONFLICT


def test_the_conflict_reason_of_an_unknown_license_is_reported(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
) -> None:
    """**许可未知**的 409 带**自己的**码（审计 **BK3** · P3）。

    ⚠️ **怎么造**：登记层**当场拒**许可未知 → 这里**直接写库**造一条
    （模拟「老数据 / 绕过了登记层」的情形）。
    """
    with db.session(settings.db_path) as conn:
        conn.execute(
            "INSERT INTO materials (id, song, artist, version_type, status, path, source_url,"
            " license, license_evidence, reviewer, reviewed_at, source_kind,"
            " source_captured_at, stage_rotation, created_at, updated_at, published_at)"
            " VALUES (?, ?, '', ?, 'draft', ?, ?, 'unknown', 'license/a.eml', 'tester',"
            " '2026-12-27T11:00:00+00:00', 'url', '2026-12-27T10:00:00+00:00', 0,"
            " '2026-12-27T12:00:00+00:00', '2026-12-27T12:00:00+00:00', NULL)",
            (
                material_payload["id"],
                material_payload["song"],
                material_payload["version_type"],
                f"materials/{material_payload['id']}",
                material_payload["source_url"],
            ),
        )

    # ⚠️ **先沿合法链路走到 `exported`**（审计 **BM1**）→ 否则会**先撞状态机**，
    # → 守不到「许可未知」这一条。
    for status in ("reviewed", "exported"):
        walk = client.patch(
            f"/api/materials/{material_payload['id']}/status", json={"status": status}
        )
        assert walk.status_code == 200, walk.text

    response = client.patch(
        f"/api/materials/{material_payload['id']}/status",
        json={"status": "published"},
    )
    assert response.status_code == 409, response.text
    assert response.json()["reason"] == CONFLICT_REASON_LICENSE_UNKNOWN


def test_the_conflict_reason_of_an_invalid_material_status_transition_is_reported(
    client: TestClient,
    material_payload: dict[str, str],
) -> None:
    """**素材状态的迁移不合法**的 409 带**自己的**码（审计 **BM1** · P2）。

    ⚠️ **反例**：把 `MaterialStatusTransitionError` 的 `reason` 去掉
    → 409 的 `detail` 里**没有码** → 前端分不开「你写错了状态」→ 本用例**红**。
    """
    assert client.post("/api/materials", json=material_payload).status_code == 201
    response = client.patch(
        f"/api/materials/{material_payload['id']}/status",
        json={"status": "published"},
    )
    assert response.status_code == 409, response.text
    assert response.json()["reason"] == CONFLICT_REASON_MATERIAL_STATUS_TRANSITION_INVALID


def test_the_conflict_reason_of_an_integrity_error_is_reported(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**主键撞了**的 409 带**自己的**码（审计 **BK3** · P3）。

    ⚠️ **怎么造**：把短随机**固定** → 同一时刻建的作业**id 相同** → 撞主键。
    """
    from tool_api import app as app_module

    monkeypatch.setattr(app_module.secrets, "token_hex", lambda _size: "aaaaaa")
    assert _api_job(client)
    response = client.post(
        "/api/jobs",
        json={
            "source_kind": "url",
            "source": "https://example.com/clip",
            "queue": "inference",
            "title": "样例作业",
        },
    )
    assert response.status_code == 409, response.text
    assert response.json()["reason"] == CONFLICT_REASON_INTEGRITY_CONFLICT


def test_every_conflict_reason_is_reported_with_the_same_status(client: TestClient) -> None:
    """**码与状态码一一对应**：全部拒因都走 **409**（审计 **BK3** · P3）。

    ⚠️ **为什么这条承重**：码与状态码**多对一** → 前端「按状态分流」就够用了
    → 类别分流**名不副实**；**一个码对应两个状态码** → 前端**猜不出来**。
    """
    job_id = _api_job(client)
    probes = (
        client.patch(f"/api/jobs/{job_id}", json={"stage": "pose_done"}),
        client.patch(
            f"/api/jobs/{job_id}",
            json={"status": "running", "expected_status": "done"},
        ),
        client.patch(
            f"/api/jobs/{job_id}",
            json={"status": "running", "expected_status": "queued", "expected_lease_epoch": 99},
        ),
    )
    for response in probes:
        assert response.status_code == 409, response.text
        assert response.json()["reason"] in ALL_REASONS


def test_the_conflict_body_never_leaks_the_raw_database_error(
    client: TestClient,
) -> None:
    """**409 的结构化字段不许带 sqlite 原文**（审计 **BK3** · P3）。"""
    job_id = _api_job(client)
    response = client.patch(f"/api/jobs/{job_id}", json={"stage": "pose_done"})
    assert response.status_code == 409
    assert set(response.json()) == {"detail", "reason"}, (
        "409 的响应体只许有 detail 与 reason 两个字段（前端按字段读）"
    )
