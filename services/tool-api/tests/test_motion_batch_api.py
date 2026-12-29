"""**批量写回端点**的契约测试（实施计划 **T24** · 审计 **BU2 / BU3 / BU4 / BU5**）。

端点 `PUT /api/materials/{material_id}/motion`（**批量 + 可选登记**）的契约：

* **BU2** —— **批量是原子的**：任一成员写失败 → **一个都没改**（回滚）；
  **登记一次**（重做**不重复登记**）；
* **BU3** —— **登记与写回是同一个请求**：登记不合法 → **二进制一个字节都不动**；
  `package.json` 写失败 → **二进制回滚**；
* **BU4** —— **写回目标必须落在 `motion/` 之内**（越界 → **400 + 新拒因码**，
  **授权凭证不许被覆盖**）；
* **BU5** —— **写回要刷 `materials.updated_at`**（素材库的「最近更新」排序不许说谎）。

⚠️ **本机没有 `workspace/tool.db`** → 每个用例用 `tmp_path` **自建**工作区
（`settings` 夹具已经把 `workspace_root` 指到临时目录）→ **不碰**真实工作区。
"""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pipeline import store as pipeline_store
from tool_api import Settings, create_app, repository
from tool_api import db as tool_db

#: 测试里的帧数（两条轨都覆盖这 2 帧）。
FRAME_COUNT = 2
#: root 轨的 stride（3）· full 轨的 stride（77）—— **从管线取，不手抄**。
ROOT_STRIDE = 3
FULL_STRIDE = 77
#: 凭证文件名（**只作素材目录里的一个普通文件** · 用来证明它**不会被覆盖**）。
LICENSE_FILE = "authorization.eml"


def _payload(length: int, seed: int = 1) -> bytes:
    """造一段**确定**的字节。

    :param length: 字节数
    :param seed: 起始字节值
    :returns: 字节
    """
    return bytes((seed + index) % 256 for index in range(length))


def _b64(data: bytes) -> str:
    """字节 → base64（**请求体是 JSON** → 二进制只能编码进去）。

    :param data: 字节
    :returns: base64 文本
    """
    return base64.b64encode(data).decode("ascii")


class _SteppingClock:
    """**每次调用就往前挪一秒**的时钟（用来断言「时间戳**被刷新了**」）。

    ⚠️ **为什么不用固定时钟**：固定时钟下「刷新」与「没刷新」**观测不到**
    （两次拿到同一个值）→ 那条断言就是**假的**。
    """

    def __init__(self, start: datetime) -> None:
        """建一个步进时钟。

        :param start: 起点
        """
        self._moment = start

    def now(self) -> datetime:
        """当前时刻（**每次往前挪一秒**）。

        :returns: 时刻
        """
        current = self._moment
        self._moment = self._moment + timedelta(seconds=1)
        return current


@pytest.fixture
def stepping_client(settings: Settings) -> TestClient:
    """**步进时钟**的客户端（同一个工作区 / 同一个库）。

    :param settings: 运行配置
    :returns: 客户端
    """
    return TestClient(
        create_app(
            settings,
            clock=_SteppingClock(datetime(2026, 12, 27, 12, 0, 0, tzinfo=UTC)),
        )
    )


def _register_material(client: TestClient, material_payload: dict[str, str]) -> str:
    """登记一条素材（返回素材 id）。

    :param client: 测试客户端
    :param material_payload: 登记请求体
    :returns: 素材 id
    """
    response = client.post("/api/materials", json=material_payload)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _package_bytes(*, center_data: str = "motion/center.bin") -> bytes:
    """造一份**最小可用**的素材包字节（两条轨：`center` 是 root · `solo` 是 full）。

    :param center_data: root 轨的包内相对路径
    :returns: 包的字节
    """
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
        "choreo": {
            "fps": 30,
            "frame_count": FRAME_COUNT,
            "tracks": [
                {"member_id": "center", "kind": "root", "data": center_data},
                {"member_id": "solo", "kind": "full", "data": "motion/solo.bin"},
            ],
        },
    }
    return json.dumps(package, ensure_ascii=False, indent=2).encode("utf-8")


def _material_dir(settings: Settings, material_id: str) -> Path:
    """素材目录（**临时工作区**里的那个）。

    :param settings: 运行配置
    :param material_id: 素材 id
    :returns: 素材目录
    """
    return settings.workspace_root / "materials" / material_id


