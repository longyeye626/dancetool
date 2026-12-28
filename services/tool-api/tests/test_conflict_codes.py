"""**拒因码**（审计 **BI2** · P3 —— 409 的 `detail` 必须**机器可读**）。

⚠️ **本文件守的是「前端能分流」**：409 有**四种**语义（别人改过 / 你写错了阶段 /
你写错了状态 / 租约易主 / 缺凭据）→ 以前 stage 族的 409 **一个码都没有**
→ 前端只能按**中文措辞**分流（而**措辞不进断言** → 守门脆 · 措辞一打磨就红）。

⚠️ **守的是码，不锁措辞**：断言只打**码**与**状态码** → 中文措辞可以自由打磨。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tool_api import Settings, db, repository
from tool_api.stages import (
    CONFLICT_REASON_STAGE_CONFLICT,
    CONFLICT_REASON_STAGE_TRANSITION_INVALID,
    CONFLICT_REASON_STATUS_TRANSITION_INVALID,
)

#: **status 族**的拒因码（与 stage 族**必须分开**）。
STATUS_CONFLICT_REASONS: tuple[str, ...] = (
    repository.CONFLICT_REASON_STATUS_CONFLICT,
    repository.CONFLICT_REASON_WRITE_CONFLICT,
    repository.CONFLICT_REASON_LEASE_GENERATION_MISMATCH,
    repository.CONFLICT_REASON_MISSING_CREDENTIAL,
    CONFLICT_REASON_STATUS_TRANSITION_INVALID,
)

#: **stage 族**的拒因码。
STAGE_CONFLICT_REASONS: tuple[str, ...] = (
    CONFLICT_REASON_STAGE_CONFLICT,
    CONFLICT_REASON_STAGE_TRANSITION_INVALID,
)


def _api_job(client: TestClient) -> str:
    """在 API 层建一条作业（`stage='imported'` · 从未被领用）。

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


def _simulate_a_concurrent_stage_change(
    monkeypatch: pytest.MonkeyPatch,
    db_path: Path,
    job_id: str,
) -> None:
    """模拟「**另一个写者插在读与写之间**」改掉了 `stage`（审计 **BI2** 的 stage 分支）。

    ⚠️ **为什么要模拟**：那一格是**真正的并发窗口** → 单线程**造不出来**
    → 这里模拟的是**它造成的事实**：「`update_job` 读到的那一行**已经被别人改掉**」
    → 之后走的是**真代码**（`UPDATE … WHERE stage = <陈旧值>` → 影响 **0 行**
    → `_raise_write_conflict` 的 **stage 分支**）。

    ⚠️ **模拟的实现方式**：把仓储层的那次读改成「读到之后**立刻**由另一个连接改掉 stage」
    → 读到的值**真的**是陈旧的 → 写的那一句**真的**落空。

    :param monkeypatch: pytest 的补丁器
    :param db_path: 库文件
    :param job_id: 作业 id
    """
    real_get_job = repository.get_job
    state = {"mutated": False}

    def patched_get_job(conn: object, target: str) -> dict[str, object] | None:
        row = real_get_job(conn, target)  # type: ignore[arg-type]
        if row is not None and not state["mutated"]:
            state["mutated"] = True
            with db.session(db_path) as other:
                other.execute(
                    "UPDATE jobs SET stage = 'decoded' WHERE id = ?",
                    (target,),
                )
        return row

    monkeypatch.setattr(repository, "get_job", patched_get_job)


