"""**候选抽屉端点**的契约测试（实施计划 **T26** · 阶段 ⑦）。

端点：

* `GET /api/candidates/kinds` —— **候选类别的取值机**（唯一真相源 = **管线那一份**）；
* `GET /api/materials/{id}/candidates` —— **列候选**（待处理 / 已接受 / 已拒绝）；
* `POST /api/materials/{id}/candidates/{candidate_id}/decision` —— **接受 / 改后接受 / 拒绝**。

⚠️ **判据分型**：

* 「接受 → 包真的变了」= **许可型**（**必须**发生）；
* 「拒绝 → 不写包 + 候选不再出现」= **拒绝型**（**必须**不发生）；
* 「低置信度段 → 只标记已处理」= **许可型**（**不许**写包）；
* 「写回落点按类别分别对待」= **公式型**（`facing_block` → cues · **不是** sections）；
* 「每条决策带耗时」= **许可型**（`elapsed_ms` 必填）。

⚠️ **本机没有真实的 workspace/tool.db** → 每个用例用 tmp_path **自建**工作区
（settings 夹具已经把 workspace_root 指到临时目录）→ **不碰**真实工作区。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pipeline.assemble import validate_package
from pipeline.candidates import CANDIDATE_KINDS
from tool_api import Settings
from tool_api.candidates import candidate_id

#: 测试用的素材 id（**符合** id 的格式约束）。
MATERIAL_ID = "sample_song__fancam__edit01"


def _valid_package() -> dict[str, Any]:
    """造一份**满足 schema 契约**的素材包。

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
            "beats": [0.0, 0.5, 1.0, 1.5],
            "downbeats": [0.0, 1.0],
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


def _write_package(settings: Settings, package: dict[str, Any] | None = None) -> Path:
    """把一份素材包写进临时工作区。

    :param settings: 运行配置
    :param package: 包对象（缺省 = 一份合法包）
    :returns: package.json 的路径
    """
    material_dir = _material_dir(settings)
    material_dir.mkdir(parents=True, exist_ok=True)
    path = material_dir / "package.json"
    path.write_text(json.dumps(package if package is not None else _valid_package(), indent=2))
    return path


def _read_package(settings: Settings) -> dict[str, Any]:
    """读回临时工作区里的素材包。

    :param settings: 运行配置
    :returns: 包对象
    """
    raw = (_material_dir(settings) / "package.json").read_bytes()
    parsed: dict[str, Any] = json.loads(raw.decode("utf-8"))
    return parsed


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


