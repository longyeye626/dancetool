"""`pipeline/formation.py` 的单测（阶段 ② · T16）。

逐条覆盖**第四十六轮 §7Y.2「T16 准入清单」**的硬约束（每条都有**真能触发它的反例**）：

1. **root = 髋部在地面上的水平投影**（`root.y = 0`）；
2. **单人 = 像素代理 → root**；3. **多成员队形 = 人工标注**（不许假装自动多目标）；
4. **root 轨的布局**（stride = 3 · 无 `skeleton`）；
5. **root 轨的 facing ≠ full 轨的偏移量**；
6. **scale 自洽**（不许再乘一次 `scale`）；
7. **`start_index` 的全局帧基准**（与朝向登记同一套）；
8. **`stage_rotation` 属 T17**（不旋 root）；9. **节拍产物不是走位数据源**；
10. **契约零变化**（root 轨的规格与 schema 逐字对齐）。

⚠️ 本文件**不依赖 MediaPipe、不联网**（用**合成关节序列**）。
⚠️ **期望值是手算的**（不复用生产代码的公式）→ 否则断言会变成「用同一个式子自证」。
"""

from __future__ import annotations

import ast
import json
import math
import re
import struct
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
from pipeline.assemble import FULL_STRIDE, FullFrame, pack_full_track, pack_root_track
from pipeline.facing import resolve_facing
from pipeline.formation import (
    MANUAL_SOURCE,
    PIXEL_PROXY_SOURCE,
    ROOT_TRACK_FORMAT,
    ROOT_TRACK_LAYOUT,
    ROOT_TRACK_STRIDE,
    STAGE_X_RANGE_M,
    STAGE_Z_RANGE_M,
    FormationError,
    RootSample,
    build_root_track,
    pixel_proxy_root,
    root_from_hips,
)
from pipeline.generated.material_models import Track as GeneratedTrack
from pipeline.joints import JOINT_NAMES, JointFrame, map_frame
from pipeline.transform import to_world
from source_guards import (
    ROTATION_PATTERN,
    SRC_DIR,
    assert_legal_python,
    assert_no_identifier_matching,
    assert_no_imported_module,
    assert_no_rotation_entry,
    public_api_names,
)
from synthetic_pose import PROJECT_FIGURE, mp_landmarks_from_project

#: **schema 的唯一真相源**（包内轨道的布局写死在它那里）。
SCHEMA_PATH = Path(__file__).resolve().parents[3] / "schema" / "material.schema.json"

#: **手算**的合成人偶的身高估计（局部单位）：
#: `h = (鼻尖局部高 + 0.15 m 头顶补偿) − 最低脚局部 y = (0.62 + 0.15) − (−0.97) = 1.74`
SYNTHETIC_HEIGHT_M: float = 1.74


def _figure(**overrides: tuple[float, float, float]) -> dict[str, tuple[float, float, float]]:
    """假人偶坐标表（默认 `PROJECT_FIGURE` + 覆盖）。

    :param overrides: 关节名 → 坐标
    :returns: 坐标表
    """
    figure = {name: tuple(point) for name, point in PROJECT_FIGURE.items()}
    figure.update(overrides)
    return figure


def _frame(
    figure: Mapping[str, tuple[float, float, float]] | None = None,
) -> JointFrame:
    """造一帧（走 **T13 的映射链路** → 本项目坐标系）。

    :param figure: 项目坐标表（默认 `PROJECT_FIGURE`）
    :returns: 一帧的 19 个关节读数
    """
    source = dict(PROJECT_FIGURE) if figure is None else dict(figure)
    return map_frame(tuple(mp_landmarks_from_project(source)))


def _swapped_shoulders() -> dict[str, tuple[float, float, float]]:
    """**左右标签认反**的假人偶（产生一次 180° 翻转 → 产生一条消歧登记）。

    :returns: 坐标表
    """
    return _figure(
        l_shoulder=PROJECT_FIGURE["r_shoulder"],
        r_shoulder=PROJECT_FIGURE["l_shoulder"],
    )


# ------------------------------------------------- ① root = 髋部在地面上的水平投影


def test_the_root_is_the_horizontal_projection_of_the_hips() -> None:
    """**root = 髋部在地面上的水平投影**（`root.y = 0`）。

    ⚠️ **若把 `root.y` 写成髋高**（或任何非 0 值）→ root 不再是**地面投影**
    → `transform.to_world` 会直接抛错 → 这条立刻变红。
    """
    frame = _frame()
    world = to_world(frame, root=(0.0, 0.0, 0.0), hip_height=0.95, scale=1.0)

    root = root_from_hips(world)
    hips = world[0]
    assert hips is not None

    assert root[1] == 0.0
    assert root[0] == pytest.approx(hips[0])
    assert root[2] == pytest.approx(hips[2])


def test_a_missing_hip_is_reported_instead_of_guessed() -> None:
    """`hips` 缺失 → **明确报错**（不许拿 0 冒充）。"""
    world: list[tuple[float, float, float] | None] = [(0.0, 0.0, 0.0)] * 19
    world[0] = None

    with pytest.raises(FormationError):
        root_from_hips(tuple(world))


# ------------------------------------------------- ② 单人 = 像素代理 → root


