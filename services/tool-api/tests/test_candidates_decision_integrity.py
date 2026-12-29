"""**候选决策的完整性**判据（审计 **BZ1 ~ BZ6** · 第七十九棒）。

⚠️ **本文件守六件事**（每条都是「**能触发它的那条**」判据）：

| 编号 | 级别 | 判据 | 判据形态 |
|---|---|---|---|
| **BZ1** | P2 | 请求体里**不认识的键** → **422 + 拒因码** · 包**逐字节不变** | 拒绝型 |
| **BZ2** | P2 | `end` 改稿**不许**被静默丢弃（采用**或**当场拒） | 许可型 + 拒绝型 |
| **BZ3** | P2 | 8 拍组与拍网格**不许脱节**（脱节的改稿 → 当场拒） | 拒绝型 + 公式型 |
| **BZ4** | P2 | 决策留痕与**实际写回**逐字一致 | 公式型 |
| **BZ5** | P2 | 并发决策**不许丢更新** | 许可型（真并发） |
| **BZ6** | P3 | `eight_count` 的存在性守卫**真的可达**（拿掉该键 → 只标记已处理） | 许可型 |

⚠️ **判据不许写成「实现里有没有那句话」** → 每条都**真的走一遍请求**、
**真的读包**、**真的并发** → 改回去就**变红**。
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from tool_api import Settings, annotation_write, candidates
from tool_api.candidates import candidate_id
from tool_api.models import CandidateDecisionIn

#: 测试用的素材 id（**符合** id 的格式约束）。
MATERIAL_ID = "sample_song__fancam__edit01"

#: 拍网格（**秒**）—— 8 拍组的时刻**必须**落在这些拍点上。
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


def _read_package(settings: Settings) -> dict[str, Any]:
    """读回临时工作区里的素材包。

    :param settings: 运行配置
    :returns: 包对象
    """
    raw = (_material_dir(settings) / "package.json").read_bytes()
    return json.loads(raw.decode("utf-8"))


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


# ── BZ1 ──────────────────────────────────────────────────────────────
def test_an_unknown_field_in_the_decision_body_is_refused_on_the_spot(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**BZ1**：请求体里**不认识的键** → **422 + 拒因码**（不许静默丢掉）。

    ⚠️ **反例**：把 `CandidateDecisionIn` 的 `extra="forbid"` 去掉
    → pydantic 缺省 `extra="ignore"` → `sart` **当场消失**
    → 服务端按**原值**写回并**返回 200** → 「人以为改了、其实没改」
    → 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    before = _material_dir(settings, material_id).joinpath("package.json").read_bytes()
    record = _candidate("formation_change", start=2.0, end=2.5, reason="formation_shift")
    _write_candidates(settings, [record])

    response = _decide(
        client,
        material_id,
        record,
        {"decision": "accept_edited", "elapsed_ms": 100, "sart": 12.5},
    )
    assert response.status_code == 422, response.text
    assert response.json()["reason"] == "candidate_unknown_field", response.text
    assert _material_dir(settings, material_id).joinpath("package.json").read_bytes() == before, (
        "被拒的决策**不许**动包"
    )
    listing = client.get(f"/api/materials/{material_id}/candidates").json()
    assert len(listing["pending"]) == 1, "被拒的决策**不许**把候选标成已处理"


def test_the_decision_model_itself_refuses_unknown_fields() -> None:
    """**BZ1**：**模型层**也拒收不认识的键（`extra="forbid"` · 第二道防线）。

    ⚠️ **为什么单开一条**：HTTP 层那一条判的是「**端点**给不给拒因码」
    → 去掉模型上的 `extra="forbid"` 那一层仍然挡得住 → 端点那条判据**不会红**
    → 模型这一层必须**单独**有人守。

    ⚠️ **反例**：把 `model_config = ConfigDict(extra="forbid")` 删掉
    → pydantic 缺省 `extra="ignore"` → 本用例**红**。
    """
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        CandidateDecisionIn.model_validate({"decision": "accept", "elapsed_ms": 10, "sart": 12.5})


def _eight_count_candidate() -> dict[str, Any]:
    """造一条 **8 拍组候选**（带组号与拍序号）。

    :returns: 候选记录
    """
    return _candidate(
        "eight_count",
        start=0.0,
        end=0.033,
        reason="eight_count_boundary",
        detail={"index": 1, "beat_start": 0, "beat_end": 3, "group_end": 2.0},
    )


# ── BZ2 ──────────────────────────────────────────────────────────────
def test_an_edited_end_is_the_value_written_into_the_package(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**BZ2**：`end` 改稿**必须**被写进包（不许默默丢掉）。

    ⚠️ **反例**：让 `eight_count` 分支**不读** `edits["end"]`
    → 写回的是**原值**（2.0）→ 用户改了区间终点、包里没有 → **不报错**
    → 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    record = _eight_count_candidate()
    _write_candidates(settings, [record])

    response = _decide(
        client,
        material_id,
        record,
        {"decision": "accept_edited", "elapsed_ms": 900, "end": 3.0},
    )
    assert response.status_code == 200, response.text
    assert response.json()["written"] is True

    groups = _read_package(settings)["beats"]["eight_counts"]
    assert len(groups) == 1
    assert groups[0]["end"] == 3.0, "改稿的 end 必须**逐字**进包（旧写法写回的是原值）"
    assert groups[0]["beat_end"] == 5, "改稿的 end 必须**重推**拍序号（否则与网格脱节）"


def test_an_end_edit_on_a_landing_point_without_an_end_is_refused(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**BZ2**：落点**没有** `end` 字段时 → **当场拒**（不许静默丢掉）。

    ⚠️ **判据分型 = 拒绝型**：`cues` / `formation_events` **只有** `t`
    → 改了 `end` **无处安放** → 旧写法**默默丢掉**（用户以为改了、其实没改）
    → 现在**422 + 拒因码**，且包**逐字节不变**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    before = _material_dir(settings, material_id).joinpath("package.json").read_bytes()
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
        {"decision": "accept_edited", "elapsed_ms": 800, "start": 4.25, "end": 5.0},
    )
    assert response.status_code == 422, response.text
    assert response.json()["reason"] == "candidate_edit_not_supported", response.text
    assert _material_dir(settings, material_id).joinpath("package.json").read_bytes() == before


# ── BZ3 ──────────────────────────────────────────────────────────────
def test_an_eight_count_whose_moments_leave_the_beat_grid_is_refused(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**BZ3**：时刻**不落在拍网格上**的改稿 → **当场拒**（不许写出脱节的组）。

    ⚠️ **反例**：让改稿的 `start` 直接进组（拍序号原样不动）
    → 写出 `start = 6.0` 而 `beats[8] = 4.0` → **脱节**
    → schema **明写「不单独校验」** → **放行且不报错** → 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    before = _material_dir(settings, material_id).joinpath("package.json").read_bytes()
    record = _eight_count_candidate()
    _write_candidates(settings, [record])

    response = _decide(
        client,
        material_id,
        record,
        {"decision": "accept_edited", "elapsed_ms": 900, "start": 0.75},
    )
    assert response.status_code == 422, response.text
    assert response.json()["reason"] == "candidate_eight_count_off_grid", response.text
    assert _material_dir(settings, material_id).joinpath("package.json").read_bytes() == before, (
        "脱节的 8 拍组**不许**进包"
    )


def test_the_written_eight_count_stays_consistent_with_the_beat_grid(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**BZ3**：写进包的 8 拍组**必须**与拍网格自洽（`start = beats[beat_start]`）。

    ⚠️ **判据分型 = 公式型**：组自述「从 X 秒开始」→ 首拍必须**就在** X 秒
    （`start == beats[beat_start]` · `end == beats[beat_end + 1]`）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    record = _eight_count_candidate()
    _write_candidates(settings, [record])

    response = _decide(
        client,
        material_id,
        record,
        {"decision": "accept_edited", "elapsed_ms": 900, "start": 1.0, "end": 3.0},
    )
    assert response.status_code == 200, response.text

    groups = _read_package(settings)["beats"]["eight_counts"]
    assert len(groups) == 1
    group = groups[0]
    assert group["start"] == 1.0
    assert group["beat_start"] == 2, "改稿的 start 必须**重推**拍序号"
    assert group["start"] == BEATS[group["beat_start"]], "组的起点必须**就是**它自述的那一拍"
    assert group["end"] == BEATS[group["beat_end"] + 1], "组的终点必须**就是**下一组的起点"


# ── BZ4 ──────────────────────────────────────────────────────────────
def test_the_decision_record_agrees_with_what_was_written(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**BZ4**：候选记录里留的**就是**写进包里的那份值（不许分叉）。

    ⚠️ **反例**：`decided = {**record, ...}` 留的是**原值** → 记录说 1.0
    → 包里是 4.25 → 事后**查不出**这条到底写进去了什么 → 本用例**红**。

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
        {"decision": "accept_edited", "elapsed_ms": 800, "start": 4.25},
    )
    assert response.status_code == 200, response.text

    cues = _read_package(settings)["annotations"]["cues"]
    assert len(cues) == 1
    accepted = _read_store(settings)["accepted"]
    assert len(accepted) == 1
    assert accepted[0]["start"] == cues[0]["t"], "留痕与包**必须**逐字一致"
    assert accepted[0]["original_start"] == 1.0, "改前的值也要留痕（复核要看得见改了什么）"


# ── BZ5 ──────────────────────────────────────────────────────────────
class _ArrivalGate:
    """**插队闸门**（让两条决策**确定性地**在「读完之后、写之前」相遇）。

    ⚠️ **为什么需要它**：判据要能**确定性地**复现「读-改-写之间被插队」的丢更新
    → 靠线程切换的运气 → 判据可能**假绿**。
    """

    def __init__(self, expected: int, timeout: float = 1.0) -> None:
        """建闸门。

        :param expected: 期望到达的条数
        :param timeout: 等不到人时的**超时**（秒）
        """
        self._expected = expected
        self._count = 0
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._timeout = timeout

    def arrive(self) -> None:
        """**报到了**（等到同伴或超时）。"""
        with self._lock:
            self._count += 1
            if self._count >= self._expected:
                self._event.set()
        self._event.wait(self._timeout)


def test_two_concurrent_decisions_do_not_lose_an_update(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**BZ5**：两条**并发**决策 → **不许丢更新**（拒绝过的候选不许又冒出来）。

    ⚠️ **反例**：把读-改-写的**串行化**去掉（不持锁）
    → 两条决策**读到同一份旧记录** → 后写者覆盖先写者 → **一条决策整条消失**
    → 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    :param monkeypatch: 猴子补丁
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    records = [
        _candidate("formation_change", start=2.0, end=2.5, reason=f"shift{index}")
        for index in range(2)
    ]
    _write_candidates(settings, records)

    gate = _ArrivalGate(expected=2)
    monkeypatch.setattr(candidates, "_READ_BEFORE_WRITE_HOOK", gate.arrive)
    results: list[Any] = []

    def worker(record: dict[str, Any]) -> None:
        try:
            results.append(
                candidates.decide_candidate(
                    settings.workspace_root,
                    material_id,
                    candidate_id(record),
                    decision="reject",
                    elapsed_ms=100,
                    now="2026-12-30T00:00:00+00:00",
                )
            )
        except Exception as exc:  # ⚠️ **失败也要看得见**（不许悄悄吞）
            results.append(exc)

    threads = [threading.Thread(target=worker, args=(record,)) for record in records]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert not any(isinstance(item, Exception) for item in results), results
    store = _read_store(settings)
    assert len(store["rejected"]) == 2, "两条并发决策**不许**丢一条"
    assert store["candidates"] == [], "被处理过的候选**不许**再留在待处理段里"


# ── BZ6 ──────────────────────────────────────────────────────────────
def test_the_eight_count_fallback_branch_is_reachable(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**BZ6**：把 `eight_counts` 拿写出回允许集 → **只标记已处理**（**不写包**）。

    ⚠️ **反例**：存在性守卫查的是 `beats`（恒在允许集里）→ **永不触发**
    → 这条兜底分支是**死代码** → 规格承诺的「只标记已处理」**根本没有分支**
    → 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    :param monkeypatch: 猴子补丁
    """
    material_id = _register(client, material_payload)
    _write_package(settings)
    before = _material_dir(settings, material_id).joinpath("package.json").read_bytes()
    record = _eight_count_candidate()
    _write_candidates(settings, [record])

    monkeypatch.setattr(
        annotation_write,
        "ALLOWED_PATCH_FIELDS",
        frozenset(annotation_write.ALLOWED_PATCH_FIELDS - {"eight_counts"}),
    )
    response = _decide(client, material_id, record, {"decision": "accept", "elapsed_ms": 900})
    assert response.status_code == 200, response.text
    assert response.json()["written"] is False, "写回通道不可用时**不许**写包"
    assert _material_dir(settings, material_id).joinpath("package.json").read_bytes() == before

    listing = client.get(f"/api/materials/{material_id}/candidates").json()
    assert listing["pending"] == []
    assert len(listing["accepted"]) == 1, "兜底分支仍然要**标记已处理**"
