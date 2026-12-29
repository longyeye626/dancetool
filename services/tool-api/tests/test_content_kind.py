"""**素材内容类型**（包内 `source.kind`）的**登记真值**（审计 **BV1** · **P2**）。

⚠️ **病灶**：`source.kind` 曾经由 `version_type` **推导**（`fancam` → `ugc`，
其余 → `editorial`）→ **编造的权属记录**（`AGENTS.md` §5 规则 4
「每条素材必须记录来源」）→ **不报错**（包能过 schema 校验 → 没人看得出来它是编的）。

⚠️ **本文件守五件事**：

① **取值机只有一份**（**逐字取自 schema 生成物** → 生产代码里那几个字**只出现于一处**）；
② **登记要真值**（非法值 / 缺这一项 → **当场拒**，**一个字节都不落库**）；
③ **两条登记路径都落库**（**从库里读回**逐字段比对，不看响应体）；
④ **库层有 CHECK**（绕过应用层直插 → `IntegrityError`）；
⑤ **旧库幂等加列**（缺这一列的旧库 → **补上**且 **CHECK 在位** → **不破坏已有库**）。

⚠️ **判据分型**：①③⑤ = **公式型 / 不变式型**；②④ = **拒绝型**。
"""

from __future__ import annotations

import ast
import re
import sqlite3
import warnings
from pathlib import Path
from typing import get_args

import pytest
from fastapi.testclient import TestClient
from helpers import REPO_ROOT
from pipeline.content_kinds import CONTENT_KIND_LABELS, CONTENT_KINDS
from pipeline.generated.material_models import Source
from tool_api import Settings, db, repository
from tool_api.stages import CONTENT_KIND_LABELS as API_CONTENT_KIND_LABELS
from tool_api.stages import CONTENT_KINDS as API_CONTENT_KINDS

#: **取值机字面量的唯一允许出处**（生产代码里那几个字只许在这里出现）。
CONTENT_KIND_LITERAL_OWNER: str = "services/pipeline/src/pipeline/content_kinds.py"

#: 固定时间戳（建行用）。
NOW: str = "2026-12-27T12:00:00+00:00"


def _production_python_files() -> list[Path]:
    """**生产代码**里的全部 Python 文件（**测试目录与生成物除外**）。

    ⚠️ **为什么排除生成物**：`pipeline/generated/` 里那一份是 **schema 本身**
    → 它是**真相源**，不是「第二份口径」。

    :returns: 文件列表（按路径排序）
    """
    files: list[Path] = []
    for root in (REPO_ROOT / "services", REPO_ROOT / "scripts"):
        if not root.is_dir():
            continue
        for path in root.rglob("*.py"):
            parts = set(path.parts)
            if "__pycache__" in parts or "tests" in parts or "generated" in parts:
                continue
            if any(part.startswith(".") for part in parts):
                continue
            files.append(path)
    return sorted(files)


