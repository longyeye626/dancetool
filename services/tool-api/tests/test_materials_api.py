"""**素材路由**（登记 / 列 / 看 / 状态位 / **批量下架**）。

⚠️ **本文件守的是 §5 许可与法务红线**：

* **审核字段必填**（`AGENTS.md` §5.4）→ 缺任一 → **拒绝登记**（**不是警告**）；
* **`license == "unknown"` 不许**进可发布状态；
* **授权凭证落盘**必须走 `pipeline.store.attach_license()`（**唯一执行点** · 审计 **AN5**）
  → 凭证落 `materials/<id>/license/` → **包内只记相对路径**、**不进 CDN**。
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pipeline.store import Workspace
from tool_api import Settings
from tool_api.models import MaterialRegister


def test_the_material_registration_requires_every_review_field(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**审核字段缺一 → 拒绝登记**（**拒绝型**：逐个字段各来一次）。

    ⚠️ `AGENTS.md` §5.4「今天不记两年后补不上」→ 缺字段**当场拒绝**。
    """
    for field in (
        "source_url",
        "license",
        "license_evidence_filename",
        "license_evidence_base64",
        "reviewer",
        "reviewed_at",
        "source_captured_at",
    ):
        payload: dict[str, Any] = dict(material_payload)
        payload.pop(field)
        response = client.post("/api/materials", json=payload)
        assert response.status_code == 422, f"缺 {field} 竟然登记成功了"
        assert client.get(f"/api/materials/{material_payload['id']}").status_code == 404


