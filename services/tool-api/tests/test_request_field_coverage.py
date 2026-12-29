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
from typing import Any, get_args, get_type_hints

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from helpers import SOURCE_DIR
from pydantic import BaseModel
from tool_api import Settings, create_app, db, repository
from tool_api.models import (
    AnnotationPatchIn,
    BatchTakedown,
    CandidateDecisionIn,
    FormationFacingPointIn,
    FormationMemberEditIn,
    FormationRootEditIn,
    FormationRootPointIn,
    ImportRequest,
    JobClearErrorRequest,
    JobCreate,
    JobProgressUpdate,
    JobRetryRequest,
    MaterialContentKindUpdate,
    MaterialRegister,
    MaterialStatusUpdate,
    MotionBatchIn,
    MotionBatchMemberIn,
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
    # ⚠️ **补录内容类型**（审计 **BW3** · **P3**）：只改那一列 → 落点是 `repository`。
    ("set_material_content_kind", MaterialContentKindUpdate, "body", None),
    ("create_request", RequestCreate, "body", None),
    ("update_request", RequestUpdate, "body", None),
    ("takedown_materials", BatchTakedown, "body", None),
    ("put_setting", SettingPut, "body", None),
    ("patch_material_annotations", AnnotationPatchIn, "body", None),
    # ⚠️ **批量写回**（审计 **BU2 / BU3**）：登记与写回**同一个请求** → 落点是
    # `motion_write.write_motion_batch`（写文件那一族 · 不是 `repository`）。
    ("put_material_motion_batch", MotionBatchIn, "body", None),
    ("put_material_motion_batch", MotionBatchMemberIn, "member", None),
    # ⚠️ **队形编辑**（实施计划 **T25**）：落盘层 = `formation_write`（写 `motion/*.bin`）。
    ("patch_material_member_root", FormationRootEditIn, "body", None),
    ("patch_material_member_root", FormationRootPointIn, "point", None),
    ("patch_material_member", FormationMemberEditIn, "body", None),
    ("patch_material_member", FormationFacingPointIn, "point", None),
    # ⚠️ **候选决策**（实施计划 **T26**）：落盘层 = `candidates`（写素材包 + 候选记录）。
    ("decide_material_candidate", CandidateDecisionIn, "body", None),
)

#: **不写库的路由**（写文件）用**另一族落盘层** —— 判据对两族**一视同仁**。
#:
#: ⚠️ **为什么要有这一族**：T23 的「写回标注」端点**不写库**（它写素材包文件）
#:   → 它的落点是 annotation_write.write_annotations（写 package.json）
#:   → 判据若只认 repository.*，那条路由**一个字段都不会被守**
#:   → 改成「按路由查它的落点前缀」→ **强度不变**（字段仍必须真的进实参）。
SINK_PREFIXES: dict[str, str] = {
    "patch_material_annotations": "annotation_write",
    # ⚠️ **批量写回落盘层**（审计 **BU2 / BU3**）：它写的是 `motion/*.bin` + `package.json`
    # → 落点是 `motion_write`（**写文件那一族** · 不写库）。
    "put_material_motion_batch": "motion_write",
    # ⚠️ **队形编辑写回**（T25）：它写的是 `motion/*.bin` → 落点是 `formation_write`。
    "patch_material_member_root": "formation_write",
    "patch_material_member": "formation_write",
    # ⚠️ **候选决策落盘层**（实施计划 **T26**）：它写素材包（`package.json`）
    #   + 候选记录（`materials/<id>/candidates.json`）→ 落点是 `candidates`。
    "decide_material_candidate": "candidates",
}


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


#: **「传下去」的判据**（审计 **BK2** · P3 —— 本文件的新增部分）。
#:
#: ⚠️ **为什么旧判据不够**：旧判据只验「字段**被读到**」→ 路由里
#: `title = body.title` 却把 `title=""` 传给仓储层 → **守门全绿**
#: （审计方的 **M-A** 变异实测：16 条全过、全量套件与基线**逐条相同** → **无人抓**）。
#: → 新判据验「字段**真的进了仓储调用的实参**」→ **M-A 必须转红**。