def test_the_pixel_proxy_maps_the_image_axes_to_the_stage_axes() -> None:
    """**像素代理** → 舞台坐标（米）：符号与范围**写死**。

    ⚠️ **符号不能想当然**：旧坐标系（+X = 解剖学右）下必须写 `x = -normalize(px)`
    → 改成右手系后**取反号**会正好把队形图左右翻转，且**不报错**（方案 §5.5.4）。

    **若把 x 或 z 的符号取反**，这条立刻变红。
    """
    assert pixel_proxy_root(0.0, 0.0) == pytest.approx((STAGE_X_RANGE_M[0], STAGE_Z_RANGE_M[0]))
    assert pixel_proxy_root(1.0, 1.0) == pytest.approx((STAGE_X_RANGE_M[1], STAGE_Z_RANGE_M[1]))
    assert pixel_proxy_root(0.5, 0.5) == pytest.approx((0.0, 0.0))

    # 图像右 = 材料帧的 +X（不取反）；图像下 = 材料帧的 +Z
    assert pixel_proxy_root(0.75, 0.25)[0] > pixel_proxy_root(0.25, 0.25)[0]
    assert pixel_proxy_root(0.5, 0.75)[1] > pixel_proxy_root(0.5, 0.25)[1]

    # 舞台范围（`AGENTS.md` §3.1）
    assert STAGE_X_RANGE_M == (-3.0, 3.0)
    assert STAGE_Z_RANGE_M == (-4.0, 4.0)

    with pytest.raises(FormationError):
        pixel_proxy_root(1.5, 0.5)
    with pytest.raises(FormationError):
        pixel_proxy_root(0.5, -0.1)


# ------------------------------------------------- ③ 多成员队形 = 人工标注


def test_the_multi_member_formation_must_come_from_manual_annotation() -> None:
    """**多成员队形只能人工标注** —— 不许有「自动多目标」这条来源。

    ⚠️ MediaPipe 是**单人**检测器 → v1 的多成员队形**一律人工标注**（方案 §5.5.4）
    → **不许**假装有自动多目标检测。

    **若给 `source` 塞一个「自动多成员」的值**，这条立刻变红。
    """
    with pytest.raises(FormationError):
        build_root_track(
            member_id="a",
            roots=[(0.0, 0.0)],
            facings=[0.0],
            source="auto_multi",  # type: ignore[arg-type]
        )

    manual = build_root_track(
        member_id="b",
        roots=[(0.0, 0.0), (0.1, 0.2)],
        facings=[0.0, 0.0],
        source=MANUAL_SOURCE,
    )
    assert manual.source == MANUAL_SOURCE
    assert manual.frame_count == 2


def test_formation_exposes_no_multi_person_detection_entry() -> None:
    """**不许**开「自动多目标」的入口（API 层面的守卫）。

    ⚠️ **若有人给本模块加一个 `detect_members` / `multi_track` 之类的入口**，这条立刻变红。
    """
    from pipeline import formation

    hits = sorted(
        name
        for name in public_api_names(formation)
        if re.search(r"detect|multi|people|person", name, re.IGNORECASE)
    )
    assert hits == [], f"v1 不许有自动多成员检测的入口：{hits}"


# ------------------------------------------------- ④ root 轨的布局（schema 已定）


def test_the_root_track_layout_matches_the_schema() -> None:
    """**root 轨的布局**与 schema **逐字对齐**（stride = 3 · 格式 · 布局）。

    ⚠️ **契约零变化** —— schema 里这三个值**早已存在**，本模块**只消费**。
    **若把 `ROOT_TRACK_STRIDE` 改成 77**（或改了格式 / 布局常量），这条立刻变红。
    """
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    track_schema = schema["$defs"]["track"]

    assert track_schema["properties"]["root_format"]["const"] == ROOT_TRACK_FORMAT
    assert track_schema["properties"]["root_layout"]["const"] == ROOT_TRACK_LAYOUT
    assert ROOT_TRACK_STRIDE == 3
    assert ROOT_TRACK_FORMAT == "bin_root_f32_v1"
    assert ROOT_TRACK_LAYOUT == "xz_facing"


def test_the_root_track_spec_has_no_skeleton_and_validates() -> None:
    """**root 轨无 `skeleton`** —— schema 对 `kind == "root"` 明确**禁止**该字段。

    ⚠️ `additionalProperties: false` → 给了 `skeleton` 就是**非法**的包。
    **若 `to_track_spec` 塞进 `skeleton`**，这条立刻变红。

    另外：**生成的 Pydantic 模型**必须接受这条轨道记录（= 与 schema 同源）。
    """
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    rules = schema["$defs"]["track"]["allOf"]
    root_rules = [
        rule
        for rule in rules
        if rule.get("if", {}).get("properties", {}).get("kind", {}).get("const") == "root"
    ]
    assert root_rules, "schema 必须保留「root 轨禁 skeleton」的规则"
    assert "not" in root_rules[0]["then"]

    track = build_root_track(member_id="a", roots=[(0.0, 0.0)], facings=[0.0], source=MANUAL_SOURCE)
    spec = track.to_track_spec(data="motion/a.bin")

    assert "skeleton" not in spec
    assert spec["kind"] == "root"
    assert spec["root_format"] == "bin_root_f32_v1"
    assert spec["root_layout"] == "xz_facing"
    assert spec["start_index"] == 0

    # 同源校验：生成的 Pydantic 模型（由 schema 生成）必须接受它
    GeneratedTrack(**spec)


# ------------------------------------------------- ⑤ root 轨的 facing ≠ full 轨的偏移量


def test_the_root_track_facing_sits_at_the_third_float_of_its_own_stride() -> None:
    """**对着字节布局的断言**（第四十九轮 · 附录 B 的 T18 条目点名的那条守卫）。

    ⚠️ 原守卫只禁「`formation.py` 里不许出现**字面量 77**」→ 写成 `19*3+19+1`
    就**绕过** → 现在改成**对着字节布局**断言：
    root 轨的 facing 在 **stride 3 的第 3 个 float**，
    full 轨的 facing 在 **stride 77 的第 77 个 float** → 两者**不许**混用。

    **若把 root 轨的 facing 写到别的落位**（或把 full 轨的偏移量用到 root 轨上），
    这条立刻变红。
    """
    root_bytes = pack_root_track([RootSample(x=1.0, z=2.0, facing=0.5)])
    assert len(root_bytes) == ROOT_TRACK_STRIDE * 4
    assert struct.unpack("<3f", root_bytes) == pytest.approx((1.0, 2.0, 0.5))

    frame = FullFrame(
        joints=tuple((0.0, 0.0, 0.0) for _ in range(19)),
        confidences=tuple(0.9 for _ in range(19)),
        facing=0.25,
    )
    full_bytes = pack_full_track([frame])
    assert len(full_bytes) == FULL_STRIDE * 4
    values = struct.unpack("<77f", full_bytes)
    assert values[76] == pytest.approx(0.25)
    assert values[2] == pytest.approx(0.0)
    assert ROOT_TRACK_STRIDE != FULL_STRIDE


