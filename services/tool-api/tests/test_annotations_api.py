"""**标注写回端点**的契约测试（实施计划 **T23**）。

端点：PATCH /api/materials/{material_id}/annotations。

契约：

* **正常路径** —— patch 文档**合并进素材包**（落盘）· 合并后**过 schema 契约** ·
  落盘后再读**内容一致**；
* **拒因码** —— 素材不存在 / 包不在位 / 不认识的键 / 越界值 / 非单调 / 自相矛盾 /
  合并后不合契约；
* **不越权** —— 请求体**不能指定路径**（只写这一个素材的 package.json）·
  **校验不过就不落盘**（包里还是原来那份）。

⚠️ **本机没有真实的 workspace/tool.db** → 每个用例用 tmp_path **自建**工作区
（settings 夹具已经把 workspace_root 指到临时目录）→ **不碰**真实工作区。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pipeline.assemble import validate_package
from tool_api import Settings, annotation_write

#: 测试用的素材 id（**符合** id 的格式约束）。
MATERIAL_ID = "sample_song__fancam__edit01"


def _register_material(client: TestClient, material_payload: dict[str, str]) -> str:
    """登记一条素材（返回素材 id）。

    :param client: 测试客户端
    :param material_payload: 登记请求体
    :returns: 素材 id
    """
    response = client.post("/api/materials", json=material_payload)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _valid_package() -> dict[str, Any]:
    """造一份**满足 schema 契约**的素材包（写回端点要过 validate_package）。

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


def _write_package(
    settings: Settings, package: dict[str, Any] | None = None, material_id: str = MATERIAL_ID
) -> Path:
    """把一份素材包写进临时工作区（**返回 package.json 的路径**）。

    :param settings: 运行配置
    :param package: 包对象（缺省 = 一份合法包）
    :param material_id: 素材 id
    :returns: package.json 的路径
    """
    material_dir = _material_dir(settings, material_id)
    material_dir.mkdir(parents=True, exist_ok=True)
    path = material_dir / "package.json"
    path.write_text(json.dumps(package if package is not None else _valid_package(), indent=2))
    return path


def _read_package(settings: Settings, material_id: str = MATERIAL_ID) -> dict[str, Any]:
    """读回临时工作区里的素材包。

    :param settings: 运行配置
    :param material_id: 素材 id
    :returns: 包对象
    """
    raw = (_material_dir(settings, material_id) / "package.json").read_bytes()
    parsed: dict[str, Any] = json.loads(raw.decode("utf-8"))
    return parsed


def test_the_section_labels_endpoint_serves_the_schema_vocabulary(
    client: TestClient,
) -> None:
    """**段落标签取值机**来自 schema（**前端不许自带一份**）。

    :param client: 测试客户端
    """
    response = client.get("/api/section-labels")
    assert response.status_code == 200, response.text
    assert response.json() == [
        "intro",
        "verse",
        "pre_chorus",
        "chorus",
        "post_chorus",
        "bridge",
        "dance_break",
        "outro",
    ]


def test_the_annotations_endpoint_merges_the_patch_into_the_package(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**正常落盘**：patch 合并进素材包 → 落盘 → 落盘后**过 schema 契约**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings)
    response = client.patch(
        f"/api/materials/{material_id}/annotations",
        json={"sections": [{"label": "intro", "start": 0.0, "end": 1.5}]},
    )
    assert response.status_code == 200, response.text
    stored = _read_package(settings)
    assert stored["annotations"]["sections"] == [{"label": "intro", "start": 0.0, "end": 1.5}]
    # ⚠️ **合并后的包必须仍然满足契约**（复用组包侧那一份校验）。
    validate_package(stored)


def test_the_annotations_endpoint_keeps_the_blocks_it_does_not_touch(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**列出的键整块替换**；没列的键**原样保留**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings)
    response = client.patch(
        f"/api/materials/{material_id}/annotations",
        json={"cues": [{"t": 0.5, "type": "cue", "note": "半拍"}]},
    )
    assert response.status_code == 200, response.text
    stored = _read_package(settings)
    assert stored["annotations"]["cues"] == [{"t": 0.5, "type": "cue", "note": "半拍"}]
    # ⚠️ **拍点那一块没被碰过**（整块替换 ≠ 整包替换）。
    assert stored["beats"]["beats"] == [0.0, 0.5, 1.0, 1.5]
    assert stored["beats"]["downbeats"] == [0.0, 1.0]


