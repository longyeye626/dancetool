"""**队形编辑端点**的契约测试（实施计划 **T25**）+ **内容类型补录**（审计 **BW3**）。

端点：

* `PATCH /api/materials/{id}/members/{member_id}/root` —— **走位**（拖成员位置点）；
* `PATCH /api/materials/{id}/members/{member_id}` —— **朝向**（拖朝向箭头 → 8 点整数档）；
* `PATCH /api/materials/{id}/content-kind` —— **补录内容类型**（**只改这一列**）。

⚠️ **判据分型**：
  · 「正常落盘 / 只改这一列 / 刷 `updated_at`」= **许可型**；
  · 「非法值 / 越权 / 素材不存在 / 帧号越界」= **拒绝型**（**当场拒**，**一个字节都不动**）。
"""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from tool_api import Settings, create_app, db, formation_write, repository
from tool_api.motion_write import MotionWriteError

#: 测试里的帧数。
FRAME_COUNT = 2
#: root 轨的 stride（3）· full 轨的 stride（77）—— **从管线取，不手抄**。
ROOT_STRIDE = 3
FULL_STRIDE = 77
#: full 轨里 `facing` 的偏移（= 19*3 + 19）。
FACING_OFFSET = 19 * 3 + 19
#: root 轨里 `facing` 的偏移。
ROOT_FACING_OFFSET = 2


def _package_bytes(*, include_full: bool = False) -> bytes:
    """造一份**最小可用**的素材包字节。

    :param include_full: 是否额外带一条 **full 轨**（`solo`）
    :returns: 包的字节
    """
    tracks: list[dict[str, Any]] = [
        {"member_id": "center", "kind": "root", "data": "motion/center.bin"},
    ]
    if include_full:
        tracks.append({"member_id": "solo", "kind": "full", "data": "motion/solo.bin"})
    package: dict[str, Any] = {
        "schema_version": 1,
        "id": "sample_song__fancam__edit01",
        "song": {"version_type": "fancam"},
        "source": {
            "url": "https://example.com/sample-source",
            "kind": "editorial",
            "license": "owned",
        },
        "beats": {
            "bpm": 120.0,
            "offset": 0.0,
            "beats": [0.0],
            "downbeats": [0.0],
            "eight_counts": [
                {"index": 1, "start": 0.0, "end": 1.0, "beat_start": 0, "beat_end": 1}
            ],
        },
        "choreo": {"fps": 30, "frame_count": FRAME_COUNT, "tracks": tracks},
    }
    return json.dumps(package, ensure_ascii=False, indent=2).encode("utf-8")


def _material_dir(settings: Settings, material_id: str) -> Path:
    """素材目录。

    :param settings: 运行配置
    :param material_id: 素材 id
    :returns: 素材目录
    """
    return settings.workspace_root / "materials" / material_id


def _write_package(settings: Settings, material_id: str, *, include_full: bool = False) -> None:
    """把一份素材包 + 轨二进制写进临时工作区。

    :param settings: 运行配置
    :param material_id: 素材 id
    :param include_full: 是否额外写一条 **full 轨**的二进制
    """
    material_dir = _material_dir(settings, material_id)
    (material_dir / "motion").mkdir(parents=True, exist_ok=True)
    (material_dir / "package.json").write_bytes(_package_bytes(include_full=include_full))
    (material_dir / "motion" / "center.bin").write_bytes(b"\x00" * (FRAME_COUNT * ROOT_STRIDE * 4))
    if include_full:
        (material_dir / "motion" / "solo.bin").write_bytes(
            b"\x00" * (FRAME_COUNT * FULL_STRIDE * 4)
        )


def _register(client: TestClient, material_payload: dict[str, str]) -> str:
    """登记一条素材。

    :param client: 测试客户端
    :param material_payload: 登记请求体
    :returns: 素材 id
    """
    response = client.post("/api/materials", json=material_payload)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _floats(path: Path) -> list[float]:
    """读一条轨的 float 值。

    :param path: 轨文件
    :returns: float 列表
    """
    raw = path.read_bytes()
    return list(struct.unpack(f"<{len(raw) // 4}f", raw))


# ── BW3 · 内容类型补录 ──────────────────────────────────────────────────