def test_the_root_does_not_multiply_the_scale_again() -> None:
    """**root 的 x / z 是世界坐标**（**已经乘过 `scale`**）→ **不许**再乘一次。

    ⚠️ 漏乘 / 多乘 → 走位与骨架**不同尺度** → 队形图里高矮不一 → **不报错**。
    ⚠️ **不许**拿**缩放前**的局部坐标当走位（同样不同尺度）。

    **若 `root_from_hips` 里再乘一次 `scale`**（或改用局部坐标），这条立刻变红。
    """
    scale = 2.0
    frame = _frame()
    world = to_world(frame, root=(0.0, 0.0, 0.0), hip_height=0.95, scale=scale)

    root = root_from_hips(world)
    local_hips = frame.position_of("hips")
    assert local_hips is not None

    # 世界坐标 = local × scale（**已经乘过**）→ root 必须**原样**取世界坐标
    assert root[0] == pytest.approx(local_hips[0] * scale)
    assert root[2] == pytest.approx(local_hips[2] * scale)

    # 旧式一：再乘一次 scale → 必错
    assert root[0] != pytest.approx(local_hips[0] * scale * scale)
    # 旧式二：拿缩放前的局部坐标当走位 → 必错
    assert root[0] != pytest.approx(local_hips[0])


# ------------------------------------------------- ⑦ start_index 的全局帧基准