def _domain_literal_hits(path: Path, domain: frozenset[str]) -> list[tuple[int, str]]:
    """某个文件里「**含 ≥2 个内容类型取值**」的**字面量集合**。

    ⚠️ **为什么连 dict 也算**：标签表（`{取值: 标签}`）**也是**一份取值域的副本
    → 只扫 set / tuple / list 的话，它会**绕过**守门。

    :param path: 源文件
    :param domain: 取值域（来自**唯一真相源**）
    :returns: （行号 · 字面量里的取值）列表
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        tree = ast.parse(path.read_text(encoding="utf-8"))
    hits: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            values = {
                key.value
                for key in node.keys
                if isinstance(key, ast.Constant) and isinstance(key.value, str)
            }
            if len(values) < 2 or len(values & domain) < 2:
                continue
            hits.append((node.lineno, "、".join(sorted(values))))
            continue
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


# ── ① 取值机只有一份 ────────────────────────────────────────────────────


def test_the_value_machine_is_the_schema_one() -> None:
    """**取值机 = schema 生成物里的那一份**（逐字相同 · 审计 **BV1** · **P2**）。

    ⚠️ **反例**：把 `CONTENT_KINDS` 改成手写字面量 → 本用例**红**。
    """
    assert get_args(Source.model_fields["kind"].annotation) == CONTENT_KINDS, (
        "取值机必须**逐字取自** schema 生成物（不许抄一份）"
    )


def test_the_api_layer_re_exports_the_value_machine() -> None:
    """**API 层是 re-export，不许抄一份**（与 `SOURCE_KINDS` 同款）。

    ⚠️ **反例**：在 `tool_api/stages.py` 里另写一份 `("editorial", "ugc")`
    → 本用例**红**（两个**各自可变**的元组 → 改一处、另一处还在）。
    """
    assert API_CONTENT_KINDS is CONTENT_KINDS
    assert API_CONTENT_KIND_LABELS is CONTENT_KIND_LABELS


def test_the_domain_literals_live_in_exactly_one_production_file() -> None:
    """**内容类型的取值机字面量只许有一处**（审计 **BV1** · **P2**）。

    ⚠️ **为什么这条承重**：抄一份 = **两处各说各话** → schema 改了一个取值、
    另一处还在 → **组包时写出一个 schema 不认的值**（当场被拒）或**界面能选、后端不认**。
    """
    domain = frozenset(CONTENT_KINDS)
    owner_hits = 0
    offenders: list[str] = []
    for path in _production_python_files():
        hits = _domain_literal_hits(path, domain)
        if not hits:
            continue
        relative = path.relative_to(REPO_ROOT).as_posix()
        if relative == CONTENT_KIND_LITERAL_OWNER:
            owner_hits += len(hits)
            continue
        for line, values in hits:
            offenders.append(f"{relative}:{line} → {values}")
    assert owner_hits >= 1, f"取值机字面量必须在 {CONTENT_KIND_LITERAL_OWNER} 里出现（实际 0 次）"
    assert not offenders, (
        "生产代码里不许出现第二份内容类型取值机字面量："
        + "；".join(offenders)
        + "（审计 BV1：两份字面量 = 两层各说各话）"
    )


def test_every_value_has_a_label() -> None:
    """**每个取值都有标签**（前端显示用 · 标签**不是**取值机）。

    ⚠️ **反例**：schema 加一个取值而忘了加标签 → 界面显示成键名 → 本用例**红**。
    """
    assert set(CONTENT_KIND_LABELS) == set(CONTENT_KINDS), (
        f"标签表 {sorted(CONTENT_KIND_LABELS)} 与取值机 {sorted(CONTENT_KINDS)} 不一致"
    )


# ── 端点 ────────────────────────────────────────────────────────────────


def test_the_endpoint_returns_the_value_machine(client: TestClient) -> None:
    """**端点给出取值机**（前端**不许自带一份** · 审计 **BV1** · **P2**）。

    ⚠️ **为什么前端不许自带**：自带 = **两处各说各话** → schema 改了、前端还在
    → **界面能选、后端不认**（**不报错**）。
    """
    response = client.get("/api/content-kinds")
    assert response.status_code == 200, response.text
    items = response.json()
    assert [str(item["key"]) for item in items] == list(CONTENT_KINDS), (
        "端点给出的取值机必须与真相源**逐项相同**（顺序也照它）"
    )
    for item in items:
        assert str(item["label"]) != "", "每一项都要有标签（前端只显示标签）"


# ── ② 登记要真值（拒绝型）────────────────────────────────────────────────


def test_the_registration_refuses_an_illegal_content_kind(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
) -> None:
    """**非法取值 → 当场拒**（422 · **不落库**）。

    ⚠️ **反例**：把 `MaterialRegister.content_kind` 改回自由 `str`
    → 本用例**红**（端点 201 · 库里落**任意字符串**）。
    """
    body = {**material_payload, "content_kind": "not-a-kind"}
    response = client.post("/api/materials", json=body)
    assert response.status_code == 422, response.text
    with db.session(settings.db_path) as conn:
        assert repository.get_material(conn, str(body["id"])) is None, (
            "非法取值必须**当场拒**（不许静默落库 · 审计 BV1）"
        )


def test_the_registration_refuses_a_missing_content_kind(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
) -> None:
    """**缺这一项 → 当场拒**（422 · **不许**「先记着以后补」）。

    ⚠️ **为什么必须是拒绝型**：`source.kind` 是**权属记录**
    → 缺了它就组不出**诚实的**包 → 不许留空 → **当场拒**。
    """
    body = dict(material_payload)
    del body["content_kind"]
    response = client.post("/api/materials", json=body)
    assert response.status_code == 422, response.text
    with db.session(settings.db_path) as conn:
        assert repository.get_material(conn, str(body["id"])) is None


# ── ③ 两条登记路径都落库 ────────────────────────────────────────────────


def test_the_two_registration_paths_store_the_registered_value(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
) -> None:
    """**两条登记路径都把它落库**（**从库里读回** · 审计 **BI1** 同款口径）。

    ⚠️ **为什么读库**：响应体只说明「请求合法」，**不说明**那一列进了库。
    """
    common = {**material_payload, "content_kind": "ugc"}
    direct = {**common, "id": "direct_song__fancam__edit01"}
    imported = {**common, "id": "imported_song__fancam__edit01"}

    assert client.post("/api/materials", json=direct).status_code == 201
    assert (
        client.post(
            "/api/imports",
            json={
                "source_kind": "url",
                "source": "https://example.com/clip",
                "material": imported,
            },
        ).status_code
        == 201
    )

    with db.session(settings.db_path) as conn:
        direct_row = repository.get_material(conn, str(direct["id"]))
        imported_row = repository.get_material(conn, str(imported["id"]))
    assert direct_row is not None
    assert imported_row is not None
    assert direct_row["content_kind"] == "ugc"
    assert imported_row["content_kind"] == "ugc", (
        "导入路径**不许**把内容类型静默丢掉（审计 BV1 / BI1）"
    )


# ── ④ 库层有 CHECK ─────────────────────────────────────────────────────


def test_the_database_refuses_an_illegal_content_kind(tmp_path: Path) -> None:
    """**库层有 CHECK**（绕过应用层直插 → `IntegrityError`）。

    ⚠️ **反例**：把这条 CHECK 删掉 → 直插 `not-a-kind` **被接受**（不报错）→ 红。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    with db.session(db_path) as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO materials (id, song, version_type, status, path, source_url, license,"
            " license_evidence, reviewer, reviewed_at, source_captured_at, content_kind,"
            " created_at, updated_at)"
            " VALUES ('m1__song__edit01', 'song', 'fancam', 'draft',"
            " 'materials/m1__song__edit01', 'https://example.com/src', 'owned', 'license/a.eml',"
            " 'tester', ?, ?, 'not-a-kind', ?, ?)",
            (NOW, NOW, NOW, NOW),
        )