#: **仓储层**的调用前缀（判据只看**这一族**的调用）。
REPOSITORY_PREFIX: str = "repository"


def _assignments(node: ast.AST) -> dict[str, list[ast.expr]]:
    """路由函数里「局部变量 → 被赋的值」的对照。

    ⚠️ **为什么需要它**：请求体里的**嵌套模型**（`ImportRequest.material`）在路由里
    先被绑成局部变量（`material = body.material`）→ 判据要能**追一层**。

    :param node: 路由函数节点
    :returns: 变量名 → 被赋的值（一个变量可能被赋多次 → 全部记下）
    """
    result: dict[str, list[ast.expr]] = {}
    for child in ast.walk(node):
        if not isinstance(child, ast.Assign):
            continue
        for target in child.targets:
            if isinstance(target, ast.Name):
                result.setdefault(target.id, []).append(child.value)
    return result


def _sink_calls(node: ast.AST, prefix: str = REPOSITORY_PREFIX) -> list[ast.Call]:
    """路由函数里**全部** `<prefix>.*(...)` 调用（**落点层**）。

    :param node: 路由函数节点
    :param prefix: 落点层的模块前缀（写库的 = repository · 写文件的 = 另一族）
    :returns: 调用节点列表
    """
    calls: list[ast.Call] = []
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        func = child.func
        if (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id == prefix
        ):
            calls.append(child)
    return calls


def _reads_of(
    node: ast.AST,
    root: str,
    assignments: dict[str, list[ast.expr]],
    seen: frozenset[str] = frozenset(),
) -> set[str]:
    """一个表达式里**读到**的 `root.<字段>` 集合（**追一层局部变量**）。

    ⚠️ **为什么追一层**：路由常先把字段**算一下**再传
    （`resolved_source_kind = resolve_source_kind(body.source_kind, ...)`
    → 然后 `source_kind=resolved_source_kind`）→ 不追这一层就会**误报**。

    :param node: 表达式节点
    :param root: 载体名
    :param assignments: 局部变量对照
    :param seen: 已追过的变量（防环）
    :returns: 被读到的字段名集合
    """
    found: set[str] = set()
    for child in ast.walk(node):
        if (
            isinstance(child, ast.Attribute)
            and isinstance(child.value, ast.Name)
            and child.value.id == root
        ):
            found.add(child.attr)
        elif isinstance(child, ast.Name) and child.id in assignments and child.id not in seen:
            for value in assignments[child.id]:
                found |= _reads_of(value, root, assignments, seen | {child.id})
    return found


def _direct_reads_in_repository_arguments(
    function: ast.AST,
    root: str,
    assignments: dict[str, list[ast.expr]],
    prefix: str = REPOSITORY_PREFIX,
) -> set[str]:
    """仓储调用的实参里**读到**的 `root.<字段>` 集合。

    ⚠️ **为什么只看「实参里读到的」**：判据要能区分「**这一列的值被交出去了**」
    与「**恰好在别处读到了**」→ 只认**出现在仓储调用实参里**的读。

    :param function: 路由函数节点
    :param root: 载体名
    :param assignments: 局部变量对照
    :returns: 被读到的字段名集合
    """
    found: set[str] = set()
    for call in _sink_calls(function, prefix):
        arguments = [*call.args, *(keyword.value for keyword in call.keywords)]
        for argument in arguments:
            found |= _reads_of(argument, root, assignments)
    return found


def _local_names_used_in_repository_arguments(
    function: ast.AST, prefix: str = REPOSITORY_PREFIX
) -> set[str]:
    """仓储调用的实参里**用到**的局部变量名。

    :param function: 路由函数节点
    :returns: 变量名集合
    """
    used: set[str] = set()
    for call in _sink_calls(function, prefix):
        arguments = [*call.args, *(keyword.value for keyword in call.keywords)]
        for argument in arguments:
            for child in ast.walk(argument):
                if isinstance(child, ast.Name):
                    used.add(child.id)
    return used


