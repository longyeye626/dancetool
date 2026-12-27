"""**导入 / 素材库 / 任务队列的后端契约**（**T21** · 方案 §5.4 · 计划 §6.3）。

⚠️ **本文件守三件事**：

① **一次导入 = 登记素材 + 建一条作业**（**一个事务**）→ 不许出现
   「素材登记了、作业没建」的孤儿（两处各说各话 → 都不报错）；
② **必填来源字段清单只有一份**（后端 → 前端按它渲染 → 漂移不可能）；
③ **机位四档的措辞是红线**（只许「舞者左侧 / 舞者右侧」）。

⚠️ **为什么要有 ① 的原子性守卫**：导入要写**两处**（素材 + 作业）
→ 只写成功一处 = **孤儿** → 素材库里多一条没作业的素材、队列里少一条作业
→ **不报错** → 所以必须用**事务**把它焊成一步。
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from tool_api import repository
from tool_api.stages import REVIEW_FIELD_LABELS, REVIEW_FIELDS


def _import_payload(material_payload: dict[str, str], **overrides: Any) -> dict[str, Any]:
    """一条**完整**的导入请求体（来源记录齐全）。

    :param material_payload: 素材登记那一半
    :param overrides: 顶层字段的覆盖
    :returns: 请求体
    """
    payload: dict[str, Any] = {
        "source_kind": "url",
        "source": "https://example.com/clip",
        "material": dict(material_payload),
    }
    payload.update(overrides)
    return payload


def test_the_import_creates_a_material_and_a_job_at_once(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**一次导入 = 一条素材（draft）+ 一条作业（inference）**（方案 §5.4）。

    ⚠️ **反例**：把导入拆成两次调用、只成功其一 → 本用例**红**。
    """
    response = client.post("/api/imports", json=_import_payload(material_payload))
    assert response.status_code == 201, response.text
    body = response.json()

    job = body["job"]
    material = body["material"]
    assert job["status"] == "queued", "导入的作业**入队即 queued**"
    assert job["queue"] == "inference", "导入的作业走**推理轨**"
    assert job["stage"] == "imported", "推理轨从 imported 起（方案 §5.4）"
    assert job["material_id"] == material_payload["id"], "作业必须**关联**那条素材"
    assert material["id"] == material_payload["id"]
    assert material["status"] == "draft", "刚登记的素材是 **draft**（还没定稿）"

    # 两边都真的在库里（不是只在响应里）。
    assert client.get(f"/api/materials/{material_payload['id']}").status_code == 200
    assert client.get(f"/api/jobs/{job['id']}").status_code == 200


