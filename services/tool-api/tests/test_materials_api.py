"""**素材路由**（登记 / 列 / 看 / 状态位 / **批量下架**）。

⚠️ **本文件守的是 §5 许可与法务红线**：

* **审核字段必填**（`AGENTS.md` §5.4）→ 缺任一 → **拒绝登记**（**不是警告**）；
* **`license == "unknown"` 不许**进可发布状态；
* **授权凭证落盘**必须走 `pipeline.store.attach_license()`（**唯一执行点** · 审计 **AN5**）
  → 凭证落 `materials/<id>/license/` → **包内只记相对路径**、**不进 CDN**。
"""

from __future__ import annotations

import base64
import inspect
import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pipeline.store import Workspace
from tool_api import Settings, repository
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


def _write_package(
    workspace_root: Path,
    material_id: str,
    *,
    derived: dict[str, str] | None = None,
    package_id: str | None = None,
) -> Path:
    """在产物目录里落一份**合法的** `package.json`（模拟组包已接线）。

    ⚠️ **为什么必须是一份「合法的包」**（审计 **BM8** · P3）：发布前置现在**验「包本身合法」**
    （过 schema 校验 + 包内 `id` 等于素材 id）→ 手写的 `{"id": …}` **过不了 schema 校验**
    → 会被当场拒（**这正是 BM8 要堵的洞**）→ 这里的产物必须**真的是一个包**。

    ⚠️ **为什么手写而不调 `assemble_package`**：这里要守的是**发布前置**
    （「产物在不在」+「包合不合法」）→ 手写最小产物**更直白**（形状照 schema 的必填项）。
    """
    material_dir = workspace_root / "materials" / material_id
    material_dir.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {
        "schema_version": 1,
        "id": material_id if package_id is None else package_id,
        "song": {"version_type": "music_show"},
        "source": {
            "kind": "editorial",
            "url": f"https://example.com/materials/{material_id}",
            "license": "owned",
        },
        "beats": {
            "bpm": 120,
            "offset": 0,
            "beats": [0, 0.5],
            "downbeats": [0],
            "eight_counts": [],
        },
        "choreo": {
            "fps": 30,
            "frame_count": 2,
            "tracks": [
                {
                    "member_id": "solo",
                    "kind": "root",
                    "root_format": "bin_root_f32_v1",
                    "root_layout": "xz_facing",
                    "data": "motion/solo.bin",
                    "start_index": 0,
                }
            ],
        },
    }
    if derived is not None:
        payload["derived"] = derived
    package_path = material_dir / "package.json"
    package_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return package_path


def _walk_to_exported(client: TestClient, material_id: str) -> None:
    """把素材**沿合法链路**走到 `exported`（发布前的最后一格）。

    ⚠️ **为什么必须先走链路**：`published` 只许从 `exported` 来（审计 **BM1**）
    → 直接 PATCH `published` 会**先撞状态机** → 守不到后面那条判据。
    """
    for status in ("reviewed", "exported"):
        response = client.patch(f"/api/materials/{material_id}/status", json={"status": status})
        assert response.status_code == 200, response.text