def _is_sub_model_field(model: type[Any], field: str) -> bool:
    """某个字段的值**本身是不是一个模型**（请求体里的「嵌套的那一半」）。

    :param model: 请求模型
    :param field: 字段名
    :returns: 是不是嵌套模型
    """
    annotation = model.model_fields[field].annotation
    return isinstance(annotation, type) and issubclass(annotation, BaseModel)


def _sub_model_local(route: str, root: str) -> str | None:
    """**嵌套模型**在路由里绑成的局部变量名（**从对照表里查** → 不写死）。

    ⚠️ **为什么从对照表查**：对照表里已经有「`root = <source>.<字段>`」这一行
    → 嵌套模型的载体名 = **那张表的 `root`** → 不必再抄一份。

    :param route: 路由函数名
    :param root: 载体名
    :returns: 局部变量名（查不到时为 `None`）
    """
    for case_route, _case_model, case_root, case_source in FIELD_COVERAGE_CASES:
        if case_route == route and case_source == root:
            return case_root
    return None


@pytest.mark.parametrize(
    ("route", "model", "root", "source"),
    FIELD_COVERAGE_CASES,
    ids=[f"{case[0]}:{case[1].__name__}" for case in FIELD_COVERAGE_CASES],
)
def test_every_field_of_the_request_model_reaches_the_repository_call(
    route: str,
    model: type[Any],
    root: str,
    source: str | None,
) -> None:
    """**请求模型的每一个字段**都**真的传给了仓储层**（审计 **BK2** · P3）。

    ⚠️ **为什么这条承重**：旧守门只验「**被读到**」→ 「**读到了却没往下传**」
    （= `source_kind` 那个 bug 的**真正形态**）**抓不住** → 端点 **201** · 库里是空的
    → **不报错** → 照着实现就会出错。

    ⚠️ **反例（审计方的 M-A）**：路由里**读** `body.title` 却把 `title=""` 传给仓储层
    → 本用例**红**（旧守门**全绿**）。

    ⚠️ **反例 ②**：把导入路由里的 `material=repository.ImportMaterial(...)` 删掉
    → 素材那一半**根本没传下去** → 本用例**红**。
    """
    function = _route_function(route)
    assignments = _assignments(function)
    # ⚠️ **落点前缀按路由查**（写库的 = repository · 写文件的 = 另一族 · T23）。
    prefix = SINK_PREFIXES.get(route, REPOSITORY_PREFIX)
    direct = _direct_reads_in_repository_arguments(function, root, assignments, prefix)
    used = _local_names_used_in_repository_arguments(function, prefix)
    missing: list[str] = []
    for field in model.model_fields:
        if field in direct:
            continue
        # ⚠️ **嵌套模型**（`ImportRequest.material`）：它不是一个标量 →
        # 判据是「那个局部变量**真的被用进**了仓储调用」→
        # ⚠️ **诚实记账**：这一条**比标量那条弱**（局部变量在别的实参里出现也算）
        # → **承重的那条**是同一文件里的**运行期落库断言**（逐字段从库里读回）。
        if _is_sub_model_field(model, field):
            local = _sub_model_local(route, root)
            if local is not None and local in used:
                continue
        missing.append(field)
    assert not missing, (
        f"路由 {route} 没有把请求模型 {model.__name__} 的字段传下去：{sorted(missing)}"
        "（读到了却不传 = 端点 201、库里是空的 = 不报错 · 审计 BK2）"
    )


