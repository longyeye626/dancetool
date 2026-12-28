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

import ast
import warnings
from pathlib import Path
from typing import Any, get_args

import pytest
from fastapi.testclient import TestClient
from helpers import REPO_ROOT
from pipeline.ingest import SourceSpec
from pipeline.source_kinds import SOURCE_KINDS as PIPELINE_SOURCE_KINDS
from tool_api import Settings, db, repository, stages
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


# ═══════════════════════════════════════════════════════════════════════════
# **取值域的字面量只许有一份**（审计 **BL1** · **P3**）
# ═══════════════════════════════════════════════════════════════════════════

#: 生产代码里**唯一**允许出现「来源类型取值域字面量」的文件（相对仓库根 · POSIX）。
SOURCE_KIND_LITERAL_OWNER: str = "services/pipeline/src/pipeline/source_kinds.py"


def _production_python_files() -> list[Path]:
    """**生产代码**里的全部 Python 文件（**测试目录除外**）。

    ⚠️ **为什么排除测试目录**：测试里**允许**写死字面量（那是**反例**本身）
    → 守门扫的是「**生产代码**里有没有第二份」。

    :returns: 文件列表（按路径排序）
    """
    files: list[Path] = []
    for root in (REPO_ROOT / "services", REPO_ROOT / "scripts"):
        if not root.is_dir():
            continue
        for path in root.rglob("*.py"):
            parts = set(path.parts)
            if "__pycache__" in parts or "tests" in parts:
                continue
            if any(part.startswith(".") for part in parts):
                continue
            files.append(path)
    return sorted(files)


def _domain_literal_hits(path: Path, domain: frozenset[str]) -> list[tuple[int, str]]:
    """某个文件里「**含 ≥2 个来源类型取值**」的**字符串集合字面量**。

    ⚠️ **为什么是「≥2 个」**：单个取值（`"url"`）是**比较**（不是取值域）
    → 不算第二份口径；**两个及以上**才是「**一份取值域**」的副本。

    :param path: 源文件
    :param domain: 取值域（来自**唯一真相源**）
    :returns: （行号 · 字面量里的取值）列表
    """
    # ⚠️ **压掉解析期的告警**：被扫的模块里**有**历史遗留的非法转义（docstring 里的 ``\```）
    # → `ast.parse` 会抛 `DeprecationWarning` → **守门不该凭空多出告警**。
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        tree = ast.parse(path.read_text(encoding="utf-8"))
    hits: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Set, ast.Tuple, ast.List)):
            continue
        values = {
            element.value
            for element in node.elts
            if isinstance(element, ast.Constant) and isinstance(element.value, str)
        }
        if len(values) != len(node.elts):
            continue
        if len(values & domain) < 2:
            continue
        hits.append((node.lineno, "、".join(sorted(values))))
    return hits


def test_the_source_kind_domain_literal_lives_in_exactly_one_place() -> None:
    """**来源类型的取值域字面量只许有一份**（审计 **BL1** · **P3**）。

    ⚠️ **病灶**：取值域曾经**各写一份** —— `tool_api.stages.SOURCE_KINDS` 与
    `pipeline.ingest` 里那个 `{"url", "local"}` → 改**一处**、**另一处还在**
    → `tool-api` 三层**全放行**、导入层**仍只认两个取值** → **两层各说各话**
    （**不报错** → 表现是「导入到一半被拒」· **看起来像**别的错）。

    ⚠️ **反例 ①**：在 `pipeline/ingest.py` 里**另写一份** `{"url", "local"}`
    → 本用例**红**；
    ⚠️ **反例 ②**：把唯一那份**搬到别的文件** → 本用例**红**（真相源**只有一处**）。
    """
    domain = frozenset(PIPELINE_SOURCE_KINDS)
    assert len(domain) >= 2, "取值域至少要有两个取值（否则守门判据失效）"
    owner_hits = 0
    offenders: list[str] = []
    for path in _production_python_files():
        hits = _domain_literal_hits(path, domain)
        if not hits:
            continue
        relative = path.relative_to(REPO_ROOT).as_posix()
        if relative == SOURCE_KIND_LITERAL_OWNER:
            owner_hits += len(hits)
            continue
        for line, values in hits:
            offenders.append(f"{relative}:{line} → {values}")
    assert owner_hits == 1, (
        f"取值域字面量必须在 {SOURCE_KIND_LITERAL_OWNER} 里**恰好出现一次**"
        f"（实际 {owner_hits} 次）—— 真相源不许搬家，也不许写第二份（审计 BL1）"
    )
    assert not offenders, (
        "生产代码里不许出现第二份来源类型取值域字面量："
        + "；".join(offenders)
        + "（审计 BL1：两份字面量 = 两层各说各话）"
    )


def test_the_api_layer_re_exports_the_pipeline_value_machine() -> None:
    """**API 层是 re-export，不许抄一份**（审计 **BL1** · **P3**）。

    ⚠️ **为什么必须是「同一个对象」**：抄一份 = 两个**各自可变**的元组
    → 改一处、另一处还在 → **两层各说各话**（审计 BL1 的原话）。

    ⚠️ **反例**：在 `tool_api/stages.py` 里**另写一份** `("url", "local")`
    → 本用例**红**。
    """
    assert stages.SOURCE_KINDS is PIPELINE_SOURCE_KINDS, (
        "`tool_api.stages.SOURCE_KINDS` 必须是 `pipeline.source_kinds.SOURCE_KINDS` "
        "**同一个对象**（审计 BL1：re-export，不许抄一份）"
    )


def test_the_import_layer_accepts_exactly_the_value_machine() -> None:
    """**导入层从同一份取值机派生**（审计 **BL1** · **P3**）。

    ⚠️ **为什么这条承重**：它验的是「**导入层认的取值 = 取值机里的取值**」
    → 取值机**增删一个取值**时，导入层若还写死旧的一份 → 本用例**红**。

    ⚠️ **反例**：把 `SourceSpec` 的校验改回写死的 `{"url", "local"}`
    → 取值机多一个取值时导入层**不认** → 本用例**红**。
    """
    for kind in PIPELINE_SOURCE_KINDS:
        value = "https://example.com/clip" if kind == "url" else "/tmp/clip.mp4"
        assert SourceSpec(kind=kind, value=value).kind == kind, (
            f"导入层必须接受取值机里的 {kind!r}（审计 BL1：导入层与 API 层同源）"
        )
    with pytest.raises(ValueError):
        SourceSpec(kind="not-a-source-kind", value="https://example.com/clip")