def test_the_import_records_the_camera_angle_on_the_material_row(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**机位角落在素材行上**（不是作业行）—— 那是它**唯一**的落点（方案 §5.4）。

    ⚠️ **为什么这条承重**：机位角施加错 = **8 点方位系统性错位且不报错**
    （`AGENTS.md` §3.1）→ 它必须**在素材登记那一刻**就被记下来。

    ⚠️ **反例**：把 `stage_rotation` 丢掉（不落库 / 落到作业行）→ 本用例**红**。
    """
    payload = _import_payload(material_payload)
    payload["material"]["stage_rotation"] = 1.5707963267948966
    response = client.post("/api/imports", json=payload)
    assert response.status_code == 201, response.text

    stored = client.get(f"/api/materials/{material_payload['id']}").json()
    assert stored["stage_rotation"] == pytest.approx(1.5707963267948966), (
        "机位角必须落在**素材行**上（它是素材级字段 · 方案 §5.4）"
    )


def test_the_import_refuses_a_payload_that_is_missing_a_required_field(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**来源字段缺一 → 拒绝导入**（**拒绝型**：逐个字段各来一次）。

    ⚠️ `AGENTS.md` §5 规则 4：今天不记，两年后补不上 → **当场拒绝**。
    ⚠️ **反例**：把必填校验去掉（空串也放行）→ 本用例**红**。
    """
    for field in (
        "source_url",
        "license",
        "license_evidence_filename",
        "license_evidence_base64",
        "reviewer",
        "reviewed_at",
        "source_captured_at",
        "version_type",
    ):
        payload = _import_payload(material_payload)
        payload["material"].pop(field)
        response = client.post("/api/imports", json=payload)
        assert response.status_code == 422, f"缺 {field} 竟然导入成功了"
        assert client.get(f"/api/materials/{material_payload['id']}").status_code == 404


def test_the_import_leaves_nothing_behind_when_the_job_cannot_be_created(
    client: TestClient,
    material_payload: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**导入是原子的**：作业建不出来 → **素材那一行也不许留下**。

    ⚠️ **反例**：把导入里的事务去掉（两次写各自自动提交）
    → 素材登记成功、作业建失败 → **孤儿素材** → 本用例**红**。
    """

    def boom(*args: Any, **kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("作业建不出来（测试注入的失败）")

    monkeypatch.setattr(repository, "create_job", boom)
    with pytest.raises(RuntimeError):
        client.post("/api/imports", json=_import_payload(material_payload))

    assert client.get(f"/api/materials/{material_payload['id']}").status_code == 404, (
        "导入失败后留下了一条**孤儿素材**（一次导入必须是一个事务）"
    )


def test_the_import_field_list_is_exactly_the_review_fields(client: TestClient) -> None:
    """**必填来源字段清单 = 后端那一份**（唯一真相源 = `stages.REVIEW_FIELDS`）。

    ⚠️ **反例**：把端点里的清单改短（漏一项）→ 本用例**红**。
    ⚠️ **为什么这条承重**：前端**按它渲染** → 清单少一项 = 用户**填不了**那一项
    → 导入永远 422（**不报错**地卡住）。
    """
    response = client.get("/api/import-fields")
    assert response.status_code == 200, response.text
    fields = response.json()

    assert [item["name"] for item in fields] == list(REVIEW_FIELDS), (
        f"端点返回的清单必须逐项等于 REVIEW_FIELDS，实际 {[i['name'] for i in fields]}"
    )
    for item in fields:
        assert item["required"] is True, f"{item['name']} 必须标成必填"
        assert item["label"], f"{item['name']} 必须有中文标签"
        assert item["kind"] in {"text", "file"}, f"{item['name']} 的录入方式不合法"
    # ⚠ **标签只有一处**（代码层那一份）→ 前端按接口返回渲染 → 漂移不可能。
    assert {item["name"]: item["label"] for item in fields} == REVIEW_FIELD_LABELS
    # 凭证那一项是**文件**（实体由登记层落盘 · 包里只记相对路径）。
    kinds = {item["name"]: item["kind"] for item in fields}
    assert kinds["license_evidence"] == "file"


def test_the_stage_rotation_presets_use_the_dancer_side_wording(client: TestClient) -> None:
    """**机位四档的措辞是红线**（`AGENTS.md` §3.1）。

    ⚠️ **反例**：把某档的标签改成「舞台左侧 / 舞台右侧」→ 本用例**红**。
    """
    response = client.get("/api/stage-rotation-presets")
    assert response.status_code == 200, response.text
    presets = response.json()

    assert [item["key"] for item in presets] == ["front", "dancer_left", "back", "dancer_right"]
    labels = {str(item["key"]): str(item["label"]) for item in presets}
    for key, label in labels.items():
        assert "舞台左侧" not in label and "舞台右侧" not in label, (
            f"机位档位 {key} 不许写「舞台左侧 / 舞台右侧」（会被读成观众视角）：{label}"
        )
    assert "舞者左侧" in labels["dancer_left"]
    assert "舞者右侧" in labels["dancer_right"]

    radians = {str(item["key"]): float(item["radians"]) for item in presets}
    assert radians["front"] == pytest.approx(0.0)
    assert radians["dancer_left"] == pytest.approx(1.5707963267948966)
    assert radians["back"] == pytest.approx(3.141592653589793)
    assert radians["dancer_right"] == pytest.approx(-1.5707963267948966)


def test_the_export_job_is_created_for_a_reviewed_material(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**导出的作业由谁创建** = `POST /api/materials/{id}/export`（方案 §5.4）。

    ⚠️ **反例**：把导出的作业建成 `queue='inference'`（或起点 stage 不是 `reviewed`）
    → 导出 worker 会从错误的格子接手 → 本用例**红**。
    """
    assert client.post("/api/materials", json=material_payload).status_code == 201
    # 素材必须**已过人工审核**才能导出。
    reviewed = client.patch(
        f"/api/materials/{material_payload['id']}/status",
        json={"status": "reviewed"},
    )
    assert reviewed.status_code == 200, reviewed.text

    response = client.post(f"/api/materials/{material_payload['id']}/export")
    assert response.status_code == 201, response.text
    job = response.json()
    assert job["queue"] == "export", "导出作业走**导出轨**"
    assert job["stage"] == "reviewed", "导出作业从 **reviewed** 起（方案 §5.4）"
    assert job["material_id"] == material_payload["id"]
    assert job["status"] == "queued"


def test_the_export_job_refuses_a_material_that_is_not_reviewed_yet(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**没审核过的素材不许导出**（**409**）—— 导出的是**已过审核**的数据。

    ⚠️ **反例**：去掉状态检查 → draft 素材也能导出 → 本用例**红**。
    """
    assert client.post("/api/materials", json=material_payload).status_code == 201
    response = client.post(f"/api/materials/{material_payload['id']}/export")
    assert response.status_code == 409, response.text
    assert client.get("/api/jobs").json() == [], "被拒的导出**不许**留下一条作业"


def test_the_export_job_refuses_a_material_that_does_not_exist(client: TestClient) -> None:
    """**素材不存在 → 404**（不是 409、不是 500）。"""
    response = client.post("/api/materials/never_existed__fancam__edit01/export")
    assert response.status_code == 404, response.text