def _routes_taking_a_request_body(settings: Settings) -> list[tuple[str, type[BaseModel]]]:
    """**从应用本身**枚举「吃请求体的路由 × 请求模型」（审计 **BL2** · **P3**）。

    ⚠️ **为什么必须从运行时枚举**：旧判据从**对照表**出发
    （AST 扫 `app.py` 的注解 → 只认**已登记的模型名**）→ 新加一个吃**新模型**的路由
    → 漏登记**不会被发现** → 那条路由的字段**既不受 AST 守门也不受运行期守门**
    → 将来「**读了却不传**」在它身上**静默发生**（端点 **201** · 库里是空的 · **不报错**）。
    → 现在枚举**从 `app.routes` 来** → **新路由自动纳入**守门。

    ⚠️ **为什么用 `dependant.body_params` + `get_type_hints`**：FastAPI 的
    `route.body_field` 在当前版本下**恒为 `None`** → 取不到模型类。

    ⚠️ **为什么遇到「不认识形状的请求体」要报错**：请求体**不是模型**时
    （例如 `dict[str, Any]`）→ 守门**判不了** → 「登记了 ≠ 会被验」
    → **当场报错**，逼着守门跟着扩。

    :param settings: 运行配置（临时工作区）
    :returns: （路由函数名 · 请求模型）列表
    """
    app = create_app(settings)
    found: list[tuple[str, type[BaseModel]]] = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        body_params = getattr(route.dependant, "body_params", None) or []
        if not body_params:
            continue
        hints = get_type_hints(route.endpoint)
        for param in body_params:
            model = hints.get(param.name)
            assert model is not None, (
                f"路由 {route.endpoint.__name__} 的请求体参数 {param.name!r} 解析不出类型"
                "（守门判不了 → 当场报错 · 审计 BL2）"
            )
            assert isinstance(model, type) and issubclass(model, BaseModel), (
                f"路由 {route.endpoint.__name__} 的请求体不是模型而是 {model!r}"
                "（守门判不了这种形状 → 当场报错 · 审计 BL2）"
            )
            found.append((route.endpoint.__name__, model))
    return found


def _nested_models(model: type[BaseModel]) -> list[type[BaseModel]]:
    """请求模型里**嵌套着**的模型（**一层**）。

    ⚠️ **为什么要算嵌套**：导入路由吃的是 `ImportRequest`，而素材那一半
    藏在 `ImportRequest.material` 里 → 对照表里**另有一行**
    → 枚举若不算这一层 → 会把它**误判成漏登记**。

    ⚠️ **列表里的模型也算**（批量写回那一族 · 审计 **BU2**）：
    `MotionBatchIn.members` 是 `list[MotionBatchMemberIn]` → 那一族的字段
    （`member_id` / `data_base64`）**同样不许**「收下了却不落盘」
    → 枚举若不剥这一层 → 它们的字段**不受任何守门**。

    :param model: 请求模型
    :returns: 嵌套模型列表
    """
    nested: list[type[BaseModel]] = []
    for field in model.model_fields.values():
        annotation = field.annotation
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            nested.append(annotation)
            continue
        # ⚠️ **列表元素**：把 `list[Model]` 的元素类型也剥出来（**一层**）。
        args = get_args(annotation)
        if len(args) == 1:
            element = args[0]
            if isinstance(element, type) and issubclass(element, BaseModel):
                nested.append(element)
    return nested


def test_the_field_coverage_table_covers_every_route_that_takes_a_request_body(
    settings: Settings,
) -> None:
    """**对照表不许漏掉路由**（漏了 = 那条路由不受守）（审计 **BL2** · **P3**）。

    ⚠️ **为什么承重**：旧判据从**对照表**出发 → 只认**已登记的模型名**
    → 新加一个吃**新请求模型**的路由 → 漏登记**不会被发现**（审计方的实测：
    加了探针路由 → 守门 **38 passed 全绿**）→ 那条路由**不受任何守门**。

    ⚠️ **反例**：往 `app.py` 加一个吃**新请求模型**的路由却没登记进对照表
    → 本用例**红**（枚举从**运行时的 `app.routes`** 来 → 新路由**自动纳入**）。
    """
    table_pairs = {(case[0], case[1]) for case in FIELD_COVERAGE_CASES}
    runtime_pairs: set[tuple[str, type[BaseModel]]] = set()
    for route_name, model in _routes_taking_a_request_body(settings):
        runtime_pairs.add((route_name, model))
        for nested in _nested_models(model):
            runtime_pairs.add((route_name, nested))
    missing = sorted(
        f"{route_name}:{model.__name__}" for route_name, model in runtime_pairs - table_pairs
    )
    assert not missing, (
        f"这些路由吃了请求体却没登记进字段覆盖对照表：{missing}"
        "（审计 BL2：漏登记 = 那条路由的字段**既不受 AST 守门也不受运行期守门**）"
    )
    stale = sorted(
        f"{route_name}:{model.__name__}" for route_name, model in table_pairs - runtime_pairs
    )
    assert not stale, (
        f"对照表里这些「路由 × 模型」在应用里**不存在**：{stale}"
        "（审计 BL2：对照表与路由表**各说各话** → 要么路由改名了，要么模型换了）"
    )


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


