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
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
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


def test_the_root_track_facing_is_not_the_full_track_offset() -> None:
    """**root 轨的 facing 是 stride 3 的第 3 个**（**不是** full 轨 stride 77 的第 77 个）。

    ⚠️ 两者**单位相同**（弧度）、**来源相同**（T15 的消歧结果），但**落位完全不同**
    → 把 full 轨的偏移量用到 root 轨上 → 读侧**多读/少读一个 float** → 朝向**整段错位**
    → **不报错**。

    **若在 `formation.py` 里写下数字 77**（full 轨的 stride），这条立刻变红。
    """
    track = build_root_track(member_id="a", roots=[(1.0, 2.0)], facings=[0.5], source=MANUAL_SOURCE)
    sample = track.samples[0]
    assert (sample.x, sample.z, sample.facing) == (1.0, 2.0, 0.5)

    tree = ast.parse((SRC_DIR / "formation.py").read_text(encoding="utf-8"))
    numbers = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, int)
    }
    assert 77 not in numbers, "full 轨的 stride（77）不许出现在 root 轨的模块里"


# ------------------------------------------------- ⑥ scale 自洽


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


def _re_injection_sites(paths: Sequence[Path]) -> list[str]:
    """找出「把 `root_from_hips` 的产出**回灌**给 `to_world`」的位置（**AST 级**）。

    ⚠️ 两种写法都算**回灌**：
    ① **直接** `to_world(..., root=root_from_hips(...))`；
    ② **赋值** `x = root_from_hips(...)` 之后 `to_world(..., root=x)`。

    :param paths: 要扫描的源码文件
    :returns: 命中位置列表（**空列表** = 没有回灌）
    """
    sites: list[str] = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        rebound: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                call = node.value
                if isinstance(call.func, ast.Name) and call.func.id == "root_from_hips":
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            rebound.add(target.id)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if not (isinstance(node.func, ast.Name) and node.func.id == "to_world"):
                continue
            for keyword in node.keywords:
                if keyword.arg != "root":
                    continue
                value = keyword.value
                if (
                    isinstance(value, ast.Call)
                    and isinstance(value.func, ast.Name)
                    and value.func.id == "root_from_hips"
                ):
                    sites.append(f"{path.name}:{node.lineno}（直接回灌）")
                elif isinstance(value, ast.Name) and value.id in rebound:
                    sites.append(f"{path.name}:{node.lineno}（赋值后回灌）")
    return sites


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
    sites = _re_injection_sites(sorted(SRC_DIR.glob("*.py")))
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


def _assert_no_scale_identifier(path: Path) -> None:
    """断言模块里**没有**名为 `scale` 的形参 / 局部变量 / 关键字实参。

    :param path: 源码文件路径
    :raises AssertionError: 命中时
    """
    hits = _scale_identifiers(path)
    assert not hits, f"走位模块里不许出现 `scale`（root 的 x / z 已经是世界坐标）：{hits}"


def _assert_root_from_hips_has_no_multiplication(path: Path) -> None:
    """断言 `root_from_hips` 的返回路径**没有**任何乘法。

    :param path: 源码文件路径
    :raises AssertionError: 命中时
    """
    hits = _root_from_hips_multiplications(path)
    assert not hits, f"root_from_hips 不许对 hips 的水平分量做乘法：{hits}"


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


def _root_from_hips_multiplications(path: Path) -> list[str]:
    """`root_from_hips` 函数体里的**乘法**（**AST 级** · 逐条源码）。

    :param path: 源码文件路径
    :returns: 乘法表达式的源码列表（**空列表** = 没有乘法）
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    hits: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "root_from_hips":
            for inner in ast.walk(node):
                if isinstance(inner, ast.BinOp) and isinstance(inner.op, ast.Mult):
                    hits.append(ast.unparse(inner))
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
    """**AT5**：`root_from_hips` 的返回路径**不许**对 hips 的水平分量做**任何乘法**。

    ⚠️ 漏乘 / 多乘 → 走位与骨架**不同尺度** → 队形图里高矮不一 → **不报错**。

    **若在 `root_from_hips` 里写下任何乘法**，这条立刻变红。
    """
    _assert_root_from_hips_has_no_multiplication(SRC_DIR / "formation.py")


def test_the_scale_guard_catches_a_version_with_a_scale_parameter(tmp_path: Path) -> None:
    """**AT5 反例**：给 `root_from_hips` 加一个 `scale` 形参 → 守卫**必须**红。

    ⚠️ 审计实测（变异 **AT5**）：加 `scale` 形参 → pytest **退出码 0（存活）**
    → 「root 不许再乘一次 `scale`」这条约束**可被整条绕过**。

    **若把 AST 级守卫去掉**，这条立刻变红。
    """
    source = (SRC_DIR / "formation.py").read_text(encoding="utf-8")
    mutated = tmp_path / "formation_mutated.py"
    mutated.write_text(
        source.replace(
            "def root_from_hips(world_frame: Sequence[WorldJoint]) -> tuple[float, float, float]:",
            "def root_from_hips(\n"
            "    world_frame: Sequence[WorldJoint], scale: float = 1.0\n"
            ") -> tuple[float, float, float]:",
        ),
        encoding="utf-8",
    )

    with pytest.raises(AssertionError):
        _assert_no_scale_identifier(mutated)


def test_the_multiplication_guard_catches_a_version_that_scales_the_root(tmp_path: Path) -> None:
    """**AT5 反例**：`root_from_hips` 里对 hips 的水平分量再乘一次 → 守卫**必须**红。

    **若把 AST 级守卫去掉**，这条立刻变红。
    """
    source = (SRC_DIR / "formation.py").read_text(encoding="utf-8")
    mutated = tmp_path / "formation_mutated.py"
    mutated.write_text(
        source.replace(
            "    return (hips[0], 0.0, hips[2])",
            "    return (hips[0] * 2.0, 0.0, hips[2] * 2.0)",
        ),
        encoding="utf-8",
    )

    with pytest.raises(AssertionError):
        _assert_root_from_hips_has_no_multiplication(mutated)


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
    mutated.write_text("from pipeline import (\n    beats,\n)\n" + source, encoding="utf-8")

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
