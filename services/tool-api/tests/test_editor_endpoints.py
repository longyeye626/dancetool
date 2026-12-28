"""**编辑台只读端点**的契约测试（实施计划 **T22**）。

三个端点（`package` / `motion` / `proxy`）的契约：

* **正常路径** —— 包原样返回 / 轨二进制原样返回 / 代理视频流式返回；
* **拒因码** —— 素材不存在 / 包不在位 / 成员不存在 / 轨文件不在位 / 源视频不可用；
* **目录穿越** —— 包里声明的 `data` 指向素材目录之外 → **当场拒**。

⚠️ **本机没有 `workspace/tool.db`** → 每个用例用 `tmp_path` **自建**工作区
（`settings` 夹具已经把 `workspace_root` 指到临时目录）→ **不碰**真实工作区。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from tool_api import Settings, db, repository

#: 测试用的作业 id（**符合** `jobs.id` 的字符集）。
JOB_ID = "job_20261227T120000Z_abcdef"


def _register_material(client: TestClient, material_payload: dict[str, str]) -> str:
    """登记一条素材（返回素材 id）。

    :param client: 测试客户端
    :param material_payload: 登记请求体
    :returns: 素材 id
    """
    response = client.post("/api/materials", json=material_payload)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _package_bytes(*, data: str = "motion/center.bin") -> bytes:
    """造一份**最小可用**的素材包字节（端点只读 `choreo.tracks[]`）。

    :param data: 轨的包内相对路径
    :returns: 包的字节
    """
    package: dict[str, Any] = {
        "schema_version": 1,
        "id": "sample_song__fancam__edit01",
        "song": {"version_type": "fancam"},
        "source": {"url": "https://example.com/sample-source", "kind": "url", "license": "owned"},
        "beats": {"bpm": 120.0, "offset": 0.0, "beats": [0.0], "downbeats": [0.0]},
        "choreo": {
            "fps": 30,
            "frame_count": 2,
            "tracks": [{"member_id": "center", "kind": "root", "data": data}],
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
    settings: Settings, material_id: str, *, data: str = "motion/center.bin"
) -> bytes:
    """把一份素材包 + 它的轨二进制写进临时工作区。

    :param settings: 运行配置
    :param material_id: 素材 id
    :param data: 轨的包内相对路径
    :returns: 包的字节
    """
    raw = _package_bytes(data=data)
    material_dir = _material_dir(settings, material_id)
    (material_dir / "motion").mkdir(parents=True, exist_ok=True)
    (material_dir / "package.json").write_bytes(raw)
    (material_dir / "motion" / "center.bin").write_bytes(b"\x00\x00\x80\x3f")
    return raw


def test_the_package_endpoint_returns_the_package_bytes_verbatim(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**包原样返回**（逐字节相同 —— 不重新序列化）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    raw = _write_package(settings, material_id)
    response = client.get(f"/api/materials/{material_id}/package")
    assert response.status_code == 200, response.text
    assert response.content == raw


def test_the_package_endpoint_refuses_an_unknown_material(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**素材不存在** → 404 + 拒因码（**不是**空包）。

    :param client: 测试客户端
    :param material_payload: 登记请求体
    """
    _register_material(client, material_payload)
    response = client.get("/api/materials/other_song__fancam__edit01/package")
    assert response.status_code == 404
    assert response.json()["reason"] == "material_not_found"


def test_the_package_endpoint_reports_a_missing_package(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**包不在位**（登记了素材但还没组包）→ 404 + 拒因码。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    assert not (_material_dir(settings, material_id) / "package.json").exists()
    response = client.get(f"/api/materials/{material_id}/package")
    assert response.status_code == 404
    assert response.json()["reason"] == "material_package_missing"


def test_the_motion_endpoint_returns_the_track_bytes(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**轨二进制原样返回**（`application/octet-stream`）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    response = client.get(f"/api/materials/{material_id}/motion/center")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.content == b"\x00\x00\x80\x3f"


def test_the_motion_endpoint_refuses_an_unknown_member(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**成员不存在** → 404 + 拒因码。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    _write_package(settings, material_id)
    response = client.get(f"/api/materials/{material_id}/motion/nobody")
    assert response.status_code == 404
    assert response.json()["reason"] == "material_member_not_found"


def test_the_motion_endpoint_reports_a_missing_track_file(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**轨文件不在位**（包里有、文件没有）→ 404 + 拒因码。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    raw = _package_bytes(data="motion/gone.bin")
    material_dir = _material_dir(settings, material_id)
    material_dir.mkdir(parents=True, exist_ok=True)
    (material_dir / "package.json").write_bytes(raw)
    response = client.get(f"/api/materials/{material_id}/motion/center")
    assert response.status_code == 404
    assert response.json()["reason"] == "material_motion_missing"


def test_the_motion_endpoint_refuses_a_path_that_escapes_the_material_directory(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**目录穿越**（包里的 `data` 指向素材目录之外）→ 当场拒。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    material_dir = _material_dir(settings, material_id)
    material_dir.mkdir(parents=True, exist_ok=True)
    secret = settings.workspace_root / "secret.bin"
    secret.write_bytes(b"top-secret")
    (material_dir / "package.json").write_bytes(_package_bytes(data="../secret.bin"))
    response = client.get(f"/api/materials/{material_id}/motion/center")
    assert response.status_code == 400
    assert response.json()["reason"] == "material_motion_missing"


def test_the_proxy_endpoint_streams_the_proxy_video(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**代理视频流式返回**（**只**从 `jobs/<job_id>/proxy.mp4` 取）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    with db.session(settings.db_path) as conn:
        repository.create_job(
            conn,
            job_id=JOB_ID,
            title="导入",
            source_kind="local",
            source="/tmp/source.mp4",
            queue="inference",
            out_dir=f"jobs/{JOB_ID}",
            now="2026-12-27T12:00:00+00:00",
            material_id=material_id,
        )
    job_dir = settings.workspace_root / "jobs" / JOB_ID
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "proxy.mp4").write_bytes(b"fake-proxy-bytes")
    response = client.get(f"/api/materials/{material_id}/proxy")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "video/mp4"
    assert response.content == b"fake-proxy-bytes"


def test_the_proxy_endpoint_refuses_when_the_job_products_are_gone(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**作业产物已清理** → 404 + 拒因码（源视频不可用）。

    :param client: 测试客户端
    :param settings: 运行配置
    :param material_payload: 登记请求体
    """
    material_id = _register_material(client, material_payload)
    response = client.get(f"/api/materials/{material_id}/proxy")
    assert response.status_code == 404
    body = response.json()
    assert body["reason"] == "material_proxy_unavailable"
    assert "源视频不可用" in body["detail"]