# ═══════════════════════════════════════════════════════════════════════════
# **运行期落库断言**（审计 **BK2** · P3 —— 「每条路由 × 每个字段」真的落库）
# ═══════════════════════════════════════════════════════════════════════════
#
# ⚠️ **为什么还要这一层**：AST 守门守的是「**代码形状**」→ 它对「**嵌套模型**」那一层
# （`ImportRequest.material`）**判据较弱**（局部变量在别的实参里出现也算）
# → **承重的那条**是这里：**每个路由 × 每个字段**都送**特征值** → **从库里读回**比对
# （**不是**看响应体 —— 响应体只说明「请求合法」，**不说明**那一列进了库）。


def _read_job_row(settings: Settings, job_id: str) -> dict[str, Any]:
    """**从库里**读回一条作业行（不是看响应体）。

    :param settings: 运行配置
    :param job_id: 作业 id
    :returns: 作业行
    """
    with db.session(settings.db_path) as conn:
        row = repository.get_job(conn, job_id)
    assert row is not None, f"作业没有落库：{job_id}"
    return row


def _api_job(client: TestClient, **overrides: Any) -> str:
    """在 API 层建一条作业（**从未被领用** → `lease_epoch = 0`）。

    :param client: 测试客户端
    :param overrides: 请求体覆盖项
    :returns: 作业 id
    """
    body: dict[str, Any] = {
        "source_kind": "url",
        "source": "https://example.com/clip",
        "queue": "inference",
        "title": "样例作业",
    }
    body.update(overrides)
    response = client.post("/api/jobs", json=body)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def test_the_create_job_route_stores_every_accepted_field(
    client: TestClient,
    settings: Settings,
) -> None:
    """**`POST /api/jobs`**：每一个被收下的字段都**真的入库**（审计 **BK2** · P3）。"""
    response = client.post(
        "/api/jobs",
        json={
            "source_kind": "local",
            "source": "/tmp/clip.mp4",
            "queue": "export",
            "title": "特征标题",
        },
    )
    assert response.status_code == 201, response.text
    row = _read_job_row(settings, str(response.json()["id"]))
    assert row["title"] == "特征标题"
    assert row["source_kind"] == "local"
    assert row["source"] == "/tmp/clip.mp4"
    assert row["queue"] == "export"


def test_the_create_import_route_stores_every_accepted_field(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
) -> None:
    """**`POST /api/imports`**：作业那一半与素材那一半**都真的入库**（审计 **BK2** · P3）。"""
    material = _registration_body(
        material_payload,
        artist="特征艺人",
        source_kind="url",
        stage_rotation=0.25,
    )
    response = client.post(
        "/api/imports",
        json={
            "source_kind": "url",
            "source": "https://example.com/clip",
            "queue": "export",
            "title": "特征标题",
            "material": material,
        },
    )
    assert response.status_code == 201, response.text
    job = _read_job_row(settings, str(response.json()["job"]["id"]))
    assert job["title"] == "特征标题"
    assert job["source_kind"] == "url"
    assert job["source"] == "https://example.com/clip"
    assert job["queue"] == "export"
    assert job["material_id"] == material["id"]

    row = _read_material_row(settings, str(material["id"]))
    assert row["song"] == material["song"]
    assert row["artist"] == "特征艺人"
    assert row["version_type"] == material["version_type"]
    assert row["source_url"] == material["source_url"]
    assert row["license"] == material["license"]
    assert row["license_evidence"] == f"license/{material['license_evidence_filename']}"
    assert row["reviewer"] == material["reviewer"]
    assert row["reviewed_at"] == material["reviewed_at"]
    assert row["source_captured_at"] == material["source_captured_at"]
    assert row["source_kind"] == "url"
    assert float(row["stage_rotation"]) == 0.25


