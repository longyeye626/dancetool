"""**候选留痕的读侧**（审计 **CE1 · P2** / **CD5 · P2**）。

⚠️ **本文件守两件事**：

| 编号 | 级别 | 判据 | 判据形态 |
|---|---|---|---|
| **CE1** | P2 | 落盘的 `edits.note`（**人工备注**）→ **读接口的返回里仍在** | 许可型 |
| **CD5** | P2 | 「接受但没写回」→ **说明落进留痕** · 读接口**读得回来** | 许可型 |

⚠️ **为什么必须测「读侧」**：**落盘里有 ≠ 读得到**。
`_record_view()` 原先**只投影十个字段** → `edits`（**人工备注**在里面）·
`original_start` · `original_end` **被静默丢掉** → 界面「已处理」那条**看不到人工备注**
→ 「改了什么」**事后查不出来**（**且不报错**）。

⚠️ **为什么还要测响应模型**：FastAPI 的 `response_model` 会**丢掉模型里没有的字段**
→ 只在业务层多投影几个键 → **读接口照样没有**（静默失效）→ 所以 `CandidateOut`
**必须**声明这四个字段（本文件顺带守它）。

⚠️ **判据不许写成「实现里有没有那句话」** → 每条都**真的走一遍请求**、**真的读回来**。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from tool_api import Settings
from tool_api.candidates import candidate_id

#: 测试用的素材 id（**符合** id 的格式约束）。
MATERIAL_ID = "sample_song__fancam__edit01"

#: 拍网格（**秒**）。
BEATS: tuple[float, ...] = (0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5)


def _package() -> dict[str, Any]:
    """造一份**满足 schema 契约**的素材包（**带拍网格**）。

    :returns: 包对象
    """
    return {
        "schema_version": 1,
        "id": MATERIAL_ID,
        "song": {"version_type": "fancam"},
        "source": {
            "kind": "editorial",
            "url": "https://example.com/sample-source",
            "license": "owned",
        },
        "beats": {
            "bpm": 120.0,
            "offset": 0.0,
            "beats": list(BEATS),
            "downbeats": [0.0, 2.0],
            "eight_counts": [],
        },
        "choreo": {
            "fps": 30,
            "frame_count": 2,
            "tracks": [{"member_id": "center", "kind": "root", "data": "motion/center.bin"}],
        },
    }


def _material_dir(settings: Settings, material_id: str = MATERIAL_ID) -> Path:
    """素材目录（**临时工作区**里的那个）。

    :param settings: 运行配置
    :param material_id: 素材 id
    :returns: 素材目录
    """
    return settings.workspace_root / "materials" / material_id


def _write_package(settings: Settings) -> Path:
    """把一份素材包写进临时工作区。

    :param settings: 运行配置
    :returns: package.json 的路径
    """
    material_dir = _material_dir(settings)
    material_dir.mkdir(parents=True, exist_ok=True)
    path = material_dir / "package.json"
    path.write_text(json.dumps(_package(), indent=2), encoding="utf-8")
    return path


def _candidate(
    kind: str,
    *,
    start: float = 1.0,
    end: float = 1.5,
    reason: str = "probe",
    detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """造一条**候选记录**（**形状与管线产物一致**）。

    :param kind: 类别
    :param start: 起始（秒）
    :param end: 结束（秒）
    :param reason: 判据代号
    :param detail: 补充信息
    :returns: 候选记录
    """
    return {
        "kind": kind,
        "start": start,
        "end": end,
        "reason": reason,
        "status": "candidate",
        "confirmed": False,
        "detail": detail or {},
    }


def _write_candidates(settings: Settings, records: list[dict[str, Any]]) -> None:
    """把一批候选写进素材目录（**模拟 worker 的复制**）。

    :param settings: 运行配置
    :param records: 候选记录
    """
    material_dir = _material_dir(settings)
    material_dir.mkdir(parents=True, exist_ok=True)
    store = {
        "status": "candidate",
        "count": len(records),
        "candidates": records,
        "accepted": [],
        "rejected": [],
    }
    (material_dir / "candidates.json").write_text(
        json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _read_store(settings: Settings) -> dict[str, Any]:
    """读回候选记录文件。

    :param settings: 运行配置
    :returns: 记录
    """
    raw = (_material_dir(settings) / "candidates.json").read_bytes()
    return json.loads(raw.decode("utf-8"))


def _register(client: TestClient, material_payload: dict[str, str]) -> str:
    """登记一条素材（返回素材 id）。

    :param client: 测试客户端
    :param material_payload: 登记请求体
    :returns: 素材 id
    """
    response = client.post("/api/materials", json=material_payload)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _decide(
    client: TestClient,
    material_id: str,
    record: dict[str, Any],
    body: dict[str, Any],
) -> Any:
    """对一条候选做决策（**请求**）。

    :param client: 测试客户端
    :param material_id: 素材 id
    :param record: 候选记录
    :param body: 请求体
    :returns: 响应
    """
    return client.post(
        f"/api/materials/{material_id}/candidates/{candidate_id(record)}/decision",
        json=body,
    )


def _accepted_from_listing(client: TestClient, material_id: str) -> dict[str, Any]:
    """读**读接口**的返回 → 已接受段的第一条。

    :param client: 测试客户端
    :param material_id: 素材 id
    :returns: 那一条
    """
    listing = client.get(f"/api/materials/{material_id}/candidates")
    assert listing.status_code == 200, listing.text
    accepted = listing.json()["accepted"]
    assert len(accepted) == 1, f"已接受段应有 1 条，实得 {accepted}"
    return accepted[0]


# ── CE1 ──────────────────────────────────────────────────────────────
def test_the_human_note_survives_the_read_side(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**CE1**：人工备注**落盘了** → **读接口的返回里也得在**。

    ⚠️ **反例**：`_record_view()` 不投影 `edits` → 读接口里**没有**人工备注
    → 界面「已处理」那条**看不到人写了什么** → 本用例**红**。

    ⚠️ **反例 ②**：`CandidateOut` **不声明** `edits` → FastAPI 的 `response_model`
    **把它丢掉** → 读接口里**还是没有** → 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    record = _candidate(
        "facing_block",
        start=1.0,
        end=1.5,
        reason="facing_block_change",
        detail={"from_label": "1 点", "to_label": "3 点"},
    )
    _write_candidates(settings, [record])

    response = _decide(
        client,
        material_id,
        record,
        {
            "decision": "accept_edited",
            "elapsed_ms": 800,
            "start": 4.25,
            "note": "UI_NOTE_PROBE_2027",
        },
    )
    assert response.status_code == 200, response.text

    accepted = _accepted_from_listing(client, material_id)
    assert accepted["edits"] is not None, "读接口必须带上**人工改稿**（里面有**人工备注**）"
    assert accepted["edits"]["note"] == "UI_NOTE_PROBE_2027", (
        "**人工备注**必须从留痕回到读接口的返回里（审计 CE1）"
    )
    assert accepted["edits"]["start"] == 4.25, "改后的起始也要读得回来"
    assert accepted["original_start"] == 1.0, "**改前**的起始要读得回来"
    assert accepted["original_end"] == 1.5, "**改前**的结束要读得回来"
    assert accepted["note"], "留痕里必须有**说明**（写进了哪里）"


def test_the_old_records_without_the_new_fields_are_read_without_crashing(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**CE1**：老素材的留痕**没有**那四个字段 → **照常读回来**（不许崩）。

    ⚠️ **判据分型 = 许可型**：缺字段 → **不崩** · 字段**缺省**（`null`）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    material_dir = _material_dir(settings, material_id)
    material_dir.mkdir(parents=True, exist_ok=True)
    legacy = {
        "status": "candidate",
        "count": 0,
        "candidates": [],
        "accepted": [
            {
                "kind": "facing_block",
                "start": 1.0,
                "end": 1.5,
                "reason": "facing_block_change",
                "detail": {},
                "decision": "accept",
                "decided_at": "2026-12-30T00:00:00+00:00",
                "elapsed_ms": 100,
                "written": True,
            }
        ],
        "rejected": [],
    }
    (material_dir / "candidates.json").write_text(
        json.dumps(legacy, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    listing = client.get(f"/api/materials/{material_id}/candidates")
    assert listing.status_code == 200, listing.text
    accepted = listing.json()["accepted"]
    assert len(accepted) == 1
    assert accepted[0]["edits"] is None, "老记录没有 `edits` → 缺省（不是崩）"
    assert accepted[0]["original_start"] is None
    assert accepted[0]["original_end"] is None
    assert accepted[0]["note"] is None


# ── CD5 ──────────────────────────────────────────────────────────────
def test_the_reason_it_was_not_written_is_kept_in_the_trail(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**CD5**：「接受但**没写回**」→ **说明落进留痕** · 读接口**读得回来**。

    ⚠️ **病灶**：`note` 只在**响应**里 → **留痕里没有** → 事后查这条决策
    **只看到「已处理」** → 「为什么没写」**查不出来**（**且不报错**）。

    ⚠️ **反例**：把 `decided` 里的 `"note": note` 去掉 → 留痕里没有说明 → 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    record = _candidate("low_confidence", start=2.0, end=3.0, reason="low_confidence_segment")
    _write_candidates(settings, [record])

    response = _decide(
        client,
        material_id,
        record,
        {"decision": "accept", "elapsed_ms": 300},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["written"] is False, "低置信度段**没有写回落点** → 不写包"
    assert body["note"], "后端**必须**给出「为什么没写」的那句说明"

    # ⚠️ **留痕里也要有**（不只是响应里有）。
    stored = _read_store(settings)["accepted"]
    assert len(stored) == 1
    assert stored[0]["note"] == body["note"], "**说明必须落进留痕**（审计 CD5）"

    # ⚠️ **读接口也要读得回来**（界面上「已处理」那一条要看得见为什么）。
    accepted = _accepted_from_listing(client, material_id)
    assert accepted["written"] is False
    assert accepted["note"] == body["note"], "读接口必须把**说明**带回来（审计 CD5）"


def test_a_rejected_record_also_carries_its_note(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**CD5**：**拒绝**那条也要有说明（留痕与读接口都有）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    record = _candidate("low_confidence", start=2.0, end=3.0, reason="low_confidence_segment")
    _write_candidates(settings, [record])

    response = _decide(
        client,
        material_id,
        record,
        {"decision": "reject", "elapsed_ms": 120},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["written"] is False

    stored = _read_store(settings)["rejected"]
    assert len(stored) == 1
    assert stored[0]["note"] == body["note"], "**拒绝**也要留一句说明"

    listing = client.get(f"/api/materials/{material_id}/candidates").json()
    rejected = listing["rejected"]
    assert len(rejected) == 1
    assert rejected[0]["note"] == body["note"]