def test_the_material_registration_refuses_an_unknown_license(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**许可未知 → 拒绝登记**（不许带着 `unknown` 进库）。"""
    payload = dict(material_payload)
    payload["license"] = "unknown"
    response = client.post("/api/materials", json=payload)
    assert response.status_code == 422, response.text
    assert client.get(f"/api/materials/{material_payload['id']}").status_code == 404


def test_the_material_registration_writes_the_license_evidence_through_the_pipeline_store(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**凭证落盘**走 `pipeline.store.attach_license()`（**唯一执行点** · 审计 AN5）。

    ⚠️ **反例**：把凭证写成**别的路径**（比如 `jobs/` 或素材目录根）→ 这条立刻变红。
    """
    response = client.post("/api/materials", json=material_payload)
    assert response.status_code == 201, response.text
    material = response.json()

    content = base64.b64decode(material_payload["license_evidence_base64"])
    evidence = (
        settings.workspace_root
        / "materials"
        / material_payload["id"]
        / "license"
        / material_payload["license_evidence_filename"]
    )
    assert evidence.is_file(), "凭证实体没落在 materials/<id>/license/ 下"
    assert evidence.read_bytes() == content

    # 库里只记**包内相对路径**（不是绝对路径、不带盘符）。
    assert (
        material["license_evidence"] == f"license/{material_payload['license_evidence_filename']}"
    )
    assert not Path(material["license_evidence"]).is_absolute()
    assert ":" not in material["license_evidence"]

    # 素材目录 = 工作区相对路径；凭证**不进**素材目录根（只进 license/ 子目录）。
    assert material["path"] == f"materials/{material_payload['id']}"
    material_dir = settings.workspace_root / "materials" / material_payload["id"]
    assert not (material_dir / material_payload["license_evidence_filename"]).exists()


def test_the_license_evidence_never_lands_in_the_jobs_directory(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**凭证不进 `jobs/`**（`AGENTS.md` §5.4：jobs 用完即删 → 追溯链会断）。"""
    client.post("/api/materials", json=material_payload)
    jobs_root = settings.workspace_root / "jobs"
    offenders = list(jobs_root.rglob("license")) if jobs_root.exists() else []
    assert offenders == []


def test_the_material_status_can_be_moved_to_published(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**发布**（状态位 `published` · §5 规则 5 的下架能力依赖它）。"""
    client.post("/api/materials", json=material_payload)
    response = client.patch(
        f"/api/materials/{material_payload['id']}/status", json={"status": "published"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "published"
    assert response.json()["published_at"] is not None


def test_a_material_with_an_unknown_license_can_never_be_published(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**许可未知 → 不许发布**（即使绕过登记那一层）。

    ⚠️ **反例**：把库里那条素材的 `license` 改成 `unknown` → 发布必须被拒。
    """
    client.post("/api/materials", json=material_payload)
    settings = client.app.state.settings  # type: ignore[attr-defined]
    from tool_api import db

    with db.session(settings.db_path) as conn:
        conn.execute(
            "UPDATE materials SET license = 'unknown' WHERE id = ?", (material_payload["id"],)
        )
    response = client.patch(
        f"/api/materials/{material_payload['id']}/status", json={"status": "published"}
    )
    assert response.status_code == 409, response.text
    assert "unknown" in response.json()["detail"]


def test_the_batch_takedown_marks_every_listed_material(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**批量下架**（`AGENTS.md` §5 规则 5「必须支持下架」+ 批量能力）。"""
    client.post("/api/materials", json=material_payload)
    second = dict(material_payload)
    second["id"] = "sample_song__fancam__edit02"
    client.post("/api/materials", json=second)

    response = client.post(
        "/api/materials/takedown", json={"ids": [material_payload["id"], second["id"]]}
    )
    assert response.status_code == 200, response.text
    assert response.json()["count"] == 2
    for material_id in (material_payload["id"], second["id"]):
        assert client.get(f"/api/materials/{material_id}").json()["status"] == "taken_down"


def test_the_takedown_of_an_unknown_material_is_refused(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**下架不存在的素材 → 404**（不许静默跳过）。"""
    response = client.post("/api/materials/takedown", json={"ids": ["no_such__song__edit01"]})
    assert response.status_code == 404


def test_the_material_list_can_be_filtered(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**素材列表筛选**（状态 / 版本类型 / 关键词）。"""
    client.post("/api/materials", json=material_payload)
    assert len(client.get("/api/materials", params={"status": "draft"}).json()) == 1
    assert len(client.get("/api/materials", params={"version_type": "fancam"}).json()) == 1
    assert len(client.get("/api/materials", params={"q": "sample_song"}).json()) == 1
    assert client.get("/api/materials", params={"q": "别的歌"}).json() == []


@pytest.mark.parametrize(
    "bad_id", ["Sample_Song__fancam__edit01", "sample__fancam", "sample song__x__edit01"]
)
def test_a_material_id_that_breaks_the_naming_rule_is_refused(
    client: TestClient, material_payload: dict[str, str], bad_id: str
) -> None:
    """**素材 id 必须守命名规范**（`AGENTS.md` §6：`song_slug__version_type__editNN`）。"""
    payload = dict(material_payload)
    payload["id"] = bad_id
    response = client.post("/api/materials", json=payload)
    assert response.status_code == 400, response.text


def test_the_registration_model_requires_the_capture_date() -> None:
    """**契约层也必填「获取日期」**（审计 **BA2** · 第一层防御）。

    ⚠️ **反例**：把 `MaterialRegister.source_captured_at` 改回「可省」→ 本用例**红**
    （仓储层那层仍在守 → 只拆一层时 API 行为不变 → **属双层防御** → 本用例把**那一层**钉住）。
    """
    field = MaterialRegister.model_fields["source_captured_at"]
    assert field.is_required(), "「获取日期」在契约层必须必填（AGENTS.md §5 规则 4）"


def test_the_batch_takedown_is_atomic(client: TestClient, material_payload: dict[str, str]) -> None:
    """**批量下架是原子的**（审计 **BA1** · P2）：混一个不存在的 id → **库里一条都不许改**。

    ⚠️ **反例**：把事务去掉（逐条改、遇到不存在就抛）→ **第 1 条已经落库**
    → 接口回 404（像「什么都没变」）→ **没下架的那条继续对外可见** → 本用例**红**。
    """
    client.post("/api/materials", json=material_payload)
    second = dict(material_payload)
    second["id"] = "sample_song__fancam__edit02"
    client.post("/api/materials", json=second)

    response = client.post(
        "/api/materials/takedown",
        json={"ids": [material_payload["id"], "no_such__song__edit01"]},
    )
    assert response.status_code == 404, response.text
    detail = response.json()["detail"]
    assert "no_such__song__edit01" in detail, "失败明细里必须逐条列出失败的 id"
    for material_id in (material_payload["id"], second["id"]):
        assert client.get(f"/api/materials/{material_id}").json()["status"] == "draft", (
            "整批失败却改了库 → 报告与事实不符（审计 BA1）"
        )


def test_the_repository_refuses_a_registration_without_the_capture_date(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**仓储层也拒「缺获取日期」**（审计 **BA2** · 第二层防御）。

    ⚠️ **反例**：把仓储层的审核字段检查去掉 → 本用例**红**（API 层那层此时还在 → 属双层防御）。
    """
    from tool_api import db
    from tool_api.repository import ReviewFieldMissingError, register_material

    workspace = Workspace(root=settings.workspace_root)
    with pytest.raises(ReviewFieldMissingError), db.session(settings.db_path) as conn:
        register_material(
            conn,
            workspace=workspace,
            material_id=material_payload["id"],
            song=material_payload["song"],
            version_type=material_payload["version_type"],
            source_url=material_payload["source_url"],
            license=material_payload["license"],
            license_evidence_filename=material_payload["license_evidence_filename"],
            license_evidence_base64=material_payload["license_evidence_base64"],
            reviewer=material_payload["reviewer"],
            reviewed_at=material_payload["reviewed_at"],
            source_captured_at="",
            now="2026-12-27T12:00:00+00:00",
        )