def test_the_update_job_route_stores_every_accepted_field(
    client: TestClient,
    settings: Settings,
) -> None:
    """**`PATCH /api/jobs/{id}`**：每一个被收下的字段都**真的入库**（审计 **BK2** · P3）。

    ⚠️ **比较基准那两个字段**（`expected_status` / `expected_lease_epoch`）**不是列**
    → 它们**可观察的效果**是「**基准不对 → 当场拒**」→ 这里断言 **409**。
    """
    job_id = _api_job(client)

    staged = client.patch(f"/api/jobs/{job_id}", json={"stage": "decoded"})
    assert staged.status_code == 200, staged.text
    progressed = client.patch(f"/api/jobs/{job_id}", json={"progress": 0.42})
    assert progressed.status_code == 200, progressed.text
    errored = client.patch(f"/api/jobs/{job_id}", json={"error": "特征报错"})
    assert errored.status_code == 200, errored.text
    running = client.patch(
        f"/api/jobs/{job_id}",
        json={"status": "running", "expected_status": "queued"},
    )
    assert running.status_code == 200, running.text

    row = _read_job_row(settings, job_id)
    assert row["stage"] == "decoded"
    assert float(row["progress"]) == 0.42
    assert row["error"] == "特征报错"
    assert row["status"] == "running"

    stale_status = client.patch(
        f"/api/jobs/{job_id}",
        json={"status": "done", "expected_status": "queued"},
    )
    assert stale_status.status_code == 409, stale_status.text
    stale_lease = client.patch(
        f"/api/jobs/{job_id}",
        json={"status": "done", "expected_status": "running", "expected_lease_epoch": 99},
    )
    assert stale_lease.status_code == 409, stale_lease.text


def test_the_retry_job_route_stores_the_accepted_field(
    client: TestClient,
    settings: Settings,
) -> None:
    """**`POST /api/jobs/{id}/retry`**：`expected_status` **当成了比较基准**。

    （审计 **BK2** · P3）
    """
    job_id = _api_job(client)
    failed = client.patch(
        f"/api/jobs/{job_id}",
        json={"status": "failed", "expected_status": "queued", "error": "boom"},
    )
    assert failed.status_code == 200, failed.text

    wrong = client.post(f"/api/jobs/{job_id}/retry", json={"expected_status": "canceled"})
    assert wrong.status_code == 409, wrong.text

    retried = client.post(f"/api/jobs/{job_id}/retry", json={"expected_status": "failed"})
    assert retried.status_code == 200, retried.text
    row = _read_job_row(settings, job_id)
    assert row["status"] == "queued"
    assert row["error"] is None


def test_the_clear_job_error_route_stores_the_accepted_field(
    client: TestClient,
    settings: Settings,
) -> None:
    """**`POST /api/jobs/{id}/clear-error`**：`expected_status` **当成了比较基准**。

    （审计 **BK2** · P3）
    """
    job_id = _api_job(client)
    failed = client.patch(
        f"/api/jobs/{job_id}",
        json={"status": "failed", "expected_status": "queued", "error": "boom"},
    )
    assert failed.status_code == 200, failed.text

    wrong = client.post(f"/api/jobs/{job_id}/clear-error", json={"expected_status": "canceled"})
    assert wrong.status_code == 422, wrong.text

    cleared = client.post(f"/api/jobs/{job_id}/clear-error", json={"expected_status": "failed"})
    assert cleared.status_code == 200, cleared.text
    row = _read_job_row(settings, job_id)
    assert row["error"] is None
    assert row["status"] == "failed"