def test_the_stage_conflict_detail_carries_a_machine_readable_code(
    client: TestClient,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**stage 并发冲突**的 409 **带码**（审计 **BI2** · P3）。

    ⚠️ **反例**：把 `_raise_write_conflict` 的 stage 分支的 `reason=` 去掉
    → 409 的 `detail` 里**没有码** → 本用例**红**。
    """
    job_id = _api_job(client)
    _simulate_a_concurrent_stage_change(monkeypatch, settings.db_path, job_id)

    response = client.patch(f"/api/jobs/{job_id}", json={"stage": "decoded"})
    assert response.status_code == 409, response.text
    detail = str(response.json()["detail"])
    assert detail.startswith(f"[{CONFLICT_REASON_STAGE_CONFLICT}]"), (
        f"stage 并发冲突的 409 必须带机器可读的拒因码（审计 BI2），实际 detail = {detail!r}"
    )


def test_the_stage_transition_detail_carries_a_machine_readable_code(
    client: TestClient,
) -> None:
    """**stage 跳级**的 409 **带码**（审计 **BI2** · P3）。

    ⚠️ **反例**：把 `assert_stage_transition` 抛出的那条改成**不带 reason**
    → `detail` 里**没有码** → 本用例**红**。
    """
    job_id = _api_job(client)

    # `imported` → `pose_done` = **跳级**（跨过两格）→ 拒绝
    response = client.patch(f"/api/jobs/{job_id}", json={"stage": "pose_done"})
    assert response.status_code == 409, response.text
    detail = str(response.json()["detail"])
    assert detail.startswith(f"[{CONFLICT_REASON_STAGE_TRANSITION_INVALID}]"), (
        f"stage 跳级的 409 必须带机器可读的拒因码（审计 BI2），实际 detail = {detail!r}"
    )


def test_the_status_transition_detail_carries_a_machine_readable_code(
    client: TestClient,
) -> None:
    """**status 迁移非法**的 409 **带码**（审计 **BI2** · P3 · 那一族的第三种语义）。

    ⚠️ **反例**：把 `JobStatusTransitionError` 的 `reason` 去掉 → 本用例**红**。
    """
    job_id = _api_job(client)

    failed = client.patch(
        f"/api/jobs/{job_id}",
        json={"status": "failed", "expected_status": "queued", "error": "boom"},
    )
    assert failed.status_code == 200, failed.text

    # 终态 `failed` → 覆盖成 `queued` = 迁移非法 → 409
    response = client.patch(
        f"/api/jobs/{job_id}",
        json={"status": "queued", "expected_status": "failed"},
    )
    assert response.status_code == 409, response.text
    detail = str(response.json()["detail"])
    assert detail.startswith(f"[{CONFLICT_REASON_STATUS_TRANSITION_INVALID}]"), (
        f"status 迁移非法的 409 必须带机器可读的拒因码（审计 BI2），实际 detail = {detail!r}"
    )


def test_the_stage_conflict_codes_differ_from_the_status_conflict_codes() -> None:
    """**stage 族与 status 族的码必须分开**（审计 **BI2** · P3）。

    ⚠️ **为什么承重**：前端靠**码**分流「这是**别人改过**」与「这是**你写错了**」
    → 两族的码**重合** → 前端分不开 → 「两处各说各话」。

    ⚠️ **反例**：把 `CONFLICT_REASON_STAGE_CONFLICT` 改成 `"status_conflict"`
    → 两族**重合** → 本用例**红**。
    """
    assert not set(STAGE_CONFLICT_REASONS) & set(STATUS_CONFLICT_REASONS), (
        "stage 族的拒因码不许与 status 族重合（审计 BI2）"
    )


def test_every_conflict_reason_code_is_distinct() -> None:
    """**全部拒因码两两不同**（审计 **BI2** · P3 · 码与语义必须一一对应）。

    ⚠️ **反例**：把两个码改成同一个字符串 → 前端**分不开** → 本用例**红**。
    """
    codes = [*STAGE_CONFLICT_REASONS, *STATUS_CONFLICT_REASONS]
    assert len(set(codes)) == len(codes), f"拒因码必须两两不同（审计 BI2），实际 = {sorted(codes)}"


def test_the_conflict_reason_codes_are_stable_machine_readable_strings() -> None:
    """**码是稳定的机器可读串**（审计 **BI2** · P3）。

    ⚠️ **为什么守形状**：前端要拿它**分流** → 码必须是**小写下划线**的短标识
    → 不能是中文、不能带空格（否则前端得写一堆特判）。
    """
    for code in (*STAGE_CONFLICT_REASONS, *STATUS_CONFLICT_REASONS):
        assert code, "拒因码不许是空串"
        assert code.replace("_", "").isalnum(), f"拒因码只许小写字母 / 数字 / 下划线：{code!r}"
        assert code.islower(), f"拒因码只许小写：{code!r}"