def test_the_material_status_jump_from_draft_to_published_is_refused(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**跳级被拒**（审计 **BM1** · P2 · **拒绝型**）。

    ⚠️ **反例**：把 `assert_material_status_transition` 的调用删掉
    → 刚登记的素材一步 `published` → **200** → 本用例**红**。
    """
    assert client.post("/api/materials", json=material_payload).status_code == 201
    response = client.patch(
        f"/api/materials/{material_payload['id']}/status", json={"status": "published"}
    )
    assert response.status_code == 409, response.text
    assert response.json()["reason"] == "material_status_transition_invalid"
    assert client.get(f"/api/materials/{material_payload['id']}").json()["status"] == "draft"


def test_the_material_status_walks_the_whole_legal_chain(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**合法链路走到底** = `draft → reviewed → exported → published`（审计 **BM1**）。

    ⚠️ **产物在位**是**发布前置**的一半 → 这里必须先落一份 `package.json`。
    """
    assert client.post("/api/materials", json=material_payload).status_code == 201
    material_id = material_payload["id"]
    settings = client.app.state.settings  # type: ignore[attr-defined]
    _write_package(settings.workspace_root, material_id)

    _walk_to_exported(client, material_id)
    response = client.patch(f"/api/materials/{material_id}/status", json={"status": "published"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "published"
    assert response.json()["published_at"] is not None


def test_a_material_without_an_assembled_package_can_never_be_published(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**没有组包产物 → 不许发布**（审计 **BM1** · **发布前置**）。

    ⚠️ **这是诚实的结果**：组包未接线（`T21-B1`）→ **没有任何素材能发布**
    → 「发布能力」当前**不可达**（而不是「发布出一个空包」）。
    """
    assert client.post("/api/materials", json=material_payload).status_code == 201
    material_id = material_payload["id"]
    _walk_to_exported(client, material_id)
    response = client.patch(f"/api/materials/{material_id}/status", json={"status": "published"})
    assert response.status_code == 409, response.text
    assert response.json()["reason"] == "material_state_conflict"


def test_a_package_that_does_not_satisfy_the_schema_can_never_be_published(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**包不满足 schema 契约 → 不许发布**（审计 **BM8** · P3 · **拒绝型**）。

    ⚠️ **反例**：把发布前置里的 schema 校验去掉 → **id 正确但 schema 不合法的包能发布成功（200）**
    → 播放端解析失败被推迟到 CDN 侧 → 本用例**红**。
    """
    assert client.post("/api/materials", json=material_payload).status_code == 201
    material_id = material_payload["id"]
    settings = client.app.state.settings  # type: ignore[attr-defined]
    package_path = _write_package(settings.workspace_root, material_id)
    package = json.loads(package_path.read_text(encoding="utf-8"))
    # ⚠️ **只把 schema_version 改坏**（**id 保持正确**）→ 这条用例**只**咬 schema 校验
    #    （若整包写成 `{}`，id 不一致那条判据会先拒 → 本用例就**测不到 schema 校验**了）。
    package["schema_version"] = 2
    package_path.write_text(json.dumps(package, ensure_ascii=False), encoding="utf-8")

    _walk_to_exported(client, material_id)
    response = client.patch(f"/api/materials/{material_id}/status", json={"status": "published"})
    assert response.status_code == 409, response.text
    assert response.json()["reason"] == "material_state_conflict"


def test_a_package_whose_id_differs_from_the_material_id_can_never_be_published(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**包内 id 与素材 id 不一致 → 不许发布**（审计 **BM8** · P3 · **拒绝型**）。

    ⚠️ **反例**：把 id 比对去掉 → 「包内自指」与「外部索引」打架 → 本用例**红**。
    """
    assert client.post("/api/materials", json=material_payload).status_code == 201
    material_id = material_payload["id"]
    settings = client.app.state.settings  # type: ignore[attr-defined]
    _write_package(settings.workspace_root, material_id, package_id="other_song__fancam__edit01")

    _walk_to_exported(client, material_id)
    response = client.patch(f"/api/materials/{material_id}/status", json={"status": "published"})
    assert response.status_code == 409, response.text
    assert response.json()["reason"] == "material_state_conflict"


def test_a_package_that_declares_a_missing_derived_file_can_never_be_published(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**包声明了不存在的 `derived.*` → 不许发布**（审计 **BM7** · **写入侧保证**）。

    ⚠️ **读侧不校验存在性**（共享层禁止 IO）→ 缺文件 → 播放端 **404 且不报错**
    → **写入侧**必须保证落盘。
    """
    assert client.post("/api/materials", json=material_payload).status_code == 201
    material_id = material_payload["id"]
    settings = client.app.state.settings  # type: ignore[attr-defined]
    _write_package(
        settings.workspace_root, material_id, derived={"landscape_video": "landscape.mp4"}
    )

    _walk_to_exported(client, material_id)
    response = client.patch(f"/api/materials/{material_id}/status", json={"status": "published"})
    assert response.status_code == 409, response.text
    assert response.json()["reason"] == "material_state_conflict"


def test_a_taken_down_material_can_never_be_revived(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**下架后不许复活**（审计 **BM1** · `taken_down` 是**终态**）。

    ⚠️ **复活必须走显式入口并留痕** → 当前**不提供**该入口 → 普通回写**当场被拒**。
    """
    assert client.post("/api/materials", json=material_payload).status_code == 201
    material_id = material_payload["id"]
    settings = client.app.state.settings  # type: ignore[attr-defined]
    _write_package(settings.workspace_root, material_id)
    _walk_to_exported(client, material_id)
    published = client.patch(f"/api/materials/{material_id}/status", json={"status": "published"})
    assert published.status_code == 200, published.text

    down = client.patch(f"/api/materials/{material_id}/status", json={"status": "taken_down"})
    assert down.status_code == 200, down.text

    revived = client.patch(f"/api/materials/{material_id}/status", json={"status": "published"})
    assert revived.status_code == 409, revived.text
    assert revived.json()["reason"] == "material_status_transition_invalid"


def test_the_published_at_stamp_follows_the_published_state(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**`published_at` = 「当前处于已发布状态的时间戳」**（审计 **BM1**）。

    ⚠️ **下架后必须清空** → 否则状态位与事实不符（**不报错**）。
    """
    assert client.post("/api/materials", json=material_payload).status_code == 201
    material_id = material_payload["id"]
    settings = client.app.state.settings  # type: ignore[attr-defined]
    _write_package(settings.workspace_root, material_id)
    _walk_to_exported(client, material_id)
    client.patch(f"/api/materials/{material_id}/status", json={"status": "published"})
    published = client.get(f"/api/materials/{material_id}").json()
    assert published["published_at"] is not None

    client.patch(f"/api/materials/{material_id}/status", json={"status": "taken_down"})
    taken_down = client.get(f"/api/materials/{material_id}").json()
    assert taken_down["status"] == "taken_down"
    assert taken_down["published_at"] is None, "下架后还留着发布时间戳 → 状态位与事实不符"


def test_a_refused_material_status_leaves_no_trace(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**被拒的迁移不许留痕**（审计 **BM1** · **逐列比对**）。

    ⚠️ **反例**：在拒之前先把 `status` 改了再抛错 → 库里留下半截状态 → 本用例**红**。
    """
    assert client.post("/api/materials", json=material_payload).status_code == 201
    material_id = material_payload["id"]
    before = client.get(f"/api/materials/{material_id}").json()
    response = client.patch(f"/api/materials/{material_id}/status", json={"status": "published"})
    assert response.status_code == 409, response.text
    after = client.get(f"/api/materials/{material_id}").json()
    assert before == after, f"被拒的迁移改了库：{before} → {after}"


def test_the_material_status_machine_has_exactly_one_terminal_state() -> None:
    """**状态机本身**（审计 **BM1** · **对集合守**）。

    ⚠️ **为什么守「集合」而不是「几条边」**：只守某几条边 → 放宽**别的**边照样全绿
    → 这里守：① 迁移表的键**恰好** = 取值机；② 终态**恰好**一个；③ 终态出边**皆空**；
    ④ 每个迁移的目标**都在取值机里**；⑤ 每个未终态**至少有一条出边**。
    """
    from tool_api.stages import (
        MATERIAL_STATUS_TAKEDOWN,
        MATERIAL_STATUS_TRANSITIONS,
        MATERIAL_STATUSES,
    )

    assert set(MATERIAL_STATUS_TRANSITIONS) == set(MATERIAL_STATUSES)
    terminal = {status for status, targets in MATERIAL_STATUS_TRANSITIONS.items() if not targets}
    assert terminal == {MATERIAL_STATUS_TAKEDOWN}
    for status, targets in MATERIAL_STATUS_TRANSITIONS.items():
        assert set(targets) <= set(MATERIAL_STATUSES), f"{status} 的出边里有取值机外的状态"
        if status not in terminal:
            assert targets, f"{status} 不是终态却一条出边都没有"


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
    material_id = material_payload["id"]
    _walk_to_exported(client, material_id)
    response = client.patch(f"/api/materials/{material_id}/status", json={"status": "published"})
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
            # ⚠️ **素材内容类型**（审计 **BV1** · **P2**）：登记真值（这里给**合法**的一份
            # → 让本用例盯的仍然是「缺获取日期」那一条）。
            content_kind="ugc",
        )


def test_the_batch_takedown_runs_inside_one_transaction() -> None:
    """**批量下架包在**一个事务**里**（审计 **BC5** · P3 · **事务层**）。

    ⚠️ **为什么要有源码级断言**：行为级用例守的是「整批不生效」，
    而真正让那条用例变红的是「先查后改」的**次序** → **只去掉事务**（保留次序）
    → 行为级用例**照样绿**（审计方实测：**存活**）→ **事务那一层无人守**
    → 这一条用**源码级断言**把它钉住。

    ⚠️ **反例**：把 `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` 三行删掉 → 本用例**红**。
    """
    source = inspect.getsource(repository.takedown_materials)
    assert '"BEGIN IMMEDIATE"' in source, "批量下架必须包在 BEGIN IMMEDIATE 事务里（审计 BC5）"
    assert '"COMMIT"' in source, "批量下架必须有 COMMIT（审计 BC5）"
    assert '"ROLLBACK"' in source, "批量下架失败时必须 ROLLBACK（审计 BC5）"


def test_the_batch_takedown_refuses_to_overstate_the_count(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**受影响行数 0 → 当场抛错 → 整批回滚 → count 不虚报**（审计 **BC5** · P3）。

    ⚠️ **怎么制造「查得到、改的时候已经没了」**：批量下架跑在 `BEGIN IMMEDIATE` 里
    → **别的写者**（另一个连接）**物理上**改不动它（写锁挡着）→ 所以这里用
    **同一个连接**在「查全部存在」与「逐条改」**之间**把那一行删掉
    → **确定性地**制造出同一路 → 守的正是「UPDATE 影响 0 行 → 当场抛错 → 整批回滚」。

    ⚠️ **反例 ①**：把「检查受影响行数」那一段删掉 → 那条被删掉的**静默跳过**
    → **另一条已经落库**（整批不生效没保住）→ 本用例**红**。
    ⚠️ **反例 ②**：把事务去掉（保留行数检查）→ 失败前的 UPDATE **已自动提交**
    → **另一条留在库里被下架** → 本用例**红**。
    """
    from tool_api import db
    from tool_api.repository import MaterialNotFoundError, takedown_materials

    client.post("/api/materials", json=material_payload)
    second = dict(material_payload)
    second["id"] = "sample_song__fancam__edit02"
    client.post("/api/materials", json=second)
    first_id = material_payload["id"]
    second_id = second["id"]

    original = repository.get_material
    state = {"deleted": False}

    def patched(conn: sqlite3.Connection, material_id: str) -> dict[str, Any] | None:
        row = original(conn, material_id)
        # 「查全部存在」之后、「逐条改」之前 → 那一行**没了**（只删一次）
        if material_id == second_id and not state["deleted"]:
            state["deleted"] = True
            conn.execute("DELETE FROM materials WHERE id = ?", (material_id,))
        return row

    monkeypatch.setattr(repository, "get_material", patched)

    with db.session(settings.db_path) as conn, pytest.raises(MaterialNotFoundError):
        takedown_materials(conn, [first_id, second_id], now="2026-12-27T12:00:00+00:00")

    with db.session(settings.db_path) as conn:
        survivor = repository.get_material(conn, first_id)
    assert survivor is not None
    assert survivor["status"] == "draft", "整批失败却改了库 → count 与事实不符（审计 BC5）"


def test_a_material_with_an_empty_version_type_can_never_be_published(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**发布前的必查字段 = 登记时的必填字段**（审计 **BD2** · P3 · **拒绝型**）。

    ⚠️ **为什么要有这条**：登记层拒了「缺版本类型」，发布层却**不查**它
    → 两层各说各话 → 素材一路走到**发布那一刻**才被拒（**最贵的修法**）。

    ⚠️ **反例**：把发布层的必查清单改短（去掉「版本类型」/「获取日期」）
    → 这里**发布成功** → 本用例**红**。
    """
    from tool_api import db

    client.post("/api/materials", json=material_payload)
    settings = client.app.state.settings  # type: ignore[attr-defined]
    with db.session(settings.db_path) as conn:
        conn.execute(
            "UPDATE materials SET version_type = '' WHERE id = ?", (material_payload["id"],)
        )

    # ⚠️ **先沿合法链路走到 `exported`**（审计 BM1）→ 否则会**先撞状态机**，
    # → 守不到「发布前的必查字段」这一条。
    _walk_to_exported(client, material_payload["id"])
    response = client.patch(
        f"/api/materials/{material_payload['id']}/status", json={"status": "published"}
    )
    assert response.status_code == 409, (
        f"缺版本类型的素材竟然能发布（发布前没查全审核字段 · 审计 BD2）：{response.text}"
    )


def test_a_material_with_an_empty_capture_date_can_never_be_published(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**「获取日期」也是发布前的必查项**（审计 **BD2** · P3 · **拒绝型**）。

    ⚠️ **反例**：把发布层的必查清单改短（去掉「获取日期」）→ 本用例**红**。
    """
    from tool_api import db

    client.post("/api/materials", json=material_payload)
    settings = client.app.state.settings  # type: ignore[attr-defined]
    with db.session(settings.db_path) as conn:
        conn.execute(
            "UPDATE materials SET source_captured_at = '' WHERE id = ?",
            (material_payload["id"],),
        )

    # ⚠️ **先沿合法链路走到 `exported`**（审计 BM1）→ 否则会**先撞状态机**。
    _walk_to_exported(client, material_payload["id"])
    response = client.patch(
        f"/api/materials/{material_payload['id']}/status", json={"status": "published"}
    )
    assert response.status_code == 409, f"缺获取日期的素材竟然能发布（审计 BD2）：{response.text}"


def test_the_repository_checks_every_review_field_of_the_red_line() -> None:
    """**`AGENTS.md` §5 规则 4 的六项 → 仓储层逐项必填**（审计 **BC2** · P3）。

    📌 **六项**（逐项列出来 → 不许靠记忆）：来源 URL `source_url` / 获取日期 `source_captured_at`
    / 授权凭证位置 `license_evidence` / 审核人 `reviewer` / 审核日期 `reviewed_at`
    / **版本类型 `version_type`**。
    （`license` **不在**那六项里 → 它是**额外**的一项：许可未知不许登记 → 单独拒。）

    ⚠️ **反例**：把 `REVIEW_FIELDS` 里的任意一项删掉 → 本用例**红**。
    """
    from tool_api.repository import REVIEW_FIELDS

    six = {
        "source_url",
        "source_captured_at",
        "license_evidence",
        "reviewer",
        "reviewed_at",
        "version_type",
    }
    missing = six - set(REVIEW_FIELDS)
    assert not missing, f"§5 规则 4 的六项在仓储层漏了：{sorted(missing)}"


def test_the_repository_refuses_a_registration_without_the_version_type(
    client: TestClient, settings: Settings, material_payload: dict[str, str]
) -> None:
    """**仓储层也拒「缺版本类型」**（审计 **BC2** · P3）。

    ⚠️ **反例**：把 `version_type` 从 `REVIEW_FIELDS` 里去掉 → **空串登记成功**（不报错）
    → 库里 `version_type` 为空 → 与素材 id 里的版本段**不一致** → 本用例**红**。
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
            version_type="",
            source_url=material_payload["source_url"],
            license=material_payload["license"],
            license_evidence_filename=material_payload["license_evidence_filename"],
            license_evidence_base64=material_payload["license_evidence_base64"],
            reviewer=material_payload["reviewer"],
            reviewed_at=material_payload["reviewed_at"],
            source_captured_at=material_payload["source_captured_at"],
            # ⚠️ **素材内容类型**（审计 **BV1** · **P2**）：登记真值（这里给**合法**的一份
            # → 让本用例盯的仍然是「缺版本类型」那一条）。
            content_kind="ugc",
            now="2026-12-27T12:00:00+00:00",
        )