def test_the_set_material_status_route_stores_the_accepted_field(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
) -> None:
    """**`PATCH /api/materials/{id}/status`**：状态位**真的入库**（审计 **BK2** · P3）。"""
    registered = client.post("/api/materials", json=material_payload)
    assert registered.status_code == 201, registered.text

    changed = client.patch(
        f"/api/materials/{material_payload['id']}/status",
        json={"status": "reviewed"},
    )
    assert changed.status_code == 200, changed.text
    row = _read_material_row(settings, material_payload["id"])
    assert row["status"] == "reviewed"


def test_the_create_request_route_stores_every_accepted_field(
    client: TestClient,
    settings: Settings,
) -> None:
    """**`POST /api/requests`**：每一个被收下的字段都**真的入库**（审计 **BK2** · P3）。"""
    response = client.post(
        "/api/requests",
        json={
            "song": "特征歌曲",
            "requester": "特征需求方",
            "source_channel": "wechat",
            "status": "planned",
            "material_id": "m1__song__edit01",
        },
    )
    assert response.status_code == 201, response.text
    with db.session(settings.db_path) as conn:
        rows = repository.list_requests(conn)
    assert len(rows) == 1
    row = rows[0]
    assert row["song"] == "特征歌曲"
    assert row["requester"] == "特征需求方"
    assert row["source_channel"] == "wechat"
    assert row["status"] == "planned"
    assert row["material_id"] == "m1__song__edit01"


def test_the_update_request_route_stores_every_accepted_field(
    client: TestClient,
    settings: Settings,
) -> None:
    """**`PATCH /api/requests/{id}`**：每一个被收下的字段都**真的入库**（审计 **BK2** · P3）。"""
    created = client.post(
        "/api/requests",
        json={
            "song": "特征歌曲",
            "requester": "特征需求方",
            "source_channel": "wechat",
        },
    )
    assert created.status_code == 201, created.text
    request_id = int(created.json()["id"])

    updated = client.patch(
        f"/api/requests/{request_id}",
        json={
            "status": "fulfilled",
            "material_id": "m2__song__edit02",
            "notified_at": "2026-12-28T09:00:00+00:00",
        },
    )
    assert updated.status_code == 200, updated.text
    with db.session(settings.db_path) as conn:
        rows = repository.list_requests(conn)
    row = rows[0]
    assert row["status"] == "fulfilled"
    assert row["material_id"] == "m2__song__edit02"
    assert row["notified_at"] == "2026-12-28T09:00:00+00:00"


def test_the_takedown_materials_route_stores_the_accepted_field(
    client: TestClient,
    settings: Settings,
    material_payload: dict[str, str],
) -> None:
    """**`POST /api/materials/takedown`**：`ids` **真的落库**（审计 **BK2** · P3）。"""
    first = {**material_payload, "id": "first__song__edit01"}
    second = {**material_payload, "id": "second__song__edit02"}
    for payload in (first, second):
        assert client.post("/api/materials", json=payload).status_code == 201

    taken = client.post("/api/materials/takedown", json={"ids": [first["id"], second["id"]]})
    assert taken.status_code == 200, taken.text
    for material_id in (str(first["id"]), str(second["id"])):
        row = _read_material_row(settings, material_id)
        assert row["status"] == "taken_down"


def test_the_put_setting_route_stores_the_accepted_field(
    client: TestClient,
    settings: Settings,
) -> None:
    """**`PUT /api/settings/{key}`**：`value` **真的落库**（审计 **BK2** · P3）。"""
    response = client.put("/api/settings/probe_key", json={"value": "特征值"})
    assert response.status_code == 200, response.text
    with db.session(settings.db_path) as conn:
        assert repository.get_setting(conn, "probe_key") == "特征值"
