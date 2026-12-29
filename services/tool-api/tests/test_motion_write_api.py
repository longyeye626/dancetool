"""**运动数据写回端点**的契约测试（实施计划 **T24**）。

端点 `PUT /api/materials/{material_id}/motion/{member_id}` 的契约：

* **正常路径** —— 字节长度与轨长相符 → **原子**落盘 → 落盘字节**逐字节**等于请求体；
* **拒因码** —— 长度不符（400）/ 路径越界（400）/ 素材不存在（404）/
  成员不存在（404）/ 写盘失败（500）；
* **原子性** —— 写到一半失败 → **原文件逐字节不变**，**临时文件不在素材目录内**；
* **不越权** —— `member_id` 带 `../`、或包里声明的 `data` 指向素材目录之外 → **当场拒**；
* **既有端点不受影响** —— 只读的 `GET motion` / `GET package` 与 `PATCH annotations` 照常。

⚠️ **本机没有 `workspace/tool.db`** → 每个用例用 `tmp_path` **自建**工作区
（`settings` 夹具已经把 `workspace_root` 指到临时目录）→ **不碰**真实工作区。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pipeline import store as pipeline_store
from tool_api import Settings, motion_write

#: 测试里的帧数（两条轨都覆盖这 2 帧）。
FRAME_COUNT = 2
#: root 轨的 stride（3）· full 轨的 stride（77）—— **从管线取，不手抄**。
ROOT_STRIDE = 3
FULL_STRIDE = 77


def _payload(length: int, seed: int = 1) -> bytes:
    """造一段**确定**的字节（`bytes(range(n))` 在 n > 256 时会抛错）。

    :param length: 字节数
    :param seed: 起始字节值
    :returns: 字节
    """
    return bytes((seed + index) % 256 for index in range(length))


def _register_material(client: TestClient, material_payload: dict[str, str]) -> str:
    """登记一条素材（返回素材 id）。

    :param client: 测试客户端
    :param material_payload: 登记请求体
    :returns: 素材 id
    """
    response = client.post("/api/materials", json=material_payload)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _package_bytes(*, center_data: str = "motion/center.bin", include_full: bool = False) -> bytes:
    """造一份**最小可用**的素材包字节（端点只读 `choreo.tracks[]` 与 `frame_count`）。

    ⚠️ **默认这份包是 schema 合法的**（`source.kind` / `beats.eight_counts` 都给齐）
    → `PATCH annotations` 能真的落盘（那道守门要过 schema 校验）。

    :param center_data: root 轨的包内相对路径
    :param include_full: 是否额外带一条 **full 轨**（`solo`）
    :returns: 包的字节
    """
    tracks: list[dict[str, Any]] = [
        {"member_id": "center", "kind": "root", "data": center_data},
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
    include_full: bool = False,
) -> None:
    """把一份素材包 + 轨二进制写进临时工作区。

    :param settings: 运行配置
    :param material_id: 素材 id
    :param center_data: root 轨的包内相对路径
    :param include_full: 是否额外写一条 **full 轨**的二进制
    """
    material_dir = _material_dir(settings, material_id)
    (material_dir / "motion").mkdir(parents=True, exist_ok=True)
    (material_dir / "package.json").write_bytes(
        _package_bytes(center_data=center_data, include_full=include_full)
    )
    (material_dir / "motion" / "center.bin").write_bytes(b"\x00" * (FRAME_COUNT * ROOT_STRIDE * 4))
    if include_full:
        (material_dir / "motion" / "solo.bin").write_bytes(
            b"\x00" * (FRAME_COUNT * FULL_STRIDE * 4)
        )


def test_the_motion_endpoint_writes_the_bytes_atomically(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**正常落盘**：字节长度正确 → 落盘字节**逐字节**等于请求体。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    payload = _payload(FRAME_COUNT * ROOT_STRIDE * 4)

    response = client.put(
        f"/api/materials/{material_id}/motion/center",
        content=payload,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["member_id"] == "center"
    assert body["data"] == "motion/center.bin"
    assert body["bytes"] == len(payload)
    written = (_material_dir(settings, material_id) / "motion" / "center.bin").read_bytes()
    assert written == payload


def test_the_motion_endpoint_accepts_a_full_track(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**full 轨的 stride 是 77**（root 是 3 —— **不与 full 的 77 混用**）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id, include_full=True)
    payload = _payload(FRAME_COUNT * FULL_STRIDE * 4, seed=7)

    response = client.put(
        f"/api/materials/{material_id}/motion/solo",
        content=payload,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 200, response.text
    written = (_material_dir(settings, material_id) / "motion" / "solo.bin").read_bytes()
    assert written == payload


def test_a_length_that_does_not_match_the_track_length_is_refused(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**长度不符** → **400 + 拒因码**，且**原文件一个字节都不动**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    target = _material_dir(settings, material_id) / "motion" / "center.bin"
    before = target.read_bytes()

    response = client.put(
        f"/api/materials/{material_id}/motion/center",
        content=b"\x01\x02\x03",
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 400, response.text
    assert response.json()["reason"] == "motion_length_mismatch"
    assert target.read_bytes() == before


def test_an_unknown_material_is_refused(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**素材不存在** → 404 + 拒因码。

    :param client: 测试客户端
    :param material_payload: 登记请求体
    """
    _register_material(client, material_payload)
    response = client.put(
        "/api/materials/other_song__fancam__edit01/motion/center",
        content=_payload(FRAME_COUNT * ROOT_STRIDE * 4),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 404
    assert response.json()["reason"] == "material_not_found"


def test_an_unknown_member_is_refused(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**成员不存在**（不在包内 `choreo.tracks[]` 里）→ 404 + 拒因码。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    response = client.put(
        f"/api/materials/{material_id}/motion/nobody",
        content=_payload(FRAME_COUNT * ROOT_STRIDE * 4),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 404
    assert response.json()["reason"] == "material_member_not_found"


def test_a_member_id_that_tries_to_escape_the_material_directory_is_refused(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**不越权**：`member_id` 里带 `../` → **当场拒**（路径只由包内容推导）。

    ⚠️ **为什么在落盘层测**：HTTP 层的路径参数**装不下**一个带 `/` 的 id
    （框架会先把它归一化 → 根本到不了这条路由）→ 真正承重的是**落盘层**：
    它只认包内 `choreo.tracks[]` 的 `member_id` → 别的 id 一律拒。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    with pytest.raises(motion_write.MotionWriteError) as info:
        motion_write.write_motion_bytes(
            settings.workspace_root,
            material_id,
            "../../escape",
            _payload(FRAME_COUNT * ROOT_STRIDE * 4),
        )
    assert info.value.reason == "material_member_not_found"
    # ⚠️ **不许**在工作区里留下任何越界文件。
    assert not (settings.workspace_root / "escape.bin").exists()
    assert not (settings.workspace_root / "materials" / "escape.bin").exists()


def test_a_track_path_that_points_outside_the_material_directory_is_refused(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**不越权**：包里声明的 `data` 指向素材目录之外 → **400 + 拒因码**，不落盘。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id, center_data="../../escape.bin")
    response = client.put(
        f"/api/materials/{material_id}/motion/center",
        content=_payload(FRAME_COUNT * ROOT_STRIDE * 4),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 400, response.text
    assert response.json()["reason"] == "motion_path_escape"
    assert not (settings.workspace_root / "escape.bin").exists()


def test_a_write_that_fails_halfway_leaves_the_original_file_untouched(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**原子性**：替换这一步失败 → **原文件逐字节不变**，且**临时文件不在素材目录内**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    :param monkeypatch: pytest 的 monkeypatch
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    target = _material_dir(settings, material_id) / "motion" / "center.bin"
    before = target.read_bytes()

    def boom(source: Path, _target: Path) -> None:
        """替换失败（故障注入探针）。"""
        raise OSError("替换失败（故障注入探针）")

    monkeypatch.setattr(pipeline_store, "_replace", boom)
    response = client.put(
        f"/api/materials/{material_id}/motion/center",
        content=_payload(FRAME_COUNT * ROOT_STRIDE * 4, seed=7),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 500
    assert response.json()["reason"] == "motion_write_failed"
    # ⚠️ **原文件逐字节不变**。
    assert target.read_bytes() == before
    # ⚠️ **临时文件不在素材目录内**（它落在专用临时目录 `workspace/.tmp/`）。
    material_dir = _material_dir(settings, material_id)
    assert sorted(path.name for path in material_dir.rglob("*.tmp")) == []
    assert (settings.workspace_root / ".tmp").is_dir()
    # ⚠️ **临时目录里也不留残骸**（清理失败才留 → 那时拒因正文会点名它）。
    assert sorted(path.name for path in (settings.workspace_root / ".tmp").iterdir()) == []


def test_the_read_only_endpoints_are_not_affected(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**既有端点不受影响**：只读的 `GET motion` / `GET package` 与 `PATCH annotations` 照常。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    payload = _payload(FRAME_COUNT * ROOT_STRIDE * 4)
    put_response = client.put(
        f"/api/materials/{material_id}/motion/center",
        content=payload,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert put_response.status_code == 200, put_response.text

    motion = client.get(f"/api/materials/{material_id}/motion/center")
    assert motion.status_code == 200
    assert motion.content == payload

    package = client.get(f"/api/materials/{material_id}/package")
    assert package.status_code == 200
    assert json.loads(package.content)["id"] == "sample_song__fancam__edit01"

    annotations = client.patch(
        f"/api/materials/{material_id}/annotations",
        json={"cues": [{"t": 0.5, "type": "cue"}]},
    )
    assert annotations.status_code == 200, annotations.text


def test_the_temporary_file_is_written_outside_the_material_directory(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**临时文件不在素材目录内**（审计 **BT2 · P3**）。

    ⚠️ **为什么承重**：素材目录有守卫（`find_disallowed_artifacts`）→ 目录里出现
    **认不出的**文件（`center.bin.XXXX.tmp`）→ **整条素材被判废**
    （导不进去 / 发不出去）→ 一条素材白做。
    → 临时文件必须落**专用临时目录** `workspace/.tmp/`（同文件系统 → `os.replace` 仍原子）。

    ⚠️ **反例**：把临时目录改回素材目录内（`tmp_dir=target.parent`）→ 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    :param monkeypatch: pytest 的 monkeypatch
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    material_dir = _material_dir(settings, material_id).resolve()
    captured: list[Path] = []

    def boom(source: Path, _target: Path) -> None:
        """替换失败（故障注入探针 · **顺带抓住临时文件的落点**）。

        :param source: 源文件（临时文件）
        :param _target: 目标文件
        :raises OSError: 总是
        """
        captured.append(source.resolve())
        raise OSError("替换失败（故障注入探针）")

    monkeypatch.setattr(pipeline_store, "_replace", boom)
    response = client.put(
        f"/api/materials/{material_id}/motion/center",
        content=_payload(FRAME_COUNT * ROOT_STRIDE * 4, seed=7),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 500, response.text
    assert response.json()["reason"] == "motion_write_failed"
    assert captured, "没有抓到临时文件 → 探针没打对位置"
    temporary = captured[0]
    assert material_dir not in temporary.parents, (
        f"临时文件落在素材目录内：{temporary}"
        "（审计 BT2：素材目录守卫会把它判成「无法判定的文件」→ 整条素材判废）"
    )
    assert temporary.parent == (settings.workspace_root / pipeline_store.TMP_DIR_NAME).resolve(), (
        f"临时文件不在专用临时目录内：{temporary}（审计 BT2）"
    )


def test_a_leftover_temporary_file_is_named_in_the_rejection_detail(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**清理失败不许静默**：残留的临时文件名**必须**出现在拒因正文里（审计 **BT2**）。

    ⚠️ **为什么承重**：此前清理失败被 `contextlib.suppress(OSError)` **吞掉**
    → 残留文件**无人知道** → 清理责任**无人认领** → 专用临时目录越积越多。
    → 现在：清理失败**重试一次** → 仍失败 → 抛错并**点名残留文件**。

    ⚠️ **反例**：把 `AtomicWriteError.leftover` 从拒因正文里去掉 → 本用例**红**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    :param monkeypatch: pytest 的 monkeypatch
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)

    def boom(_path: Path) -> None:
        """删除失败（故障注入探针）。

        :param _path: 待删文件
        :raises OSError: 总是
        """
        raise OSError("删除失败（故障注入探针）")

    def boom_replace(_source: Path, _target: Path) -> None:
        """替换失败（故障注入探针 · **先失败**才有清理这一步）。

        :param _source: 源文件（临时文件）
        :param _target: 目标文件
        :raises OSError: 总是
        """
        raise OSError("替换失败（故障注入探针）")

    # ⚠️ **顺序**：先让**替换**失败 → 才会走**清理**这一步 → 清理再失败 → 才有残留。
    monkeypatch.setattr(pipeline_store, "_replace", boom_replace)
    monkeypatch.setattr(pipeline_store, "_unlink", boom)
    response = client.put(
        f"/api/materials/{material_id}/motion/center",
        content=_payload(FRAME_COUNT * ROOT_STRIDE * 4, seed=7),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 500, response.text
    body = response.json()
    assert body["reason"] == "motion_write_failed"
    leftovers = sorted((settings.workspace_root / pipeline_store.TMP_DIR_NAME).iterdir())
    assert leftovers, "临时文件本该残留（删除被注入了失败）"
    assert leftovers[0].name in body["detail"], (
        "拒因正文必须点名残留的临时文件名（审计 BT2：清理失败不许静默）"
        f" —— detail = {body['detail']!r}"
    )