def _write_package(
    settings: Settings,
    material_id: str,
    *,
    center_data: str = "motion/center.bin",
) -> None:
    """把一份素材包 + 两条轨的二进制写进临时工作区（**外加一份凭证**）。

    :param settings: 运行配置
    :param material_id: 素材 id
    :param center_data: root 轨的包内相对路径
    """
    material_dir = _material_dir(settings, material_id)
    (material_dir / "motion").mkdir(parents=True, exist_ok=True)
    (material_dir / "license").mkdir(parents=True, exist_ok=True)
    (material_dir / "package.json").write_bytes(_package_bytes(center_data=center_data))
    (material_dir / "motion" / "center.bin").write_bytes(b"\x00" * (FRAME_COUNT * ROOT_STRIDE * 4))
    (material_dir / "motion" / "solo.bin").write_bytes(b"\x00" * (FRAME_COUNT * FULL_STRIDE * 4))
    (material_dir / "license" / LICENSE_FILE).write_bytes(b"authorization-bytes")


def _batch(
    client: TestClient,
    material_id: str,
    members: list[dict[str, str]],
    facing_overrides: list[dict[str, Any]] | None = None,
) -> Any:
    """发一次**批量写回**请求。

    :param client: 测试客户端
    :param material_id: 素材 id
    :param members: 成员列表（成员 id + base64 数据）
    :param facing_overrides: 新的完整登记（`None` = 这次不登记）
    :returns: 响应
    """
    body: dict[str, Any] = {"members": members}
    if facing_overrides is not None:
        body["facing_overrides"] = facing_overrides
    return client.put(f"/api/materials/{material_id}/motion", json=body)


# ── 正常路径 ──────────────────────────────────────────────────────────────


