"""**`source_kind` 的取值机与「两行一致」**（审计 **BK1** · **P2**）。

⚠️ **本文件守的是「来源记录不许被静默改写」**：

    jobs.source_kind      ← 受 CHECK 约束（取值机 = `url` / `local`）
    materials.source_kind ← 曾经**不受任何约束**（自由 `str`）

→ 调用方在 `POST /api/imports` 的 `material.source_kind` 里填**任意字符串**
→ 端点 **201** · 素材行落**那个任意字符串** · 同一事务里的作业行落**受约束**的那一份
→ **两行不一致**（**不报错**）→ **来源记录**（`AGENTS.md` §5 规则 4）被**静默改写**。

⚠️ **本文件守四件事**：

① **代码层**：素材自带的 `source_kind` 也**受取值机约束**（非法值**当场拒** → 422）；
② **库层**：`materials.source_kind` **也有 CHECK**（绕过应用层直插 → `IntegrityError`）；
③ **两行一致**：同一次导入的作业行与素材行**必须同值**（不一致 → **当场拒** → 400）；
④ **一份取值机**：模型层 / 库层**共用同一份**（不许各写一份）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, get_args

from fastapi.testclient import TestClient
from tool_api import Settings, db, repository
from tool_api.models import SourceKindName
from tool_api.stages import SOURCE_KINDS


def _material_body(base: dict[str, str], **overrides: Any) -> dict[str, Any]:
    """一条**字段齐全**的素材登记内容（带覆盖项）。

    :param base: 基础登记内容
    :param overrides: 覆盖项
    :returns: 登记内容
    """
    body: dict[str, Any] = dict(base)
    body.update(overrides)
    return body


def test_the_material_source_kind_must_be_in_the_value_machine(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
) -> None:
    """**素材自带的 `source_kind` 也受取值机约束**（审计 **BK1** · **P2**）。

    ⚠️ **反例**：把 `MaterialRegister.source_kind` 改回 `str | None`
    → 本用例**红**（端点会返回 201、素材行落**任意字符串**）。
    """
    body = _material_body(material_payload, source_kind="not-a-kind")
    response = client.post("/api/materials", json=body)
    assert response.status_code == 422, response.text
    with db.session(settings.db_path) as conn:
        assert repository.get_material(conn, str(body["id"])) is None, (
            "非法 source_kind 必须**当场拒**（不许静默落库 · 审计 BK1）"
        )


def test_the_import_material_source_kind_must_be_in_the_value_machine(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
) -> None:
    """**导入路径**上的素材 `source_kind` 也**当场拒**（审计 **BK1** · **P2**）。

    ⚠️ **反例**：把导入路由里那个**嵌套的** `MaterialRegister` 换成自由 `str`
    → 只有直接登记路径被守住、导入路径漏了 → 本用例**红**。
    """
    material = _material_body(material_payload, source_kind="not-a-kind")
    response = client.post(
        "/api/imports",
        json={
            "source_kind": "url",
            "source": "https://example.com/clip",
            "material": material,
        },
    )
    assert response.status_code == 422, response.text
    with db.session(settings.db_path) as conn:
        assert repository.get_material(conn, str(material["id"])) is None
        assert repository.list_jobs(conn) == [], "被拒的导入**不许**留下半条作业"


def test_the_import_refuses_a_material_source_kind_that_contradicts_the_request(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
) -> None:
    """**两份 `source_kind` 不一致 → 当场拒**（审计 **BK1** · **P2**）。

    ⚠️ **口径（写死）**：素材自带的那份**必须**与请求级的一致
    → 不一致 = 「一个取 A 一个取 B」= 来源记录**各说各话** → **当场拒**（400）。
    """
    material = _material_body(material_payload, source_kind="local")
    response = client.post(
        "/api/imports",
        json={
            "source_kind": "url",
            "source": "https://example.com/clip",
            "material": material,
        },
    )
    assert response.status_code == 400, response.text
    with db.session(settings.db_path) as conn:
        assert repository.get_material(conn, str(material["id"])) is None
        assert repository.list_jobs(conn) == [], "被拒的导入**一个事务都不许留**"


def test_the_job_row_and_the_material_row_agree_on_the_source_kind(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
) -> None:
    """**同一次导入：作业行与素材行的 `source_kind` 必须同值**（审计 **BK1** · **P2**）。

    ⚠️ **反例**：把导入路由改回「素材那份优先、请求级那份丢弃」
    → 两行不一致 → 本用例**红**。
    """
    material = _material_body(material_payload, source_kind="url")
    response = client.post(
        "/api/imports",
        json={
            "source_kind": "url",
            "source": "https://example.com/clip",
            "material": material,
        },
    )
    assert response.status_code == 201, response.text
    with db.session(settings.db_path) as conn:
        job = repository.get_job(conn, str(response.json()["job"]["id"]))
        row = repository.get_material(conn, str(material["id"]))
    assert job is not None
    assert row is not None
    assert job["source_kind"] == row["source_kind"], (
        "同一次导入的两行必须一致（审计 BK1：来源记录不许各说各话）"
    )
    assert job["source_kind"] == "url"


def test_the_import_falls_back_to_the_request_source_kind(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
) -> None:
    """**素材没带 `source_kind` → 两行都用请求级那份**（审计 **BK1** · **P2**）。

    ⚠️ **不许**出现「素材行是 NULL、作业行有值」→ 那也是**两行不一致**。
    """
    response = client.post(
        "/api/imports",
        json={
            "source_kind": "local",
            "source": "/tmp/clip.mp4",
            "material": dict(material_payload),
        },
    )
    assert response.status_code == 201, response.text
    with db.session(settings.db_path) as conn:
        job = repository.get_job(conn, str(response.json()["job"]["id"]))
        row = repository.get_material(conn, material_payload["id"])
    assert job is not None
    assert row is not None
    assert job["source_kind"] == "local"
    assert row["source_kind"] == "local"


def test_the_source_kind_value_machine_is_shared_by_the_model_and_the_database(
    tmp_path: Path,
) -> None:
    """**一份取值机**（审计 **BK1** · **P2**）：模型层 / 库层 **不许各写一份**。

    ⚠️ **为什么承重**：`materials.source_kind` 曾经是**自由 `str`** → 而
    `jobs.source_kind` **有** CHECK → **两列口径不同** = 「几层各说各话」。
    → 现在模型层的 `Literal` 与库层的 CHECK **都从 `SOURCE_KINDS` 派生**。
    """
    assert tuple(get_args(SourceKindName)) == SOURCE_KINDS, (
        "API 层的取值机必须与 `stages.SOURCE_KINDS` **同一份**（审计 BK1）"
    )
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    expected = ", ".join(f"'{value}'" for value in SOURCE_KINDS)
    with db.session(db_path) as conn:
        for table in ("jobs", "materials"):
            row = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
            ).fetchone()
            assert row is not None
            assert f"IN ({expected})" in str(row["sql"]), (
                f"{table}.source_kind 必须**共用同一份取值机** {SOURCE_KINDS}（审计 BK1）"
            )