def _root_from_hips_names(tree: ast.AST) -> set[str]:
    """本文件里**指向** `root_from_hips` 的**名字**（含**导入别名**）。

    ⚠️ **为什么别名也要认**（第四十九轮 **AV4**）：审计实测三种回灌写法
    （**别名** / **`**kwargs`** / **元组**）**全部存活** → 只认**字面名**不够。

    :param tree: 已解析的语法树
    :returns: 名字集合（含 `root_from_hips` 本身）
    """
    names: set[str] = {"root_from_hips"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "root_from_hips":
                    names.add(alias.asname or alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.endswith("root_from_hips"):
                    names.add(alias.asname or alias.name.split(".")[-1])
    return names


def _is_call_to(node: ast.AST, names: set[str]) -> bool:
    """某个表达式是不是**对给定名字的调用**。

    :param node: 表达式
    :param names: 名字集合
    :returns: 是则 `True`
    """
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id in names
    if isinstance(func, ast.Attribute):
        return func.attr in names
    return False


def _contains_call(node: ast.AST, names: set[str]) -> bool:
    """表达式**树里**有没有对给定名字的调用（**任意深度**）。

    :param node: 表达式
    :param names: 名字集合
    :returns: 有则 `True`
    """
    return any(_is_call_to(child, names) for child in ast.walk(node))


def _contains_name(node: ast.AST, names: set[str]) -> bool:
    """表达式**树里**有没有用到给定名字（**任意深度**：元组 / 下标 / 字典都算）。

    :param node: 表达式
    :param names: 名字集合
    :returns: 有则 `True`
    """
    return any(isinstance(child, ast.Name) and child.id in names for child in ast.walk(node))


def _re_injection_sites(paths: Sequence[Path]) -> list[str]:
    """找出「把 `root_from_hips` 的产出**回灌**给 `to_world`」的位置（**AST 级**）。

    ⚠️ **五种写法都算回灌**（第四十九轮 **AV4** 整改 —— 原判据只认两种）：
    ① **直接** `to_world(..., root=root_from_hips(...))`；
    ② **赋值** `x = root_from_hips(...)` 之后 `to_world(..., root=x)`；
    ③ **别名**：`from pipeline.formation import root_from_hips as _rfh` → `_rfh(...)`；
    ④ **`**kwargs` 形式**：`to_world(frame, **{'root': root_from_hips(...)})`；
    ⑤ **元组 / 下标**：`to_world(frame, root=(r[0], 0.0, r[2]))`（`r` 来自回灌）。

    :param paths: 要扫描的源码文件（**递归**扫 → 子包也在范围内）
    :returns: 命中位置列表（**空列表** = 没有回灌）
    """
    sites: list[str] = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = _root_from_hips_names(tree)
        rebound: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                if _contains_call(node.value, names):
                    for target in node.targets:
                        rebound.update(_target_names(target))
            elif (
                isinstance(node, ast.AnnAssign)
                and node.value is not None
                and _contains_call(node.value, names)
            ):
                rebound.update(_target_names(node.target))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            is_to_world = (isinstance(func, ast.Name) and func.id == "to_world") or (
                isinstance(func, ast.Attribute) and func.attr == "to_world"
            )
            if not is_to_world:
                continue
            for keyword in node.keywords:
                if keyword.arg is None:
                    # `**expr` 形式（kwargs）→ 字典里的值也要查
                    if _contains_call(keyword.value, names):
                        sites.append(
                            f"{path.name}:{node.lineno}（kwargs 里含 root_from_hips 的调用）"
                        )
                    elif _contains_name(keyword.value, rebound):
                        sites.append(f"{path.name}:{node.lineno}（kwargs 里含回灌后的名字）")
                    continue
                if keyword.arg != "root":
                    continue
                if _contains_call(keyword.value, names):
                    sites.append(f"{path.name}:{node.lineno}（root 里含 root_from_hips 的调用）")
                elif _contains_name(keyword.value, rebound):
                    sites.append(f"{path.name}:{node.lineno}（root 里含回灌后的名字）")
    return sites


def _re_injection_sites_in_package(root: Path) -> list[str]:
    """扫描**一个目录**（**递归**）里的回灌位置 —— 守卫的**被测入口**。

    ⚠️ **为什么要「扫目录」而不是「传文件列表」**（第五十轮 **AW2** 整改）：
    守卫**自己**决定扫描范围 → 「扫描范围是不是**递归**的」这条性质
    **才有一个可断言的落点**。
    审计实测：把 `SRC_DIR.rglob("*.py")` 收窄成 `SRC_DIR.glob("*.py")`
    → **全套 572 条用例照样全绿** → 子包（`pipeline/generated/`）里的回灌
    **静默逃逸** → 「扫描改递归」这条**明写的约束**当时**无人守**。
    → 现在：① 被测入口**扫目录**；② **反例模块放在子目录**里
    → 收窄扫描范围 → **反例立刻变红**。

    :param root: 要扫描的目录（**递归**）
    :returns: 命中位置列表（**空列表** = 没有回灌）
    """
    return _re_injection_sites(sorted(root.rglob("*.py")))


def _target_names(target: ast.expr) -> list[str]:
    """赋值目标里的**名字**（**解包**也算）。

    :param target: 赋值目标
    :returns: 名字列表
    """
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        names: list[str] = []
        for element in target.elts:
            names.extend(_target_names(element))
        return names
    return []


def test_the_root_read_back_from_a_world_frame_stays_in_world_coordinates() -> None:
    """**AT6**：`root_from_hips` 读出的是**世界坐标**（**不再乘一次 `scale`**）。

    ⚠️ **口径**（第四十八轮 **AT6** 裁决）：root **恒为世界坐标**（米）→
    读出来的水平分量**已经乘过 `scale`** → **不许**再乘一次。

    **若把 `root_from_hips` 改成再乘一次 `scale`**（或改用局部坐标），这条立刻变红。
    """
    frame = _frame()
    scale = 2.0
    root = (0.5, 0.0, -1.25)

    world = to_world(frame, root=root, hip_height=0.95, scale=scale)
    local_hips = frame.position_of("hips")
    assert local_hips is not None

    read_back = root_from_hips(world)

    # 世界坐标 = root + 局部 hips × scale（**已经乘过**）→ 读出来必须是它
    assert read_back[1] == 0.0
    assert read_back[0] == pytest.approx(root[0] + local_hips[0] * scale, abs=1e-12)
    assert read_back[2] == pytest.approx(root[2] + local_hips[2] * scale, abs=1e-12)
    # 负控制一：再乘一次 scale（错法）→ 必错
    assert read_back[0] != pytest.approx(root[0] + local_hips[0] * scale * scale, abs=1e-12)
    # 负控制二：拿缩放前的局部坐标当走位（错法）→ 必错
    assert read_back[0] != pytest.approx(local_hips[0] * scale, abs=1e-12)


def test_feeding_the_read_back_root_back_shifts_the_body_and_is_not_idempotent() -> None:
    """**AT6 回灌禁令**：把读出来的 root **回灌**给 `to_world` → **偏移叠加、不幂等**。

    ⚠️ `to_world` 的公式是 `world = root + scale × local` → 它的 `root` **必须**已经是
    世界坐标 → 回灌 = **重复施加权** → 每步偏移 = `scale × 局部 hips 偏移`（**cm 级**）
    → **连续两次 → 累计位移加倍 → 不幂等**（审计方独立实测：**(+0.017, −0.0085) m**）。

    **若把 `to_world` 改成「幂等」（例如不再叠加）**，这条立刻变红。
    """
    frame = _frame()
    scale = 2.0
    root = (0.5, 0.0, -1.25)
    hips_index = JOINT_NAMES.index("hips")
    local_hips = frame.position_of("hips")
    assert local_hips is not None

    world = to_world(frame, root=root, hip_height=0.95, scale=scale)
    read_back = root_from_hips(world)
    world2 = to_world(frame, root=read_back, hip_height=0.95, scale=scale)
    read_back2 = root_from_hips(world2)
    world3 = to_world(frame, root=read_back2, hip_height=0.95, scale=scale)

    hips1 = world[hips_index]
    hips2 = world2[hips_index]
    hips3 = world3[hips_index]
    assert hips1 is not None and hips2 is not None and hips3 is not None

    # ① 每步偏移 = scale × 局部 hips 偏移（手算）
    step = (hips2[0] - hips1[0], hips2[2] - hips1[2])
    assert step[0] == pytest.approx(local_hips[0] * scale, abs=1e-12)
    assert step[1] == pytest.approx(local_hips[2] * scale, abs=1e-12)
    # ② 偏移量级 = **cm 级**（不是米级 → 队形图上**看不出来**）
    assert 0.001 < math.hypot(step[0], step[1]) < 0.05

    # ③ 连续两次 → **累计位移加倍** → **不幂等**
    total = (hips3[0] - hips1[0], hips3[2] - hips1[2])
    assert total[0] == pytest.approx(2 * step[0], abs=1e-12)
    assert total[1] == pytest.approx(2 * step[1], abs=1e-12)
    assert total != pytest.approx(step, abs=1e-12)


def test_no_module_feeds_the_read_back_root_back_into_to_world() -> None:
    """**AT6 回灌禁令（源码级）**：**不许**把 `root_from_hips` 的产出**回灌**给 `to_world`。

    ⚠️ 审计实测（探针 `probe6_at6.py`）：回灌一次偏移 **(+0.017, −0.0085) m**、
    **回灌两次偏移加倍** → **不幂等** → 走位与骨架**悄悄错开**，**不报错**。

    **若某个模块把 `root_from_hips(...)` 当作 `to_world` 的 `root`**，这条立刻变红。
    """
    sites = _re_injection_sites_in_package(SRC_DIR)
    assert sites == [], f"root 不许回灌给 to_world（重复施加权 → 偏移叠加、不幂等）：{sites}"


def test_the_re_injection_guard_catches_a_module_that_feeds_the_root_back(tmp_path: Path) -> None:
    """**AT6 反例**：造一个**会回灌**的模块 → 守卫**必须**红。

    **若把 AST 级守卫去掉**，这条立刻变红。
    """
    source = (SRC_DIR / "formation.py").read_text(encoding="utf-8")
    snippet = (
        "\n\ndef _bad(root_frame):\n"
        "    return to_world(root_frame, root=root_from_hips(root_frame),"
        " hip_height=0.95, scale=1.0)\n"
    )
    mutated = tmp_path / "formation_mutated.py"
    mutated.write_text(source + snippet, encoding="utf-8")

    sites = _re_injection_sites([mutated])
    assert sites, "把 root_from_hips 的产出回灌给 to_world → 守卫必须抓住"


def test_the_re_injection_guard_catches_a_module_in_a_subdirectory(tmp_path: Path) -> None:
    """**AW2 反例（递归覆盖面）**：违规模块放在**子目录**里 → 守卫**必须**红。

    ⚠️ **为什么必须放子目录**：反例放在**顶层**时，「只扫顶层」（`glob`）也能抓住它
    → **收窄扫描范围不会变红** → 递归覆盖面**无人守**（审计实测：收窄后
    **全套 572 条照样全绿** → 子包里的回灌**静默逃逸**）。
    → 反例放在**子目录** + 被测入口**扫目录** → 收窄 → **立刻变红**。

    **若把守卫的扫描范围收窄成「只扫顶层」**，这条立刻变红。
    """
    package = tmp_path / "pipeline_pkg"
    sub = package / "generated"
    sub.mkdir(parents=True)
    (sub / "evil.py").write_text(
        "from pipeline.formation import root_from_hips\n"
        "from pipeline.transform import to_world\n"
        "\n"
        "\n"
        "def _bad(root_frame):\n"
        "    return to_world(root_frame, root=root_from_hips(root_frame),"
        " hip_height=0.95, scale=1.0)\n",
        encoding="utf-8",
    )

    sites = _re_injection_sites_in_package(package)
    assert sites, "子目录里的回灌没有被扫到 → 守卫的扫描范围被收窄了（只扫顶层？）"


def _assert_no_scale_identifier(path: Path) -> None:
    """断言模块里**没有**名为 `scale` 的形参 / 局部变量 / 关键字实参。

    :param path: 源码文件路径
    :raises AssertionError: 命中时
    """
    hits = _scale_identifiers(path)
    assert not hits, f"走位模块里不许出现 `scale`（root 的 x / z 已经是世界坐标）：{hits}"


def _assert_root_from_hips_has_no_arithmetic(path: Path) -> None:
    """断言 `root_from_hips` 的函数体**没有任何算术 / 额外的调用 / 内联常数**。

    :param path: 源码文件路径
    :raises AssertionError: 命中时
    """
    hits = _root_from_hips_violations(path)
    assert not hits, f"root_from_hips 不许对 hips 的水平分量做任何加工：{hits}"


#: **从零构造**的最小反例模块（**不依赖源码锚点** —— 第四十九轮 **AV3** 整改）。
#:
#: ⚠️ **为什么不用 `source.replace(...)`**：原先的反例**依赖源码锚点** → 源码一改写
#: 锚点就没了 → 反例变成「**锚点丢失**」的红，**看起来有牙、其实没牙**
#: （审计方探针 `P6` 实测：失败信息是 `DID NOT RAISE AssertionError`）。
_MINIMAL_ROOT_FROM_HIPS: str = (
    "from __future__ import annotations\n"
    "\n"
    "from pipeline.formation import FormationError\n"
    "\n"
    "\n"
    "def root_from_hips(world_frame):\n"
    "    # 最小反例模块（**合法 Python**）。\n"
    "    hips = world_frame[0]\n"
    "    if hips is None:\n"
    '        raise FormationError("hips 缺失")\n'
    "    return (hips[0], 0.0, hips[2])\n"
)


def _write_minimal(path: Path, body: str) -> Path:
    """把 `root_from_hips` 的返回语句换成给定源码，写成**合法 Python** 的最小模块。

    :param path: 目标路径
    :param body: 新的返回语句源码
    :returns: 目标路径
    """
    path.write_text(
        _MINIMAL_ROOT_FROM_HIPS.replace("    return (hips[0], 0.0, hips[2])\n", body),
        encoding="utf-8",
    )
    assert_legal_python(path)
    return path


def _scale_identifiers(path: Path) -> set[str]:
    """模块里名为 `scale` 的标识符（**形参** / **局部变量** / **关键字实参**）。

    :param path: 源码文件路径
    :returns: 命中集合（形如 `arg:scale` / `name:scale` / `keyword:scale`）
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    hits: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.arg) and node.arg == "scale":
            hits.add(f"arg:{node.arg}")
        elif isinstance(node, ast.Name) and node.id == "scale":
            hits.add(f"name:{node.id}")
        elif isinstance(node, ast.keyword) and node.arg == "scale":
            hits.add(f"keyword:{node.arg}")
    return hits


#: `root_from_hips` 里**允许**调用的函数（其余一律算「越界加工」）。
_ALLOWED_CALLS_IN_ROOT_FROM_HIPS: frozenset[str] = frozenset({"len", "FormationError"})

#: `root_from_hips` 里**允许**出现的数值常量（其余一律算「内联常数」）。
_ALLOWED_CONSTANTS_IN_ROOT_FROM_HIPS: frozenset[float] = frozenset({0.0})


def _root_from_hips_violations(path: Path) -> list[str]:
    """`root_from_hips` 函数体里的**违规**（**AST 级** · 逐条源码）。

    ⚠️ **判据为什么是这三条**（第四十九轮 **AV3** 整改 —— 原判据有洞）：
    原判据只查「**乘法**」→ 审计实测**三种绕过全部存活**：
    ① **改名 + 除法**（`scaling_factor` / `/`）→ 判据 A（名为 `scale`）不命中、
    判据 B（乘法）不命中；
    ② **乘法藏进别的函数**（`_scaled(v) → v * 1.7`）→ 判据 B 只看 `root_from_hips`
    的子树 → 不命中；
    ③ **内联常数**（`/ 1.7`）→ 同 ①。

    → 现在判据改成「**返回路径上不许有任何加工**」：
    ① **任何二元运算**（乘 / 除 / 幂 / 加 / 减）→ 违规；
    ② **任何函数调用**（除 `len` 与异常类构造）→ 违规（「乘法藏进别的函数」的入口）；
    ③ **任何数值常量**（除 `0.0`）→ 违规（「内联常数」的入口）。

    :param path: 源码文件路径
    :returns: 违规项的源码列表（**空列表** = 没有违规）
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    hits: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != "root_from_hips":
            continue
        for inner in ast.walk(node):
            if isinstance(inner, ast.BinOp):
                hits.append(f"二元运算：{ast.unparse(inner)}")
            elif isinstance(inner, ast.Call):
                func = inner.func
                name = (
                    func.id
                    if isinstance(func, ast.Name)
                    else (func.attr if isinstance(func, ast.Attribute) else "")
                )
                if name not in _ALLOWED_CALLS_IN_ROOT_FROM_HIPS:
                    hits.append(f"调用了 {name}（{ast.unparse(inner)}）")
            elif (
                isinstance(inner, ast.Constant)
                and isinstance(inner.value, float)
                and not isinstance(inner.value, bool)
                and float(inner.value) not in _ALLOWED_CONSTANTS_IN_ROOT_FROM_HIPS
            ):
                hits.append(f"内联常数：{inner.value!r}")
    return hits


def test_the_formation_module_has_no_scale_identifier() -> None:
    """**AT5**：`formation.py` 里**不得**出现名为 `scale` 的形参 / 局部变量。

    ⚠️ **为什么这条要单独立**（第四十七轮 **AT5** · 第四十八轮复核「仍成立」）：
    「root 不许再乘一次 `scale`」原先**只在默认路径上有反例** → 给 `root_from_hips`
    加一个 `scale` 形参（调用方一传就中）→ **全套用例照样全绿**（变异退出码 0）。

    **若给 `formation.py` 引入任何 `scale` 形参 / 局部变量**，这条立刻变红。
    """
    _assert_no_scale_identifier(SRC_DIR / "formation.py")


def test_root_from_hips_does_not_multiply_the_hips_components() -> None:
    """**AT5**：`root_from_hips` 的返回路径**不许**对 hips 的水平分量做**任何加工**。

    ⚠️ 漏乘 / 多乘 → 走位与骨架**不同尺度** → 队形图里高矮不一 → **不报错**。

    **若在 `root_from_hips` 里写下任何二元运算 / 额外的调用 / 内联常数**，这条立刻变红。
    """
    _assert_root_from_hips_has_no_arithmetic(SRC_DIR / "formation.py")


def test_the_scale_guard_catches_a_version_with_a_scale_parameter(tmp_path: Path) -> None:
    """**AT5 反例**：`root_from_hips` 里出现名为 `scale` 的东西 → 守卫**必须**红。

    ⚠️ 审计实测（变异 **AT5**）：加 `scale` 形参 → pytest **退出码 0（存活）**
    → 「root 不许再乘一次 `scale`」这条约束**可被整条绕过**。

    **若把 AST 级守卫去掉**，这条立刻变红。
    """
    mutated = _write_minimal(
        tmp_path / "formation_mutated.py",
        "    return (hips[0] * scale, 0.0, hips[2])\n",
    )

    with pytest.raises(AssertionError):
        _assert_no_scale_identifier(mutated)


def test_the_multiplication_guard_catches_a_version_that_scales_the_root(tmp_path: Path) -> None:
    """**AT5 反例**：`root_from_hips` 里对 hips 的水平分量再乘一次 → 守卫**必须**红。

    **若把 AST 级守卫去掉**，这条立刻变红。
    """
    mutated = _write_minimal(
        tmp_path / "formation_mutated.py",
        "    return (hips[0] * 2.0, 0.0, hips[2] * 2.0)\n",
    )

    with pytest.raises(AssertionError):
        _assert_root_from_hips_has_no_arithmetic(mutated)


def test_the_arithmetic_guard_catches_a_renamed_division(tmp_path: Path) -> None:
    """**AV3 反例（改名 + 除法）** → 守卫**必须**红。

    ⚠️ 审计实测（变异 **E4**）：`scaling_factor` + `/` → 判据 A（名为 `scale`）
    **不命中**、判据 B（只查乘法）**不命中** → **两条守卫都不报**。

    **若把判据退回「只查乘法」**，这条立刻变红。
    """
    mutated = _write_minimal(
        tmp_path / "formation_mutated.py",
        "    return (hips[0] / scaling_factor, 0.0, hips[2])\n",
    )

    with pytest.raises(AssertionError):
        _assert_root_from_hips_has_no_arithmetic(mutated)


def test_the_arithmetic_guard_catches_a_multiplication_hidden_in_a_helper(
    tmp_path: Path,
) -> None:
    """**AV3 反例（乘法藏进别的函数）** → 守卫**必须**红。

    ⚠️ 审计实测（变异 **E5**）：`_scaled(v) → v * 1.7` → 判据 B 只看
    `root_from_hips` 的子树 → **不命中**。

    **若把判据退回「只查 `root_from_hips` 子树里的乘法」**，这条立刻变红。
    """
    source = _MINIMAL_ROOT_FROM_HIPS.replace(
        "    return (hips[0], 0.0, hips[2])\n",
        "    return (_scaled(hips[0]), 0.0, hips[2])\n",
    ).replace(
        "def root_from_hips(world_frame):\n",
        "def _scaled(value):\n    return value * 1.7\n\n\ndef root_from_hips(world_frame):\n",
    )
    mutated = tmp_path / "formation_mutated.py"
    mutated.write_text(source, encoding="utf-8")
    assert_legal_python(mutated)

    with pytest.raises(AssertionError):
        _assert_root_from_hips_has_no_arithmetic(mutated)


def test_the_arithmetic_guard_catches_an_inline_constant(tmp_path: Path) -> None:
    """**AV3 反例（内联常数）** → 守卫**必须**红。

    ⚠️ 审计实测（变异 **E6**）：`/ 1.7` → 两条守卫**都不报**。

    **若把判据退回「只查乘法」**，这条立刻变红。
    """
    mutated = _write_minimal(
        tmp_path / "formation_mutated.py",
        "    return (hips[0] / 1.7, 0.0, hips[2])\n",
    )

    with pytest.raises(AssertionError):
        _assert_root_from_hips_has_no_arithmetic(mutated)


def test_the_root_track_uses_the_global_frame_basis() -> None:
    """**root 轨的 `start_index`** 与朝向登记**同一套基准**（全局帧号）。

    ⚠️ `tracks[].start_index` 是**同一个**字段（`AGENTS.md` §3.3）→ 走位与朝向登记
    **必须**指向同一段全局帧。

    **若 root 轨把 `start_index` 当段内偏移**（或干脆丢掉），这条立刻变红。
    """
    track = build_root_track(
        member_id="a",
        roots=[(0.0, 0.0)] * 10,
        facings=[0.0] * 10,
        source=PIXEL_PROXY_SOURCE,
        start_index=50,
    )
    assert track.start_index == 50
    assert track.global_frame_range() == (50, 60)
    assert track.frame_count == 10


def test_the_root_track_and_the_facing_registration_share_the_global_frame_basis() -> None:
    """**走位与朝向登记共用同一套全局帧基准**（跨模块的集成断言）。

    ⚠️ 这一条同时守住 **AS1**（朝向登记的全局帧基准）与 **T16**（root 轨的 `start_index`）
    —— 两者**必须**落在同一段全局帧上。

    **若其中一边改成段内局部下标**，这条立刻变红（登记还原出的全局帧会跑到轨外）。
    """
    frames = [
        _frame() if index < 4 or index >= 7 else _frame(_swapped_shoulders()) for index in range(10)
    ]
    facing_track = resolve_facing(frames, member_id="center", fps=30, start_index=50)
    assert facing_track.overrides, "样本必须含一次 180° 翻转（否则这条断言是空的）"

    root_track = build_root_track(
        member_id="center",
        roots=[(0.0, 0.0)] * 10,
        facings=facing_track.facings,
        source=PIXEL_PROXY_SOURCE,
        start_index=facing_track.start_index,
    )
    assert root_track.start_index == facing_track.start_index == 50
    assert root_track.global_frame_range() == (50, 60)

    # 朝向登记按秒还原出的**全局**帧区间必须落在 root 轨的全局帧区间里
    for item in facing_track.overrides:
        start = math.floor(item.start * 30 + 0.5)
        end = math.floor(item.end * 30 + 0.5)
        assert 50 <= start < end <= 60


# ------------------------------------------------- ⑧ stage_rotation 属 T17


def test_formation_does_not_rotate_the_root() -> None:
    """**`stage_rotation` 属 T17** —— T16 **不旋** root（x / z 原样）。

    ⚠️ **若在 `formation.py` 里引入任何旋转入口 / 旋转常量**，这条立刻变红。
    """
    assert_no_identifier_matching(
        SRC_DIR / "formation.py", ROTATION_PATTERN, "stage_rotation 属 T17"
    )
    from pipeline import formation

    assert_no_rotation_entry(formation, "stage_rotation 属 T17")


# ------------------------------------------------- ⑨ 节拍产物不是走位数据源


def test_formation_does_not_read_the_beat_products() -> None:
    """**走位不读 `beats.py` 的任何产物**（节拍只用于候选标注的时间点）。

    ⚠️ **AST 级**（第四十七轮 **AT2**）：原先的判据是**行前缀匹配**
    （「取以 import / from 开头的行 → 看里面有没有 'beats'」）→ **多行**写法
    `from pipeline import (\n    beats,\n) **整条绕过** → 守卫失明。
    → 现在按**导入的语法节点**（`ast.Import` / `ast.ImportFrom`）判定。

    **若把这条退回「逐行前缀匹配」**，下面那条反例立刻变红。
    """
    assert_no_imported_module(SRC_DIR / "formation.py", "beats", "走位不读节拍产物")
    assert "downbeats" not in (SRC_DIR / "formation.py").read_text(encoding="utf-8")


def test_the_beat_import_guard_catches_the_multi_line_form(tmp_path: Path) -> None:
    """**AT2 反例**：把 `formation.py` 的源码改成**多行**导入节拍产物 → 守卫**必须**红。

    ⚠️ 审计实测（变异 **MA27**）：多行 `from pipeline import (beats,)` → **455 条用例全绿**
    （变异存活）；对照组（**单行**写法）→ **红** → 证明「单行抓得住、多行抓不住」正是盲区。

    **若把守卫退回「逐行前缀匹配」**，这条立刻变红。
    """
    source = (SRC_DIR / "formation.py").read_text(encoding="utf-8")
    mutated = tmp_path / "formation_mutated.py"
    mutated.write_text(
        source.replace(
            "from __future__ import annotations\n",
            "from __future__ import annotations\n\nfrom pipeline import (\n    beats,\n)\n",
            1,
        ),
        encoding="utf-8",
    )
    assert_legal_python(mutated)

    with pytest.raises(AssertionError):
        assert_no_imported_module(mutated, "beats", "走位不读节拍产物")


def test_the_rotation_guard_catches_a_renamed_rotation_entry(tmp_path: Path) -> None:
    """**AT3 反例**：给 `formation.py` 私藏一个 `rotate_root` 入口 → 守卫**必须**红。

    ⚠️ 审计实测（变异 **MA28**）：`rotate_root` **整条绕过**两道守卫
    （`rotation` **不是** `rotate` 的子串**）→ 「T16 不旋 root」这条
    硬约束**没有牙** → T16 可以私藏旋转入口 → 与 T17 抢活 → 走位**整体转了两次**。

    **若把 `ROTATION_PATTERN` 退回旧版**，这条立刻变红。
    """
    source = (SRC_DIR / "formation.py").read_text(encoding="utf-8")
    mutated = tmp_path / "formation_mutated.py"
    mutated.write_text(
        source
        + "\n\ndef rotate_root(x: float, z: float) -> tuple[float, float]:\n    return (x, z)\n",
        encoding="utf-8",
    )

    with pytest.raises(AssertionError):
        assert_no_identifier_matching(mutated, ROTATION_PATTERN, "stage_rotation 属 T17")


# ------------------------------------------------- ⑩ 其余的硬约束


def test_a_missing_facing_is_warned_instead_of_guessed() -> None:
    """某帧的朝向**无法解算** → 该帧 facing 为空 + **一条 warning**（不许拿 0 冒充）。"""
    track = build_root_track(
        member_id="a",
        roots=[(0.0, 0.0), (0.0, 0.0)],
        facings=[0.0, None],
        source=PIXEL_PROXY_SOURCE,
    )
    assert track.samples[1].facing is None
    assert len(track.warnings) == 1
    assert track.warnings[0].code == "facing_unavailable"
    assert track.warnings[0].frame_indices == (1,)


def test_an_inconsistent_track_is_reported_instead_of_guessed() -> None:
    """走位与朝向的**帧数不一致** → **明确报错**（不许截断 / 补齐）。"""
    with pytest.raises(FormationError):
        build_root_track(
            member_id="a", roots=[(0.0, 0.0)], facings=[0.0, 0.0], source=MANUAL_SOURCE
        )
    with pytest.raises(FormationError):
        build_root_track(
            member_id="a",
            roots=[(0.0, 0.0)],
            facings=[0.0],
            source=MANUAL_SOURCE,
            start_index=-1,
        )


# ------------------------------------------------- ⑪ 第四十九轮 AV4：回灌守卫的判据扩面


def _write_reinjection(path: Path, body: str) -> Path:
    """写一个**会回灌**的最小模块（**合法 Python**）。

    :param path: 目标路径
    :param body: `_bad` 的函数体
    :returns: 目标路径
    """
    path.write_text(
        "from __future__ import annotations\n"
        "\n"
        "from pipeline.formation import root_from_hips\n"
        "from pipeline.transform import to_world\n"
        "\n"
        "\n"
        "def _bad(frame):\n" + body + "\n",
        encoding="utf-8",
    )
    assert_legal_python(path)
    return path


def test_the_re_injection_guard_catches_an_aliased_call(tmp_path: Path) -> None:
    """**AV4 反例（别名）** → 守卫**必须**红。

    ⚠️ 审计实测（变异 **F3**）：`from pipeline.formation import root_from_hips as _rfh`
    → 原守卫只认**字面名** → **存活**。

    **若把守卫退回「只认字面名」**，这条立刻变红。
    """
    mutated = tmp_path / "alias_mutated.py"
    mutated.write_text(
        "from __future__ import annotations\n"
        "\n"
        "from pipeline.formation import root_from_hips as _rfh\n"
        "from pipeline.transform import to_world\n"
        "\n"
        "\n"
        "def _bad(frame):\n"
        "    return to_world(frame, root=_rfh(frame), hip_height=0.95, scale=1.0)\n",
        encoding="utf-8",
    )
    assert_legal_python(mutated)

    sites = _re_injection_sites([mutated])
    assert sites, "别名形式的回灌 → 守卫必须抓住"


def test_the_re_injection_guard_catches_a_kwargs_form(tmp_path: Path) -> None:
    """**AV4 反例（`**kwargs` 形式）** → 守卫**必须**红。

    ⚠️ 审计实测（变异 **F4**）：`to_world(frame, **{'root': root_from_hips(frame)})`
    → 原守卫**不认字典里的值** → **存活**。

    **若把守卫退回「只看 root 的直接值」**，这条立刻变红。
    """
    mutated = _write_reinjection(
        tmp_path / "kwargs_mutated.py",
        "    return to_world(frame, **{'root': root_from_hips(frame)}, hip_height=0.95, scale=1.0)",
    )

    sites = _re_injection_sites([mutated])
    assert sites, "**kwargs 形式的回灌 → 守卫必须抓住"


def test_the_re_injection_guard_catches_a_tuple_form(tmp_path: Path) -> None:
    """**AV4 反例（元组 / 下标形式）** → 守卫**必须**红。

    ⚠️ 审计实测（变异 **F5**）：`root=(r[0], 0.0, r[2])`（`r` 来自回灌）
    → 原守卫**不认元组里的名字** → **存活**。

    **若把守卫退回「只看 root 的直接值」**，这条立刻变红。
    """
    mutated = _write_reinjection(
        tmp_path / "tuple_mutated.py",
        "    r = root_from_hips(frame)\n"
        "    return to_world(frame, root=(r[0], 0.0, r[2]), hip_height=0.95, scale=1.0)",
    )

    sites = _re_injection_sites([mutated])
    assert sites, "元组形式的回灌 → 守卫必须抓住"