def _write_candidates(settings: Settings, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """把一批候选写进素材目录（**模拟 worker 的复制**）。

    :param settings: 运行配置
    :param records: 候选记录
    :returns: 写进去的记录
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
    return records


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


def test_the_candidate_kinds_endpoint_serves_the_pipeline_vocabulary(
    client: TestClient,
) -> None:
    """**候选类别的取值机** = **管线那一份**（前端不许自带一份）。

    ⚠️ **反例**：在后端另抄一份类别清单 → 两处各说各话 → 本用例**红**。

    :param client: 测试客户端
    """
    response = client.get("/api/candidates/kinds")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert [item["key"] for item in payload] == list(CANDIDATE_KINDS)
    assert all(item["label"] for item in payload), "每一类都要有**显示名**（界面不许自己编）"


def test_the_candidate_list_endpoint_returns_the_real_candidates(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**列候选**返回**真实数据**（**不是**空数组）。

    ⚠️ **反例**：端点恒返回空数组（前端那个「空实现」搬到了后端）→ 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    records = _write_candidates(
        settings,
        [
            _candidate("facing_block", start=1.0, end=1.5, reason="facing_block_change"),
            _candidate("low_confidence", start=2.0, end=3.0, reason="low_joint_confidence"),
        ],
    )
    response = client.get(f"/api/materials/{material_id}/candidates")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["count"] == 2
    assert [item["id"] for item in payload["pending"]] == [candidate_id(r) for r in records]
    assert payload["pending"][0]["kind"] == "facing_block"
    assert payload["pending"][0]["label"], "候选要有**显示名**（从取值机来）"


def test_accepting_a_facing_block_candidate_writes_a_cue(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**接受 `facing_block` → 写进 `annotations.cues[]`**（**不是** sections）。

    ⚠️ **为什么不是 sections**（AX1）：`facing_block` 只说「朝向了哪个 8 点方位」
    → 写成歌曲段落边界 = **错的语义**（读侧**不校验** sections → **静默**进包）。

    ⚠️ **反例**：把写回落点改成 `annotations.sections` → 本用例**红**。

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

    response = _decide(client, material_id, record, {"decision": "accept", "elapsed_ms": 4200})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["written"] is True
    assert payload["package_updated"] is True

    package = _read_package(settings)
    validate_package(package)
    cues = package["annotations"]["cues"]
    assert len(cues) == 1
    assert cues[0]["t"] == 1.0
    assert cues[0]["type"] == "cue"
    assert "3 点" in cues[0]["note"], "cue 的备注要说清**朝向了哪个方位**"
    assert "sections" not in package.get("annotations", {}), (
        "`facing_block` **不许**写成歌曲段落（AX1）"
    )


def test_accepting_a_formation_change_candidate_writes_a_formation_event(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**接受 `formation_change` → 写进 `choreo.formation_events[]`**。

    ⚠️ **为什么是 `choreo` 而不是 `annotations`**：schema 的 `annotations` 是
    `additionalProperties: false` → 写 `annotations.formation_events`
    **会被 schema 当场拒** → 包内**唯一**合法位置是 `choreo.formation_events`。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    record = _candidate("formation_change", start=2.0, end=2.5, reason="formation_shift")
    _write_candidates(settings, [record])

    response = _decide(client, material_id, record, {"decision": "accept", "elapsed_ms": 1500})
    assert response.status_code == 200, response.text
    assert response.json()["written"] is True

    package = _read_package(settings)
    validate_package(package)
    events = package["choreo"]["formation_events"]
    assert len(events) == 1
    assert events[0]["t"] == 2.0
    assert events[0]["type"] == "formation_change"


def test_accepting_an_eight_count_candidate_writes_the_beats_block(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**接受 `eight_count` → 走 **beats 块**的写回通道**（`beats.eight_counts[]`）。

    ⚠️ **判据**：`annotation_write.ALLOWED_PATCH_FIELDS` **含** `beats`
    → 有写回落点 → 真的写包（**不许**只标记已处理）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    record = _candidate(
        "eight_count",
        start=0.0,
        end=2.0,
        reason="eight_count_boundary",
        detail={"index": 1, "beat_start": 0, "beat_end": 3, "group_end": 2.0},
    )
    _write_candidates(settings, [record])

    response = _decide(client, material_id, record, {"decision": "accept", "elapsed_ms": 900})
    assert response.status_code == 200, response.text
    assert response.json()["written"] is True

    package = _read_package(settings)
    validate_package(package)
    groups = package["beats"]["eight_counts"]
    assert len(groups) == 1
    assert groups[0]["index"] == 1
    assert groups[0]["beat_start"] == 0
    assert groups[0]["beat_end"] == 3


def test_accepting_a_low_confidence_candidate_only_marks_it_handled(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**接受 `low_confidence` → 只标记已处理**（**没有**写回落点 → **不许**写包）。

    ⚠️ **为什么**：低置信度段只是「**去修**」的提示 → 写进包里**没有**意义
    → **不许**顺手写一块（那是**编造**一个标注）。

    ⚠️ **反例**：给 `low_confidence` 也写一块 → 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    before = _material_dir(settings, material_id).joinpath("package.json").read_bytes()
    record = _candidate("low_confidence", start=2.0, end=3.0, reason="low_joint_confidence")
    _write_candidates(settings, [record])

    response = _decide(client, material_id, record, {"decision": "accept", "elapsed_ms": 700})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["written"] is False
    assert payload["package_updated"] is False
    assert "没有写回落点" in payload["note"], "要**如实说明**为什么没写包"

    assert _material_dir(settings, material_id).joinpath("package.json").read_bytes() == before, (
        "低置信度段**不许**写进包（它只是「去修」的提示）"
    )
    listing = client.get(f"/api/materials/{material_id}/candidates").json()
    assert listing["pending"] == []
    assert len(listing["accepted"]) == 1


def test_rejecting_a_candidate_removes_it_and_leaves_the_package_alone(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**拒绝 → 候选不再出现** + **包一个字都不动**（计划 §10.2 第 5 条）。

    ⚠️ **反例**：拒绝后候选还在待处理段里 → 下次又冒出来 → 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    before = _material_dir(settings, material_id).joinpath("package.json").read_bytes()
    record = _candidate("formation_change", start=2.0, end=2.5, reason="formation_shift")
    _write_candidates(settings, [record])

    response = _decide(client, material_id, record, {"decision": "reject", "elapsed_ms": 300})
    assert response.status_code == 200, response.text
    assert response.json()["written"] is False

    assert _material_dir(settings, material_id).joinpath("package.json").read_bytes() == before, (
        "拒绝**不许**动包"
    )
    listing = client.get(f"/api/materials/{material_id}/candidates").json()
    assert listing["pending"] == [], "拒绝过的候选**不许**再冒出来"
    assert len(listing["rejected"]) == 1
    assert listing["rejected"][0]["decision"] == "reject"


def test_every_decision_records_the_elapsed_time(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**每条决策都记耗时**（计划 §10.3 的验收指标：人工耗时）。

    ⚠️ **反例**：不记 `elapsed_ms` → 本用例**红**（**耗时统计**是本任务的目的之一）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    record = _candidate("low_confidence", start=2.0, end=3.0, reason="low_joint_confidence")
    _write_candidates(settings, [record])

    response = _decide(client, material_id, record, {"decision": "accept", "elapsed_ms": 12345})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["elapsed_ms"] == 12345
    assert payload["decided_at"], "决策时刻要**如实登记**（由**注入的时钟**给）"

    store = json.loads(
        (_material_dir(settings, material_id) / "candidates.json").read_text(encoding="utf-8")
    )
    accepted = store["accepted"]
    assert len(accepted) == 1
    assert accepted[0]["elapsed_ms"] == 12345
    assert accepted[0]["decided_at"] == payload["decided_at"]


def test_a_decision_without_elapsed_time_is_refused(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**决策必须带耗时**（缺它 → **422** 当场拒）。

    ⚠️ **反例**：把 `elapsed_ms` 改成可选 → 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    record = _candidate("low_confidence", start=2.0, end=3.0, reason="low_joint_confidence")
    _write_candidates(settings, [record])

    response = _decide(client, material_id, record, {"decision": "accept"})
    assert response.status_code == 422, response.text


def test_accepting_an_unknown_candidate_is_refused(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**候选 id 对不上 → 404 + 拒因码**（不许静默成功）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    record = _candidate("formation_change", start=2.0, end=2.5, reason="formation_shift")
    _write_candidates(settings, [record])

    response = client.post(
        f"/api/materials/{material_id}/candidates/no_such_candidate/decision",
        json={"decision": "accept", "elapsed_ms": 10},
    )
    assert response.status_code == 404, response.text
    assert response.json()["reason"] == "candidate_not_found"


def test_accepting_after_editing_writes_the_edited_value(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**改后接受 → 写进的是**人工改过的值**（不是候选原值）。

    ⚠️ **反例**：改后接受仍写原值 → 用户的编辑**静默消失** → 本用例**红**。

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
        {"decision": "accept_edited", "elapsed_ms": 800, "start": 4.25, "note": "手动挪到 4.25 秒"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["decision"] == "accept_edited"

    package = _read_package(settings)
    validate_package(package)
    cues = package["annotations"]["cues"]
    assert len(cues) == 1
    assert cues[0]["t"] == 4.25
    assert cues[0]["note"] == "手动挪到 4.25 秒"


def test_an_unknown_decision_value_is_refused(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**决策值不在取值机内 → 422**（当场拒，不静默当成「接受」）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    record = _candidate("formation_change", start=2.0, end=2.5, reason="formation_shift")
    _write_candidates(settings, [record])

    response = _decide(client, material_id, record, {"decision": "auto_accept", "elapsed_ms": 10})
    assert response.status_code == 422, response.text
