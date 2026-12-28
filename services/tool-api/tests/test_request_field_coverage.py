"""**请求模型的字段覆盖**（审计 **BI1** · P2 —— 「**收下了但不落库**」）。

⚠️ **本文件守的是本项目最贵的那类洞**：**请求体里收下了、却没被传下去**
→ 端点返回 **201**、库里那一列是空的 → **全程不报错** → 照着实现就会出错。

**审计方在 `BI1` 里抓到的那一条**：
`POST /api/materials` 收下 `artist` 却**静默丢弃**（导入路径正常 · 直接登记路径丢）
→ 两条路径行为不一致 → 素材库里搜不到艺人 → 组包时 `song.artist` 为空。

⚠️ **本文件不是只钉 `artist` 一个字段**：
① **AST 级守门**：**每一个请求模型的每一个字段**都必须在**它自己的路由**里被读到
   （模型清单从 Pydantic 的 `model_fields` **现取** → 后端加一个字段 → 守门立刻红）；
② **运行期守门**：**两条登记路径**落库的**逐字段**值（**从库里读回**，不是看响应体）；
③ **两条路径的**逐字段**一致性**（同一份登记内容 → 两条路径落库**逐字段相同**）。
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from helpers import SOURCE_DIR
from tool_api import Settings, db, repository
from tool_api.models import (
    BatchTakedown,
    ImportRequest,
    JobClearErrorRequest,
    JobCreate,
    JobProgressUpdate,
    JobRetryRequest,
    MaterialRegister,
    MaterialStatusUpdate,
    RequestCreate,
    RequestUpdate,
    SettingPut,
)

#: 路由所在的源文件（**源码级守门**扫的就是它）。
APP_SOURCE: Path = SOURCE_DIR / "app.py"

#: **「路由 × 请求模型 × 该模型在路由里的载体」**的对照表。
#:
#: ⚠️ **为什么这张表是手工的**：路由函数是 `create_app` 里的**闭包** → 运行时**取不到**
#: 「哪个路由吃哪个模型」→ 只能写死这张对照表 → 而它一旦漏了一条路由，
#: 那条路由就**不受守** → 所以**下面那条用例会断言这张表覆盖了 app.py 里的全部路由**。
#:
#: · `route` = 路由函数名（`app.py` 里的 `def`）；
#: · `model` = 它吃的请求模型；
#: · `root` = 该模型在路由里的**载体表达式**（`body` 或 `material`）；
#: · `source` = `root` 的来源（`None` = 路由参数；否则 = `root = <source>.<字段>`）。
FIELD_COVERAGE_CASES: tuple[tuple[str, type[Any], str, str | None], ...] = (
    ("create_job", JobCreate, "body", None),
    ("create_import", ImportRequest, "body", None),
    ("create_import", MaterialRegister, "material", "body"),
    ("register_material", MaterialRegister, "body", None),
    ("update_job", JobProgressUpdate, "body", None),
    ("retry_job", JobRetryRequest, "body", None),
    ("clear_job_error", JobClearErrorRequest, "body", None),
    ("set_material_status", MaterialStatusUpdate, "body", None),
    ("create_request", RequestCreate, "body", None),
    ("update_request", RequestUpdate, "body", None),
    ("takedown_materials", BatchTakedown, "body", None),
    ("put_setting", SettingPut, "body", None),
)


def _app_tree() -> ast.Module:
    """解析 `app.py`。

    :returns: 语法树
    """
    return ast.parse(APP_SOURCE.read_text(encoding="utf-8"))


def _route_function(route: str) -> ast.FunctionDef:
    """取某个路由函数的语法节点。

    :param route: 路由函数名
    :returns: 语法节点
    """
    for node in ast.walk(_app_tree()):
        if isinstance(node, ast.FunctionDef) and node.name == route:
            return node
    raise AssertionError(f"app.py 里没有这个路由函数：{route}（路由被改名 → 守门要跟着改）")


def _read_fields(node: ast.AST, root: str) -> set[str]:
    """取「以 `root` 为根」的属性访问里**读到的字段名**。

    ⚠️ **只取一层**（`root.<字段>`）→ 嵌套模型（`material.<字段>`）由
    `_is_bound_to` 确认那个载体**确实**来自请求体。

    :param node: 语法节点
    :param root: 载体名
    :returns: 字段名集合
    """
    fields: set[str] = set()
    for child in ast.walk(node):
        if (
            isinstance(child, ast.Attribute)
            and isinstance(child.value, ast.Name)
            and child.value.id == root
        ):
            fields.add(child.attr)
    return fields


def _is_bound_to(node: ast.AST, name: str, source: str) -> bool:
    """断言某个载体**确实**是从请求体的某个字段上取下来的。

    :param node: 语法节点
    :param name: 载体名
    :param source: 来源载体名
    :returns: 是不是 `name = source.<字段>` 这种绑定
    """
    for child in ast.walk(node):
        if not isinstance(child, ast.Assign):
            continue
        value = child.value
        if not (
            isinstance(value, ast.Attribute)
            and isinstance(value.value, ast.Name)
            and value.value.id == source
        ):
            continue
        for target in child.targets:
            if isinstance(target, ast.Name) and target.id == name:
                return True
    return False


@pytest.mark.parametrize(
    ("route", "model", "root", "source"),
    FIELD_COVERAGE_CASES,
    ids=[f"{case[0]}:{case[1].__name__}" for case in FIELD_COVERAGE_CASES],
)
def test_every_field_of_the_request_model_is_read_by_its_route(
    route: str,
    model: type[Any],
    root: str,
    source: str | None,
) -> None:
    """**请求模型的每一个字段**都必须在**它自己的路由**里被读到（审计 **BI1** · P2）。

    ⚠️ **为什么是「读」而不是「传」**：路由里**读了**那个字段，才可能把它传下去；
    **没读** = 那一列**收下了但不落库** → 端点返回 **201**、库里是空的 → **不报错**。

    ⚠️ **反例 ①**（审计方抓到的）：把直接登记路由里的 `artist=body.artist` 删掉
    → `MaterialRegister.artist` **没被读到** → 本用例**红**。
    ⚠️ **反例 ②**：把导入路由里 `material.source_kind` 换成只读 `body.source_kind`
    → 素材自己带的那一份被**静默丢弃** → 本用例**红**。
    ⚠️ **反例 ③**：后端往 `MaterialRegister` **加一个字段** → 路由没读它 → 本用例**红**
    （**模型清单是现取的** → 不写死字段名）。
    """
    function = _route_function(route)
    if source is not None:
        assert _is_bound_to(function, root, source), (
            f"路由 {route} 里的载体 {root} 必须来自 {source} 的请求字段"
            "（否则这条守门查的根本不是请求体）"
        )
    read = _read_fields(function, root)
    missing = sorted(set(model.model_fields) - read)
    assert not missing, (
        f"路由 {route} 没有读请求模型 {model.__name__} 的字段：{missing}"
        "（收下了但不落库 = 静默丢弃 = 本项目最贵的那类洞 · 审计 BI1）"
    )


def test_the_field_coverage_table_covers_every_route_that_takes_a_request_body() -> None:
    """**对照表不许漏掉路由**（漏了 = 那条路由不受守）。

    ⚠️ **反例**：新增一个吃请求体的路由却没登记进对照表 → 本用例**红**。
    """
    covered = {case[0] for case in FIELD_COVERAGE_CASES}
    actual: set[str] = set()
    for node in ast.walk(_app_tree()):
        if not isinstance(node, ast.FunctionDef):
            continue
        for argument in node.args.args:
            if argument.annotation is None:
                continue
            annotation = ast.unparse(argument.annotation)
            if annotation.startswith("Body") or annotation in {
                model.__name__ for _, model, _, _ in FIELD_COVERAGE_CASES
            }:
                actual.add(node.name)
    missing = sorted(actual - covered)
    assert not missing, f"这些路由吃了请求体却没登记进字段覆盖对照表：{missing}（审计 BI1）"


def _registration_body(material_payload: dict[str, str], **overrides: Any) -> dict[str, Any]:
    """一条**字段齐全**的素材登记内容。

    :param material_payload: 基础登记内容
    :param overrides: 覆盖项
    :returns: 登记内容
    """
    body: dict[str, Any] = dict(material_payload)
    body.update(overrides)
    return body


def _read_material_row(settings: Settings, material_id: str) -> dict[str, Any]:
    """**从库里**读回一条素材行（不是看响应体）。

    :param settings: 运行配置
    :param material_id: 素材 id
    :returns: 素材行
    """
    with db.session(settings.db_path) as conn:
        row = repository.get_material(conn, material_id)
    assert row is not None, f"素材没有落库：{material_id}"
    return row


def test_the_direct_registration_path_stores_every_field_it_accepted(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
) -> None:
    """**直接登记路径**：**每一个**被收下的字段都**真的入库**（审计 **BI1** · P2）。

    ⚠️ **为什么必须读库**：端点返回 **201** 只说明「请求合法」，
    **不说明**那一列进了库 → 旧写法的 `artist` 就是这样被**静默丢弃**的。

    ⚠️ **反例**：把路由里的 `artist=body.artist` 删掉 → 本用例**红**。
    """
    body = _registration_body(
        material_payload,
        artist="NewJeans",
        source_kind="url",
        stage_rotation=1.25,
    )
    response = client.post("/api/materials", json=body)
    assert response.status_code == 201, response.text

    row = _read_material_row(settings, body["id"])
    assert row["song"] == body["song"]
    assert row["artist"] == "NewJeans", "艺人必须真的入库（审计 BI1）"
    assert row["version_type"] == body["version_type"]
    assert row["source_url"] == body["source_url"]
    assert row["license"] == body["license"]
    assert row["license_evidence"] == f"license/{body['license_evidence_filename']}"
    assert row["reviewer"] == body["reviewer"]
    assert row["reviewed_at"] == body["reviewed_at"]
    assert row["source_captured_at"] == body["source_captured_at"]
    assert row["source_kind"] == "url"
    assert float(row["stage_rotation"]) == 1.25


def test_the_import_path_stores_every_field_it_accepted(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
) -> None:
    """**导入路径**：**每一个**被收下的字段都**真的入库**（审计 **BI1** · P2）。

    ⚠️ **反例**：把导入路由里的 `artist=material.artist` 删掉 → 本用例**红**。
    """
    # ⚠️ **素材自带的 `source_kind` 必须与请求级的一致**（审计 **BK1** · **P2**）：
    # 旧写法让「素材那份优先」→ 两行可以各落各的 → 来源记录被**静默改写**。
    material = _registration_body(
        material_payload,
        artist="NewJeans",
        source_kind="url",
        stage_rotation=-0.5,
    )
    response = client.post(
        "/api/imports",
        json={
            "source_kind": "url",
            "source": "https://example.com/clip",
            "material": material,
        },
    )
    assert response.status_code == 201, response.text

    row = _read_material_row(settings, material["id"])
    assert row["song"] == material["song"]
    assert row["artist"] == "NewJeans", "艺人必须真的入库（审计 BI1）"
    assert row["version_type"] == material["version_type"]
    assert row["source_url"] == material["source_url"]
    assert row["license"] == material["license"]
    assert row["license_evidence"] == f"license/{material['license_evidence_filename']}"
    assert row["reviewer"] == material["reviewer"]
    assert row["reviewed_at"] == material["reviewed_at"]
    assert row["source_captured_at"] == material["source_captured_at"]
    # ⚠️ **两行同值**（审计 **BK1** · **P2**）→ 素材自带的那一份**不许**被静默丢弃，
    # 也不许与请求级**各说各话**（不一致 → **当场拒**）。
    assert row["source_kind"] == "url"
    assert float(row["stage_rotation"]) == -0.5


def test_the_two_registration_paths_store_the_same_fields(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
) -> None:
    """**两条登记路径落库的字段逐项相同**（审计 **BI1** · P2 —— 行为不许不一致）。

    ⚠️ **为什么这条承重**：审计方抓到的正是「导入路径正常 · 直接登记路径丢 `artist`」
    → **同一条登记内容，两条路径落库必须一样** → 差异即漏传。

    ⚠️ **反例**：只在其中一条路径上补 `artist=...` → 本用例**红**。
    """
    common = _registration_body(
        material_payload,
        artist="NewJeans",
        source_kind="url",
        stage_rotation=0.75,
    )
    direct = {**common, "id": "direct_song__fancam__edit01"}
    imported = {**common, "id": "imported_song__fancam__edit01"}

    direct_response = client.post("/api/materials", json=direct)
    assert direct_response.status_code == 201, direct_response.text
    import_response = client.post(
        "/api/imports",
        json={
            "source_kind": "url",
            "source": "https://example.com/clip",
            "material": imported,
        },
    )
    assert import_response.status_code == 201, import_response.text

    direct_row = _read_material_row(settings, direct["id"])
    import_row = _read_material_row(settings, imported["id"])
    compared = (
        "song",
        "artist",
        "version_type",
        "status",
        "source_url",
        "license",
        "license_evidence",
        "reviewer",
        "reviewed_at",
        "source_kind",
        "source_captured_at",
        "stage_rotation",
    )
    for column in compared:
        assert direct_row[column] == import_row[column], (
            f"两条登记路径的 {column} 不一致（审计 BI1：静默丢弃就是这种形态）"
        )