def test_the_annotations_endpoint_can_clear_the_point_part(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**取消招牌动作**（point_part 传 null）→ 落盘后那一块**没有**了。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    package = _valid_package()
    package["annotations"] = {"point_part": {"start": 0.0, "end": 1.0}}
    _write_package(settings, package)
    response = client.patch(f"/api/materials/{material_id}/annotations", json={"point_part": None})
    assert response.status_code == 200, response.text
    stored = _read_package(settings)
    assert "point_part" not in stored.get("annotations", {})


def test_the_annotations_endpoint_refuses_an_unknown_material(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**素材不存在** → 404 + 拒因码（**不落盘**）。

    :param client: 测试客户端
    :param material_payload: 登记请求体
    """
    _register_material(client, material_payload)
    response = client.patch(
        "/api/materials/other_song__fancam__edit01/annotations",
        json={"cues": []},
    )
    assert response.status_code == 404
    assert response.json()["reason"] == "material_not_found"


def test_the_annotations_endpoint_reports_a_missing_package(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**素材包不在位**（登记了素材但还没组包）→ 404 + 拒因码。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    assert not (_material_dir(settings, material_id) / "package.json").exists()
    response = client.patch(f"/api/materials/{material_id}/annotations", json={"cues": []})
    assert response.status_code == 404
    assert response.json()["reason"] == "material_package_missing"


def test_the_annotations_endpoint_refuses_an_unknown_field(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**不认识的键**（拼错字段名）→ 400 + 拒因码（**不许静默丢掉**）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    path = _write_package(settings)
    before = path.read_bytes()
    response = client.patch(
        f"/api/materials/{material_id}/annotations",
        json={"sectionz": [{"label": "intro", "start": 0.0, "end": 1.0}]},
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "annotations_unknown_field"
    assert path.read_bytes() == before


def test_the_annotations_endpoint_refuses_a_path_in_the_payload(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**不越权**：请求体**不能指定路径** → 400 + 拒因码 + **没有落盘**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    path = _write_package(settings)
    before = path.read_bytes()
    response = client.patch(
        f"/api/materials/{material_id}/annotations",
        json={"package_path": "../../evil/package.json"},
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "annotations_unknown_field"
    assert path.read_bytes() == before
    assert not (settings.workspace_root / "evil").exists()


def test_the_annotations_endpoint_refuses_non_monotonic_beats(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**非单调的拍点** → 400 + 拒因码（**不落盘**）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    path = _write_package(settings)
    before = path.read_bytes()
    response = client.patch(
        f"/api/materials/{material_id}/annotations",
        json={"beats": [0.0, 1.0, 0.5]},
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "annotations_invalid_payload"
    assert path.read_bytes() == before


def test_the_annotations_endpoint_refuses_an_out_of_range_value(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**越界值**（负的秒数）→ 400 + 拒因码（**不落盘**）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    path = _write_package(settings)
    before = path.read_bytes()
    response = client.patch(
        f"/api/materials/{material_id}/annotations",
        json={"sections": [{"label": "intro", "start": -1.0, "end": 1.0}]},
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "annotations_invalid_payload"
    assert path.read_bytes() == before


def test_the_annotations_endpoint_refuses_an_unknown_section_label(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**段落标签不在枚举内** → 400 + 拒因码（**不许另立一套**）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    path = _write_package(settings)
    before = path.read_bytes()
    response = client.patch(
        f"/api/materials/{material_id}/annotations",
        json={"sections": [{"label": "prechorus", "start": 0.0, "end": 1.0}]},
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "annotations_invalid_payload"
    assert path.read_bytes() == before


def test_the_annotations_endpoint_refuses_a_downbeat_outside_the_beats(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**强拍不在拍点里**（⑫）→ 400 + 拒因码（**自相矛盾**）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    path = _write_package(settings)
    before = path.read_bytes()
    response = client.patch(
        f"/api/materials/{material_id}/annotations",
        json={"downbeats": [0.25]},
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "annotations_inconsistent"
    assert path.read_bytes() == before


def test_the_annotations_endpoint_refuses_a_facing_override_of_an_unknown_member(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**朝向覆盖指向不存在的成员** → 400 + 拒因码。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    path = _write_package(settings)
    before = path.read_bytes()
    response = client.patch(
        f"/api/materials/{material_id}/annotations",
        json={
            "facing_overrides": [
                {"member_id": "nobody", "start": 0.0, "end": 1.0, "reason": "manual_flip"}
            ]
        },
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "annotations_inconsistent"
    assert path.read_bytes() == before


def test_the_annotations_endpoint_does_not_write_an_invalid_merged_package(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**合并后包不合法** → 422 + 拒因码 → **包里还是原来那份**（不落盘）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    broken = _valid_package()
    # ⚠️ **帧率 0 违反契约**（fps ≥ 1）→ 合并后仍然不合法。
    broken["choreo"]["fps"] = 0
    path = _write_package(settings, broken)
    before = path.read_bytes()
    response = client.patch(
        f"/api/materials/{material_id}/annotations",
        json={"cues": [{"t": 0.5, "type": "cue"}]},
    )
    assert response.status_code == 422
    assert response.json()["reason"] == "annotations_package_rejected"
    assert path.read_bytes() == before


def test_the_annotations_endpoint_stores_the_edited_beats_and_eight_counts(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**改拍点时间** → 拍点与 8 拍组一起落盘（**组由首末拍点时间重算**）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings)
    response = client.patch(
        f"/api/materials/{material_id}/annotations",
        json={
            "beats": [0.0, 0.55, 1.0, 1.5],
            "eight_counts": [
                {"index": 1, "start": 0.0, "end": 1.0, "beat_start": 0, "beat_end": 1}
            ],
        },
    )
    assert response.status_code == 200, response.text
    stored = _read_package(settings)
    assert stored["beats"]["beats"] == [0.0, 0.55, 1.0, 1.5]
    assert stored["beats"]["eight_counts"][0]["end"] == 1.0
    validate_package(stored)


#: **前端产物夹具**（**前端与后端共用同一份** → 端到端约束）。
#: ⚠️ **谁产的**：工具端前端 `tool-web/src/editor/timeline-edit.ts` 的 `toPatch()`
#:   （拖第 2 组首拍 = 第 8 拍 · 那一拍**是强拍**）→
#:   `tool-web/test/editor-timeline-edit.test.ts` 断言前端产出与本文件**逐字一致**
#:   → 本文件再把它**原样**打给真后端 → 两端被同一份钉住。
FRONTEND_PATCH_FIXTURE: Path = Path(__file__).parent / "fixtures" / "frontend_beat_drag_patch.json"


def _frontend_patch() -> dict[str, Any]:
    """读**前端产物**夹具（拖拍点 → 写回后端的 patch 文档）。

    :returns: patch 文档
    """
    return json.loads(FRONTEND_PATCH_FIXTURE.read_text(encoding="utf-8"))


def _material_dir_entries(settings: Settings, material_id: str = MATERIAL_ID) -> list[str]:
    """素材目录里的**文件**名清单（查临时文件有没有被清理干净）。

    ⚠️ **只列文件**（不含目录）：素材登记会建一个 `license/` 目录
    → 列目录的话断言就不该写死「只有一个文件」。

    :param settings: 运行配置
    :param material_id: 素材 id
    :returns: 文件名清单（已排序）
    """
    return sorted(
        item.name for item in _material_dir(settings, material_id).iterdir() if item.is_file()
    )


def test_the_annotations_endpoint_writes_the_package_atomically(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**替换那一步失败 → 原文件逐字节不变**（原子写 · 审计 **BS1 · P2**）。

    ⚠️ **探针形态**：数据**已落临时文件**、**替换**这一步失败 →
      ① 原文件**一个字节都没变**（不是半截）·
      ② **临时文件被清理**（不许在素材目录里留半截文件）·
      ③ 响应**带拒因码**（500 · `annotations_write_failed`）—— 不许再出现裸 500。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    :param monkeypatch: 故障注入接缝
    """
    material_id = _register_material(client, material_payload)
    path = _write_package(settings)
    before = path.read_bytes()

    def boom(source: Path, target: Path) -> None:
        """替换失败（故障注入探针）。"""
        raise OSError("替换失败（故障注入探针）")

    monkeypatch.setattr(annotation_write, "_replace", boom)
    response = client.patch(
        f"/api/materials/{material_id}/annotations",
        json={"cues": [{"t": 0.5, "type": "cue"}]},
    )
    assert response.status_code == 500
    assert response.json()["reason"] == "annotations_write_failed"
    assert path.read_bytes() == before
    assert _material_dir_entries(settings, material_id) == ["package.json"]


def test_the_annotations_endpoint_survives_a_half_written_package(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**写到一半失败 → 原文件逐字节不变**（审计 **BS1** 的**原探针形态**）。

    ⚠️ **探针形态**：`Path.write_bytes` **写一半后抛 OSError**
      （审计 §0.90.6 的原探针）→ 原文件**不得**被截断
      （截断 = 该素材包**此后解析全废**）· 临时文件**必被清理** · 响应**带拒因码**。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    :param monkeypatch: 故障注入接缝
    """
    material_id = _register_material(client, material_payload)
    path = _write_package(settings)
    before = path.read_bytes()

    def boom(self: Path, data: bytes) -> int:
        """写一半就失败（故障注入探针）。"""
        with open(self, "wb") as handle:
            handle.write(data[: len(data) // 2])
        raise OSError("磁盘满了（故障注入探针）")

    monkeypatch.setattr(Path, "write_bytes", boom)
    response = client.patch(
        f"/api/materials/{material_id}/annotations",
        json={"cues": [{"t": 0.5, "type": "cue"}]},
    )
    assert response.status_code == 500
    assert response.json()["reason"] == "annotations_write_failed"
    assert path.read_bytes() == before
    assert _material_dir_entries(settings, material_id) == ["package.json"]


def test_the_annotations_endpoint_accepts_the_frontend_beat_drag_patch(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**前端产物 → 真后端 200**（审计 **BS2 · P2** 的端到端）。

    ⚠️ **夹具是前端产的**（前端用例断言 `toPatch()` 的输出与它**逐字一致**）
      → 这里把它**原样**打给真后端 → 两端被同一份钉住。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings)
    response = client.patch(f"/api/materials/{material_id}/annotations", json=_frontend_patch())
    assert response.status_code == 200, response.text
    stored = _read_package(settings)
    beats = stored["beats"]["beats"]
    downbeats = stored["beats"]["downbeats"]
    groups = stored["beats"]["eight_counts"]
    # ⚠️ **强拍必须是拍点里的一项**（⑫ · 写入侧的 sanity check）→ 前端算对了。
    assert all(moment in beats for moment in downbeats)
    # ⚠️ **一组的 end = 末拍之后那一拍的时间**（schema 语义）→ 落盘的包**自洽**。
    for group in groups:
        boundary = group["beat_end"] + 1
        expected = (
            beats[boundary]
            if boundary < len(beats)
            else beats[group["beat_end"]] + 60 / stored["beats"]["bpm"]
        )
        assert group["end"] == expected
    # ⚠️ **相邻两组的边界必须接上**（组1.end == 组2.start）→ 不许留陈旧值。
    assert groups[0]["end"] == groups[1]["start"]
    validate_package(stored)


def test_the_annotations_endpoint_refuses_a_patch_whose_downbeats_drift_from_the_beats(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**强拍没跟着拍点走** → 400 + 拒因码（**后端不许放松** · 审计 **BS2**）。

    ⚠️ **这就是修好前端之前那一拖的产物** → 后端**当场拒**（原文件逐字节不变）
      → 落盘的包**永远**自洽（⑫ 恒成立）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    path = _write_package(settings)
    before = path.read_bytes()
    response = client.patch(
        f"/api/materials/{material_id}/annotations",
        json={"beats": [0.1, 0.5, 1.0, 1.5], "downbeats": [0.0, 1.0]},
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "annotations_inconsistent"
    assert path.read_bytes() == before