# ── ⑤ 旧库幂等加列 ─────────────────────────────────────────────────────


def _old_schema_without_content_kind() -> str:
    """**去掉 `content_kind` 那一列**的建库脚本（= 旧库的结构）。

    ⚠️ **为什么从 `db.SCHEMA` 里改**：手抄一份 → 两份各说各话 → 改了一处、
    另一处还在 → **旧库造得不像真的旧库**。

    :returns: 建库脚本
    """
    without = re.sub(
        r"^\s*content_kind TEXT CHECK \(.*\),\n",
        "",
        db.SCHEMA,
        flags=re.M,
    )
    assert "content_kind TEXT CHECK" not in without, "旧库脚本必须真的少掉这一列"
    return without


def test_an_old_database_gets_the_column_without_being_rebuilt(tmp_path: Path) -> None:
    """**旧库（缺这一列）→ 幂等补上**（**不破坏已有库** · 审计 **BV1** · **P2**）。

    ⚠️ **为什么承重**：`CREATE TABLE IF NOT EXISTS` 对**已存在的表**是**空操作**
    → 旧库**永远**缺这一列 → 不补 → 组包时**每一行都缺真值**。

    ⚠️ **反例**：把 `db._add_missing_columns` 去掉 → 本用例**红**
    （旧库要么被拒、要么永远缺这一列）。
    """
    db_path = tmp_path / "tool.db"
    connection = sqlite3.connect(db_path)
    try:
        connection.executescript(_old_schema_without_content_kind())
        connection.execute(
            "INSERT INTO materials (id, song, version_type, status, path, source_url, license,"
            " license_evidence, reviewer, reviewed_at, source_captured_at, created_at, updated_at)"
            " VALUES ('old_song__fancam__edit01', 'song', 'fancam', 'draft',"
            " 'materials/old_song__fancam__edit01', 'https://example.com/src', 'owned',"
            " 'license/a.eml', 'tester', ?, ?, ?, ?)",
            (NOW, NOW, NOW, NOW),
        )
        connection.commit()
    finally:
        connection.close()

    db.init_db(db_path)

    with db.session(db_path) as conn:
        columns = {str(row["name"]) for row in conn.execute("PRAGMA table_info(materials)")}
        assert "content_kind" in columns, "旧库必须**补上**这一列（不破坏已有库）"
        kept = repository.get_material(conn, "old_song__fancam__edit01")
        assert kept is not None, "补列**不许**动已有的行"
        assert kept["content_kind"] is None, "旧行**没有真值**（组包时必须明确报错）"
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO materials (id, song, version_type, status, path, source_url,"
                " license, license_evidence, reviewer, reviewed_at, source_captured_at,"
                " content_kind, created_at, updated_at)"
                " VALUES ('m2__song__edit01', 'song', 'fancam', 'draft',"
                " 'materials/m2__song__edit01', 'https://example.com/src', 'owned',"
                " 'license/a.eml', 'tester', ?, ?, 'not-a-kind', ?, ?)",
                (NOW, NOW, NOW, NOW),
            )


def test_a_fresh_database_still_works(tmp_path: Path) -> None:
    """**新库照常**（幂等加列**不许**误伤正常路径 · **不许**变成「什么都拦」）。"""
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    db.init_db(db_path)
    with db.session(db_path) as conn:
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'materials'"
        ).fetchone()
    assert row is not None
    assert "content_kind" in str(row["sql"])