def test_the_content_kind_can_be_filled_in_afterwards(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**补录入口存在**（旧库的行**没有真值** → 组包明确报错 → **必须能修**）。

    ⚠️ **审计 **BW3** · **P3**：诚实报错 ≠ 可修复 → 现在**有一条补录的路**。
    """
    material_id = _register(client, material_payload)
    with db.session(settings.db_path) as conn:
        conn.execute("UPDATE materials SET content_kind = NULL WHERE id = ?", (material_id,))
    response = client.patch(
        f"/api/materials/{material_id}/content-kind", json={"content_kind": "editorial"}
    )
    assert response.status_code == 200, response.text
    with db.session(settings.db_path) as conn:
        row = repository.get_material(conn, material_id)
    assert row is not None
    assert row["content_kind"] == "editorial"


def test_the_content_kind_endpoint_refuses_an_illegal_value(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**非法值 → 当场拒**（422 · **不落库**）。

    ⚠️ **取值机逐字取自 schema 生成物** → 前端 / 后端**不许**自带一份。
    """
    material_id = _register(client, material_payload)
    response = client.patch(
        f"/api/materials/{material_id}/content-kind", json={"content_kind": "not-a-kind"}
    )
    assert response.status_code == 422, response.text
    with db.session(settings.db_path) as conn:
        row = repository.get_material(conn, material_id)
    assert row is not None
    assert row["content_kind"] == material_payload["content_kind"], (
        "非法值必须**当场拒**（不许静默落库）"
    )


def test_the_content_kind_endpoint_only_touches_that_one_column(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**只改这一列**（外加 `updated_at`）→ 其余列**逐字段未变**。

    ⚠️ **顺手改别的 = 一次请求改两件事** → 出问题时**说不清**是哪一件改坏的。
    """
    material_id = _register(client, material_payload)
    with db.session(settings.db_path) as conn:
        before = repository.get_material(conn, material_id)
    assert before is not None
    response = client.patch(
        f"/api/materials/{material_id}/content-kind", json={"content_kind": "editorial"}
    )
    assert response.status_code == 200, response.text
    with db.session(settings.db_path) as conn:
        after = repository.get_material(conn, material_id)
    assert after is not None
    for field in before:
        if field in ("content_kind", "updated_at"):
            continue
        assert after[field] == before[field], f"列 {field} 被顺带改了（只许改 content_kind）"


def test_the_content_kind_endpoint_refreshes_the_updated_at(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**落库后刷新 `updated_at`**（素材**被编辑过** → 「最近更新」不许说谎）。"""
    material_id = _register(client, material_payload)
    # ⚠️ **先把它改成旧值**：测试时钟是**固定的** → 不改的话前后**必然相同**。
    with db.session(settings.db_path) as conn:
        conn.execute(
            "UPDATE materials SET updated_at = ? WHERE id = ?",
            ("2020-01-01T00:00:00+00:00", material_id),
        )
    response = client.patch(
        f"/api/materials/{material_id}/content-kind", json={"content_kind": "editorial"}
    )
    assert response.status_code == 200, response.text
    with db.session(settings.db_path) as conn:
        after = repository.get_material(conn, material_id)
    assert after is not None
    assert after["updated_at"] != "2020-01-01T00:00:00+00:00", (
        "补录后必须**刷新 updated_at**（素材被编辑过 → 「最近更新」不许说谎）"
    )


def test_the_content_kind_endpoint_refuses_an_unknown_material(client: TestClient) -> None:
    """**素材不存在 → 404**（不许静默建一条）。"""
    response = client.patch(
        "/api/materials/no_such__song__edit01/content-kind", json={"content_kind": "editorial"}
    )
    assert response.status_code == 404, response.text


# ── T25 · 队形编辑端点 ──────────────────────────────────────────────────


def test_the_root_endpoint_writes_the_walk_position(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**走位落盘**（root 轨：直接写 (x, z)）。"""
    material_id = _register(client, material_payload)
    _write_package(settings, material_id)
    response = client.patch(
        f"/api/materials/{material_id}/members/center/root",
        json={"points": [{"frame": 1, "x": 1.5, "z": -0.5}]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["member_id"] == "center"
    assert body["frames"] == 1
    values = _floats(_material_dir(settings, material_id) / "motion" / "center.bin")
    assert values[1 * ROOT_STRIDE] == 1.5
    assert values[1 * ROOT_STRIDE + 1] == -0.5


def test_the_root_endpoint_translates_every_joint_of_a_full_track(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**full 轨**：写走位 = **平移该帧全部关节**（不是只改 hips）。

    ⚠️ 只改 hips → 「身体还在老位置、只有髋部被搬过去」→ 渲染出来是**错的人**。
    """
    material_id = _register(client, material_payload)
    _write_package(settings, material_id, include_full=True)
    response = client.patch(
        f"/api/materials/{material_id}/members/solo/root",
        json={"points": [{"frame": 0, "x": 2.0, "z": 3.0}]},
    )
    assert response.status_code == 200, response.text
    values = _floats(_material_dir(settings, material_id) / "motion" / "solo.bin")
    for joint in range(19):
        offset = joint * 3
        assert values[offset] == 2.0
        assert values[offset + 2] == 3.0


def test_the_facing_endpoint_writes_the_facing_and_registers_it(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**朝向落盘 + 登记落进 `package.json`**（同一个请求 → 数据与登记**不会分叉**）。"""
    material_id = _register(client, material_payload)
    _write_package(settings, material_id)
    response = client.patch(
        f"/api/materials/{material_id}/members/center",
        json={
            "facing": [{"frame": 0, "facing": 0.5}],
            "facing_overrides": [
                {"member_id": "center", "start": 0.0, "end": 1.0, "reason": "manual_point"}
            ],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["facing_overrides"] == 1
    assert body["package_updated"] is True
    values = _floats(_material_dir(settings, material_id) / "motion" / "center.bin")
    assert values[ROOT_FACING_OFFSET] == 0.5
    package = json.loads(
        (_material_dir(settings, material_id) / "package.json").read_text(encoding="utf-8")
    )
    overrides = package["annotations"]["facing_overrides"]
    assert len(overrides) == 1
    assert overrides[0]["member_id"] == "center"


def test_the_formation_endpoints_refuse_a_frame_out_of_range(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**帧号越界 → 400 + 拒因码**（全局帧基准 · `AGENTS.md` §3.3）。"""
    material_id = _register(client, material_payload)
    _write_package(settings, material_id)
    before = (_material_dir(settings, material_id) / "motion" / "center.bin").read_bytes()
    response = client.patch(
        f"/api/materials/{material_id}/members/center/root",
        json={"points": [{"frame": 99, "x": 1.0, "z": 1.0}]},
    )
    assert response.status_code == 400, response.text
    assert "reason" in response.json()
    after = (_material_dir(settings, material_id) / "motion" / "center.bin").read_bytes()
    assert after == before, "被拒的请求**一个字节都不许动**"


def test_the_formation_endpoints_refuse_an_empty_request(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**一个帧都没写 → 当场拒**（不许「空操作成功」）。"""
    material_id = _register(client, material_payload)
    _write_package(settings, material_id)
    response = client.patch(
        f"/api/materials/{material_id}/members/center/root", json={"points": []}
    )
    assert response.status_code == 400, response.text


def test_the_formation_write_refuses_a_non_finite_value(
    settings: Settings, material_payload: dict[str, str]
) -> None:
    """**非有限数 → 当场拒**（写进去 = 数据损坏）。

    ⚠️ **直接调模块**：JSON **装不下** `inf`（编码器当场抛错）→ 走 HTTP 测不到这一条。
    """
    client = TestClient(create_app(settings))
    material_id = _register(client, material_payload)
    _write_package(settings, material_id)
    before = (_material_dir(settings, material_id) / "motion" / "center.bin").read_bytes()
    with pytest.raises(MotionWriteError) as caught:
        formation_write.write_member_root(
            settings.workspace_root,
            material_id,
            "center",
            [{"frame": 0, "x": 1.0, "z": float("inf")}],
        )
    assert caught.value.reason == formation_write.WRITE_REASON_INVALID_VALUE
    after = (_material_dir(settings, material_id) / "motion" / "center.bin").read_bytes()
    assert after == before, "被拒的请求**一个字节都不许动**"


def test_the_formation_endpoints_refuse_an_unknown_member(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**成员不存在 → 404**（不许静默新建一条轨）。"""
    material_id = _register(client, material_payload)
    _write_package(settings, material_id)
    response = client.patch(
        f"/api/materials/{material_id}/members/nobody/root",
        json={"points": [{"frame": 0, "x": 1.0, "z": 1.0}]},
    )
    assert response.status_code == 404, response.text


def test_the_formation_endpoints_refuse_an_unknown_material(
    client: TestClient, settings: Settings
) -> None:
    """**素材不存在 → 404**。"""
    response = client.patch(
        "/api/materials/no_such__song__edit01/members/center/root",
        json={"points": [{"frame": 0, "x": 1.0, "z": 1.0}]},
    )
    assert response.status_code == 404, response.text


# ── BX2 · 轨长口径（`start_index > 0` 的轨） ─────────────────────────────

#: BX2 用：整包帧数。
OFFSET_FRAME_COUNT: int = 4
#: BX2 用：该轨的起始全局帧号（**中途入场**）。
OFFSET_START_INDEX: int = 2


def _write_package_with_offset(settings: Settings, material_id: str) -> None:
    """写一份**带 `start_index > 0` 的轨**的素材包（**合法包** · `AGENTS.md` §3.3）。

    ⚠️ **审计 BX2 · P2**：轨长 = `frame_count − start_index` → 这份包**合法**。
    此前队形编辑端点按 `stride * frame_count` 判长度 → 这份**合法包被判「数据损坏」**。
    """
    material_dir = _material_dir(settings, material_id)
    (material_dir / "motion").mkdir(parents=True, exist_ok=True)
    package = json.loads(_package_bytes().decode("utf-8"))
    package["choreo"]["frame_count"] = OFFSET_FRAME_COUNT
    package["choreo"]["tracks"][0]["start_index"] = OFFSET_START_INDEX
    (material_dir / "package.json").write_bytes(
        json.dumps(package, ensure_ascii=False, indent=2).encode("utf-8")
    )
    track_frames = OFFSET_FRAME_COUNT - OFFSET_START_INDEX
    (material_dir / "motion" / "center.bin").write_bytes(b"\x00" * (track_frames * ROOT_STRIDE * 4))


def test_a_track_with_a_start_index_is_not_treated_as_corrupt(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**`start_index > 0` 的合法包 → 落盘成功**（不许被判「数据损坏」）。

    ⚠️ **审计 BX2 · P2**：轨长 = `frame_count − start_index`（`AGENTS.md` §3.3）
    → 此前按 `stride * frame_count` 判 → **合法包被判 500「数据损坏」**
    → 而同服务的 `motion_write` 判「长度正确」→ **两条落盘路径结论相反**。
    """
    material_id = _register(client, material_payload)
    _write_package_with_offset(settings, material_id)
    response = client.patch(
        f"/api/materials/{material_id}/members/center/root",
        json={"points": [{"frame": OFFSET_START_INDEX, "x": 1.5, "z": -0.5}]},
    )
    assert response.status_code == 200, response.text
    values = _floats(_material_dir(settings, material_id) / "motion" / "center.bin")
    # 轨内第 0 帧 = 全局帧 `start_index`。
    assert values[0] == 1.5
    assert values[1] == -0.5


def test_a_frame_outside_the_track_global_range_is_refused(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**越出该轨的全局帧区间 → 400**（不许放进「整包帧数」那个更宽的区间）。

    ⚠️ 轨覆盖的全局帧区间 = `[start_index, start_index + 轨长)`（`AGENTS.md` §3.3）。
    """
    material_id = _register(client, material_payload)
    _write_package_with_offset(settings, material_id)
    before = (_material_dir(settings, material_id) / "motion" / "center.bin").read_bytes()
    for frame in (OFFSET_START_INDEX - 1, OFFSET_FRAME_COUNT):
        response = client.patch(
            f"/api/materials/{material_id}/members/center/root",
            json={"points": [{"frame": frame, "x": 1.0, "z": 1.0}]},
        )
        assert response.status_code == 400, response.text
        assert "reason" in response.json()
    after = (_material_dir(settings, material_id) / "motion" / "center.bin").read_bytes()
    assert after == before, "被拒的请求**一个字节都不许动**"


def test_a_track_with_a_wrong_byte_length_is_still_refused(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**长度真的不符 → 仍然报错**（不许为了修 BX2 把校验删了）。

    ⚠️ 这是**负控制**：若把长度校验整个去掉，BX2 那条会绿，但这条立刻红。
    """
    material_id = _register(client, material_payload)
    _write_package_with_offset(settings, material_id)
    path = _material_dir(settings, material_id) / "motion" / "center.bin"
    path.write_bytes(b"\x00" * (99 * ROOT_STRIDE * 4))
    response = client.patch(
        f"/api/materials/{material_id}/members/center/root",
        json={"points": [{"frame": OFFSET_START_INDEX, "x": 1.0, "z": 1.0}]},
    )
    assert response.status_code == 500, response.text
    assert response.json()["reason"] == "motion_length_mismatch"