def test_the_batch_endpoint_writes_every_member(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**批量写回**：两个成员**都**落盘（**一个请求**）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    center = _payload(FRAME_COUNT * ROOT_STRIDE * 4, seed=3)
    solo = _payload(FRAME_COUNT * FULL_STRIDE * 4, seed=9)

    response = _batch(
        client,
        material_id,
        [
            {"member_id": "center", "data_base64": _b64(center)},
            {"member_id": "solo", "data_base64": _b64(solo)},
        ],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert [item["member_id"] for item in body["members"]] == ["center", "solo"]
    written = _material_dir(settings, material_id)
    assert (written / "motion" / "center.bin").read_bytes() == center
    assert (written / "motion" / "solo.bin").read_bytes() == solo


def test_an_empty_batch_is_refused(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**空批次** → **400 + 拒因码**（不做任何落盘）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    response = _batch(client, material_id, [])
    assert response.status_code == 400, response.text
    assert response.json()["reason"] == "motion_batch_empty"


def test_a_duplicate_member_in_one_batch_is_refused(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**同一个成员写两次** → **400 + 拒因码**（两次结果互相覆盖）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    payload = _b64(_payload(FRAME_COUNT * ROOT_STRIDE * 4))
    response = _batch(
        client,
        material_id,
        [
            {"member_id": "center", "data_base64": payload},
            {"member_id": "center", "data_base64": payload},
        ],
    )
    assert response.status_code == 400, response.text
    assert response.json()["reason"] == "motion_duplicate_member"


# ── BU4：写回目标必须落在 `motion/` 之内 ───────────────────────────────


def test_a_track_path_that_points_at_the_license_file_is_refused(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**越出 `motion/`** → **400 + 新拒因码**，**授权凭证一个字节都不动**（审计 **BU4**）。

    ⚠️ **为什么承重**：包里声明的 `data` 指向 `license/authorization.eml`
    → 只校验「仍在素材目录内」的话 → **凭证被裸二进制覆盖**（权属记录**不可恢复**）
    → 且端点**返回 200、不报错**。

    ⚠️ **反例**：把 `motion/` 那道守卫去掉 → 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id, center_data=f"license/{LICENSE_FILE}")
    credential = _material_dir(settings, material_id) / "license" / LICENSE_FILE
    before = credential.read_bytes()

    response = _batch(
        client,
        material_id,
        [{"member_id": "center", "data_base64": _b64(_payload(FRAME_COUNT * ROOT_STRIDE * 4))}],
    )
    assert response.status_code == 400, response.text
    assert response.json()["reason"] == "motion_target_outside_motion_dir"
    assert credential.read_bytes() == before, "授权凭证被覆盖了（审计 BU4）"


def test_the_single_member_endpoint_refuses_the_license_file_too(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**单成员端点**走**同一条落盘路径** → 同样拒（**不许两条路径口径不一**）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id, center_data=f"license/{LICENSE_FILE}")
    credential = _material_dir(settings, material_id) / "license" / LICENSE_FILE
    before = credential.read_bytes()

    response = client.put(
        f"/api/materials/{material_id}/motion/center",
        content=_payload(FRAME_COUNT * ROOT_STRIDE * 4),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 400, response.text
    assert response.json()["reason"] == "motion_target_outside_motion_dir"
    assert credential.read_bytes() == before


# ── BU2：批量是原子的 ───────────────────────────────────────────────────


def test_a_batch_that_fails_halfway_rolls_everything_back(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**第二个成员替换失败** → **第一个成员也回滚**（**一个都没改** · 审计 **BU2**）。

    ⚠️ **为什么承重**：批量翻转中途失败 → 前 k−1 个**已落盘** → 素材停在**半改状态**
    → 且**重做会重复登记** → 现在**要么全成、要么全不成**。

    ⚠️ **反例**：把回滚去掉 → 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    :param monkeypatch: pytest 的 monkeypatch
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    written = _material_dir(settings, material_id) / "motion"
    center_before = (written / "center.bin").read_bytes()
    solo_before = (written / "solo.bin").read_bytes()

    real_replace = pipeline_store._replace

    def boom(source: Path, target: Path) -> None:
        """只让 `solo.bin` 的替换失败（故障注入探针）。

        :param source: 源文件（临时文件）
        :param target: 目标文件
        :raises OSError: 替换 `solo.bin` 时
        """
        if target.name == "solo.bin":
            raise OSError("替换失败（故障注入探针）")
        real_replace(source, target)

    monkeypatch.setattr(pipeline_store, "_replace", boom)
    response = _batch(
        client,
        material_id,
        [
            {"member_id": "center", "data_base64": _b64(_payload(24, seed=5))},
            {"member_id": "solo", "data_base64": _b64(_payload(616, seed=6))},
        ],
    )
    assert response.status_code == 500, response.text
    detail = response.json()["detail"]
    assert "回滚" in detail, f"失败正文必须**如实汇报**回滚了：{detail}"
    assert "没有任何成员被改动" in detail, f"失败正文必须写明「没有成员被改动」：{detail}"
    assert (written / "center.bin").read_bytes() == center_before, (
        "批量写回失败后，**先写的那个成员也必须回滚**（审计 BU2）"
    )
    assert (written / "solo.bin").read_bytes() == solo_before


def test_the_registration_is_written_exactly_once(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**登记一次**（**整块替换** · 不追加）→ 包里只有一条记录（审计 **BU2 / BU3**）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    registration = [
        {"member_id": "center", "start": 0.0, "end": 0.5, "reason": "manual_flip"},
    ]
    response = _batch(
        client,
        material_id,
        [{"member_id": "center", "data_base64": _b64(_payload(24, seed=8))}],
        registration,
    )
    assert response.status_code == 200, response.text
    assert response.json()["facing_overrides"] == 1
    package = json.loads((_material_dir(settings, material_id) / "package.json").read_text("utf-8"))
    assert package["annotations"]["facing_overrides"] == registration


def test_repeating_the_same_batch_does_not_duplicate_the_registration(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**重做同一次批量写回** → 登记**不重复**（审计 **BU2**）。

    ⚠️ **为什么承重**：以前「重做会重复登记」（每条 `manual_flip` 都进包）
    → 现在登记是**整块替换** → 重做得到**同一份**列表 → **不重复**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    registration = [
        {"member_id": "center", "start": 0.0, "end": 0.5, "reason": "manual_flip"},
    ]
    members = [{"member_id": "center", "data_base64": _b64(_payload(24, seed=8))}]
    for _ in range(2):
        response = _batch(client, material_id, members, registration)
        assert response.status_code == 200, response.text
    package = json.loads((_material_dir(settings, material_id) / "package.json").read_text("utf-8"))
    assert len(package["annotations"]["facing_overrides"]) == 1, (
        "重做同一次批量写回**不许重复登记**（审计 BU2）"
    )


# ── BU3：登记与写回是同一个请求 ─────────────────────────────────────────


def test_an_invalid_registration_leaves_the_binary_untouched(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**登记不合法** → **400 + 拒因码**，**二进制一个字节都不动**（审计 **BU3**）。

    ⚠️ **反例**：把登记校验放到写盘之后 → 二进制已改 → 数据与登记**分叉**
    → 不变式 ⑧ **假红** → 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    binary = _material_dir(settings, material_id) / "motion" / "center.bin"
    before = binary.read_bytes()
    package_before = (_material_dir(settings, material_id) / "package.json").read_bytes()

    response = _batch(
        client,
        material_id,
        [{"member_id": "center", "data_base64": _b64(_payload(24, seed=9))}],
        [{"member_id": "nobody", "start": 0.0, "end": 0.5, "reason": "manual_flip"}],
    )
    assert response.status_code == 400, response.text
    assert response.json()["reason"] == "motion_registration_rejected"
    assert binary.read_bytes() == before, "登记不合法时**二进制不许动**（审计 BU3）"
    assert (_material_dir(settings, material_id) / "package.json").read_bytes() == package_before


def test_a_failed_package_write_rolls_the_binary_back(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**`package.json` 写失败** → **二进制回滚**（数据与登记**不会**分叉 · 审计 **BU3**）。

    ⚠️ **反例**：把回滚去掉 → 二进制已改、登记未写 → 不变式 ⑧ **假红** → 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    :param monkeypatch: pytest 的 monkeypatch
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    binary = _material_dir(settings, material_id) / "motion" / "center.bin"
    before = binary.read_bytes()

    real_replace = pipeline_store._replace

    def boom(source: Path, target: Path) -> None:
        """只让 `package.json` 的替换失败（故障注入探针）。

        :param source: 源文件（临时文件）
        :param target: 目标文件
        :raises OSError: 替换 `package.json` 时
        """
        if target.name == "package.json":
            raise OSError("替换失败（故障注入探针）")
        real_replace(source, target)

    monkeypatch.setattr(pipeline_store, "_replace", boom)
    response = _batch(
        client,
        material_id,
        [{"member_id": "center", "data_base64": _b64(_payload(24, seed=4))}],
        [{"member_id": "center", "start": 0.0, "end": 0.5, "reason": "manual_flip"}],
    )
    assert response.status_code == 500, response.text
    detail = response.json()["detail"]
    assert "回滚" in detail, f"失败正文必须写明回滚了：{detail}"
    assert binary.read_bytes() == before, (
        "`package.json` 写失败后，二进制必须**回滚**（否则数据已改、登记未写 · 审计 BU3）"
    )


# ── BU5：写回要刷 `updated_at` ──────────────────────────────────────────


def test_the_batch_write_refreshes_the_material_updated_at(
    stepping_client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**写回后** `materials.updated_at` **被刷新**（审计 **BU5**）。

    ⚠️ **为什么承重**：素材库按「最近更新」排序找活干 → 编辑过却**不刷新**
    → 用户**以为没改过** → 列表**说谎**。

    :param stepping_client: **步进时钟**的客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    client = stepping_client
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    with tool_db.session(client.app.state.settings.db_path) as conn:  # type: ignore[attr-defined]
        before = str(repository.get_material(conn, material_id)["updated_at"])

    response = _batch(
        client,
        material_id,
        [{"member_id": "center", "data_base64": _b64(_payload(24, seed=2))}],
    )
    assert response.status_code == 200, response.text
    with tool_db.session(client.app.state.settings.db_path) as conn:  # type: ignore[attr-defined]
        after = str(repository.get_material(conn, material_id)["updated_at"])
    assert after != before, "写回后 `materials.updated_at` 必须被刷新（审计 BU5）"


def test_the_single_member_write_also_refreshes_the_material_updated_at(
    stepping_client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**单成员端点**也刷 `updated_at`（**两条路径同一口径** · 审计 **BU5**）。

    :param stepping_client: **步进时钟**的客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    client = stepping_client
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    with tool_db.session(client.app.state.settings.db_path) as conn:  # type: ignore[attr-defined]
        before = str(repository.get_material(conn, material_id)["updated_at"])

    response = client.put(
        f"/api/materials/{material_id}/motion/center",
        content=_payload(FRAME_COUNT * ROOT_STRIDE * 4, seed=7),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 200, response.text
    with tool_db.session(client.app.state.settings.db_path) as conn:  # type: ignore[attr-defined]
        after = str(repository.get_material(conn, material_id)["updated_at"])
    assert after != before, "写回后 `materials.updated_at` 必须被刷新（审计 BU5）"


def test_the_annotation_write_also_refreshes_the_material_updated_at(
    stepping_client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**标注写回**也刷 `updated_at`（**任何写回**都刷 · 审计 **BU5**）。

    :param stepping_client: **步进时钟**的客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    client = stepping_client
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    with tool_db.session(client.app.state.settings.db_path) as conn:  # type: ignore[attr-defined]
        before = str(repository.get_material(conn, material_id)["updated_at"])

    response = client.patch(
        f"/api/materials/{material_id}/annotations",
        json={"cues": [{"t": 0.5, "type": "cue"}]},
    )
    assert response.status_code == 200, response.text
    with tool_db.session(client.app.state.settings.db_path) as conn:  # type: ignore[attr-defined]
        after = str(repository.get_material(conn, material_id)["updated_at"])
    assert after != before, "标注写回后 `materials.updated_at` 必须被刷新（审计 BU5）"
