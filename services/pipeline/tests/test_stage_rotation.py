"""`pipeline/stage_rotation.py` 的单测（阶段 ② · T17）。

逐条覆盖**舞台对齐（管线第 ⑩ 步）**的硬约束（每条都有**真能触发它的反例**）：

1. **旋转公式的符号钉死**（已知向量：θ = ±π/2 / π）；
2. **facing 单独加角**；
3. **施加对象 = 整帧**（每个关节 + root + facing 一起旋）；
4. **只旋 root 与 facing 的坏版本 → 舞台对齐不变式必须红**（不变式 ⑧）；
5. **root 轨同样要旋**（x / z / facing）；
6. **机位 → 角度的映射表只有一份**（复用 `ingest.resolve_stage_rotation`）；
7. **纯函数**（无时钟 / 无随机 / 无 IO）；8. **契约零变化**（`schema_version` 仍为 1）。

⚠️ 本文件**不依赖 MediaPipe、不联网**（用**合成人偶**）。
⚠️ **期望值是手算的**（不复用生产代码的公式）→ 否则断言会变成「用同一个式子自证」。
"""

from __future__ import annotations

import importlib.util
import json
import math
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path
from types import ModuleType

import pytest
from pipeline.facing import facing_to_points
from pipeline.formation import MANUAL_SOURCE, build_root_track
from pipeline.joints import JOINT_NAMES
from pipeline.stage_rotation import (
    StageAlignedSegment,
    StageRotationError,
    apply_stage_rotation,
    assert_stage_alignment,
    check_stage_alignment,
    resolve_stage_rotation,
    rotate_facing,
    rotate_point,
    rotate_root_point,
    rotate_root_sample,
    rotate_root_track,
    rotate_world_frame,
)
from source_guards import SRC_DIR, module_imported_names, module_string_constants
from synthetic_pose import expected_project_positions

#: **schema 的唯一真相源**（契约零变化的守卫）。
SCHEMA_PATH = Path(__file__).resolve().parents[3] / "schema" / "material.schema.json"

#: 一个三维点的坐标（米）。
Vec3 = tuple[float, float, float]

#: 世界坐标里一个关节的坐标（米）；`None` = 该关节本帧**缺失**。
WorldJoint = tuple[float, float, float] | None

#: 合成人偶的**髋高**（米）—— 只影响 y，**不影响**朝向与旋转的判据。
HIP_HEIGHT_M: float = 0.95


def _world_frame(
    *,
    swapped_shoulders: bool = False,
    root: Vec3 = (0.0, 0.0, 0.0),
) -> tuple[WorldJoint, ...]:
    """造一帧**世界坐标**关节（**手算表**，不调用生产代码的公式）。

    :param swapped_shoulders: 是否把左右肩**对调**（= 舞者背对镜头 → facing = π）
    :param root: root（`(x, 0.0, z)`，米）
    :returns: 19 个世界坐标关节（顺序 = `JOINT_NAMES`）
    """
    positions = expected_project_positions()
    frame: list[WorldJoint] = []
    for name in JOINT_NAMES:
        point = positions[name]
        if swapped_shoulders and name in ("l_shoulder", "r_shoulder"):
            point = positions["r_shoulder" if name == "l_shoulder" else "l_shoulder"]
        frame.append((point[0] + root[0], point[1] + HIP_HEIGHT_M, point[2] + root[2]))
    return tuple(frame)


def _load_mutated_stage_rotation(tmp_path: Path, *, name: str, old: str, new: str) -> ModuleType:
    """把 `stage_rotation.py` 的源码改一处后**当作独立模块**加载（= **坏版本**）。

    ⚠️ **为什么要真加载**：断言写在**坏版本**上才算「真能触发它的反例」——
    只在测试里手算一个「坏结果」是**自证**（用的是同一份期望值）。

    :param tmp_path: 临时目录（写变异副本）
    :param name: 变异模块的模块名（**必须唯一** → 不能与真模块同名）
    :param old: 待替换的源码片段（**必须存在**）
    :param new: 替换成的源码片段
    :returns: 变异后的模块对象
    """
    source = (SRC_DIR / "stage_rotation.py").read_text(encoding="utf-8")
    assert old in source, f"待变异的源码片段不存在：{old!r}"
    mutated_path = tmp_path / f"{name}.py"
    mutated_path.write_text(source.replace(old, new), encoding="utf-8")

    spec = importlib.util.spec_from_file_location(name, mutated_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        del sys.modules[name]
    return module


def _forward(world_frame: tuple[WorldJoint, ...]) -> Vec3:
    """由肩向量算出**正前方**（`normalize(cross(l − r, up))`）。

    :param world_frame: 一帧的世界坐标关节
    :returns: 正前方（单位向量）
    """
    left = world_frame[JOINT_NAMES.index("l_shoulder")]
    right = world_frame[JOINT_NAMES.index("r_shoulder")]
    assert left is not None and right is not None
    delta_x = left[0] - right[0]
    delta_z = left[2] - right[2]
    length = math.hypot(delta_x, delta_z)
    return (-delta_z / length, 0.0, delta_x / length)


# ------------------------------------------------- ① 旋转公式的符号（已知向量）

#: θ = π/2 的**手算**期望表：(x, z) → (x', z')。
#:
#: 绕 +Y 的正向旋转把 `+Z` 转向 `+X`（俯视逆时针 · 右手系）：
#: `x' = x·cosθ + z·sinθ` ；`z' = z·cosθ − x·sinθ`。
EXPECTED_QUARTER_TURN: tuple[tuple[float, float, float, float], ...] = (
    # (x, z, x', z')
    (0.0, 1.0, 1.0, 0.0),
    (1.0, 0.0, 0.0, -1.0),
    (0.0, -1.0, -1.0, 0.0),
    (-1.0, 0.0, 0.0, 1.0),
)


@pytest.mark.parametrize(("x", "z", "expected_x", "expected_z"), EXPECTED_QUARTER_TURN)
def test_a_quarter_turn_maps_the_known_vectors(
    x: float, z: float, expected_x: float, expected_z: float
) -> None:
    """**θ = +π/2** 的**已知向量**反例（手算期望，**不复用**生产公式）。

    ⚠️ **符号写反 = 整体镜像 / 反向，且不报错** → 这条把符号**钉死**。

    **若把公式改成 `z' = z·cosθ + x·sinθ`（正负号写反）**，这条立刻变红。
    """
    rotated = rotate_point((x, 0.0, z), math.pi / 2)

    assert rotated[0] == pytest.approx(expected_x, abs=1e-12)
    assert rotated[2] == pytest.approx(expected_z, abs=1e-12)


def test_a_half_turn_negates_the_horizontal_components() -> None:
    """**θ = π**（背面机位）：`(x, z) → (−x, −z)`（**手算**期望）。

    ⚠️ **若把 θ = π 实现成「只改 facing 不改坐标」**，这条立刻变红。

    **若把公式的符号写反**（或把 `z'` 写成 `+x·sinθ`），这条立刻变红。
    """
    rotated = rotate_point((1.0, 2.0, 3.0), math.pi)

    assert rotated == pytest.approx((-1.0, 2.0, -3.0), abs=1e-12)


def test_a_negative_quarter_turn_is_the_inverse() -> None:
    """**θ = −π/2**（舞者右侧机位）：`+Z → −X`（**手算**期望）。

    ⚠️ **若把 `dancer_right` 的角度写成 `+π/2`（档位映射反了）**，
    这条立刻变红（且 `resolve_stage_rotation` 的档位表也会红）。
    """
    rotated = rotate_point((0.0, 0.0, 1.0), -math.pi / 2)

    assert rotated[0] == pytest.approx(-1.0, abs=1e-12)
    assert rotated[2] == pytest.approx(0.0, abs=1e-12)


def test_the_vertical_component_is_never_touched() -> None:
    """绕 **Y** 轴 → `y` **恒定**（米）。

    **若把旋转写成绕 X / Z 轴**，这条立刻变红。
    """
    rotated = rotate_point((1.0, 2.0, 3.0), math.pi / 3)

    assert rotated[1] == 2.0


# ------------------------------------------------- ② facing 单独加角


def test_the_facing_is_increased_by_the_rotation_angle() -> None:
    """`facing_舞台 = facing_材料 + θ`（**弧度**）。

    ⚠️ **背面机位自检**：材料帧 `facing = π`（舞者朝观众）→ 舞台帧 `π + π = 2π ≡ 0`
    → 舞者**面向 1 点**（朝观众）✓。

    **若把 facing 改成「减 θ」或「不变」**，这条立刻变红。
    """
    assert rotate_facing(0.0, math.pi / 2) == pytest.approx(math.pi / 2, abs=1e-12)
    assert rotate_facing(math.pi, math.pi) == pytest.approx(2 * math.pi, abs=1e-12)
    assert facing_to_points(rotate_facing(math.pi, math.pi)) == "1点"


# ------------------------------------------------- ③ 施加对象 = 整帧


def test_every_joint_is_rotated_not_only_the_root() -> None:
    """**整帧**旋转：θ = π → **每个**关节的 `(x, z)` 都变号（**手算**期望）。

    ⚠️ **只旋 root 与 facing = 规格级缺陷**（审计 E2）：背面机位素材渲染出来
    「人偶身体」与「朝向箭头 / 8 点文案」**差 180°**，**不报错**。

    **若把 `apply_stage_rotation` 改成只旋 root 与 facing**，这条立刻变红。
    """
    material = _world_frame()
    aligned = apply_stage_rotation(
        world_frames=[material], roots=[(0.0, 0.0, 0.0)], facings=[0.0], radians=math.pi
    )

    rotated = aligned.world_frames[0]
    assert len(rotated) == len(JOINT_NAMES)
    for index, name in enumerate(JOINT_NAMES):
        point = material[index]
        assert point is not None
        assert rotated[index] is not None
        assert rotated[index][0] == pytest.approx(-point[0], abs=1e-12), name
        assert rotated[index][2] == pytest.approx(-point[2], abs=1e-12), name


def test_the_root_of_the_aligned_segment_is_rotated_as_well() -> None:
    """**「施加对象 = 整帧」的 root 那一半**：root **必须**跟着旋（**手算**期望）。

    ⚠️ **第四十八轮 AU1**：原先这条约束**没有任何反例在守** —— 不变式 ⑧ 只看肩 + facing，
    **根本不看 root** → 把 `apply_stage_rotation` 的 roots 改成「不旋」**全套用例照样全绿**
    → 走位（root）与身体（关节）**不同向** → 俯视队形图里「人」与「箭头」打架，**不报错**。

    **若把 `apply_stage_rotation` 的 roots 换成「不旋」的版本**，这条立刻变红。
    """
    material = _world_frame()
    root = (1.0, 0.0, -2.0)

    aligned = apply_stage_rotation(
        world_frames=[material], roots=[root], facings=[0.0], radians=math.pi / 2
    )

    # 手算（θ = π/2 → cosθ = 0、sinθ = 1）：
    #   x' = x·cosθ + z·sinθ = 1.0 × 0 + (−2.0) × 1 = −2.0
    #   z' = z·cosθ − x·sinθ = (−2.0) × 0 − 1.0 × 1 = −1.0
    assert aligned.roots[0] == pytest.approx((-2.0, 0.0, -1.0), abs=1e-12)
    # 负控制：「不旋」的坏结果必须与期望**不同**（否则这条断言没有牙）
    assert root != pytest.approx((-2.0, 0.0, -1.0), abs=1e-12)


def test_the_root_guard_catches_a_version_that_does_not_rotate_the_root(tmp_path: Path) -> None:
    """**AU1 反例（真加载坏版本）**：roots **不旋** → 上面那条断言**必须红**。

    ⚠️ **不是自证**：这里加载的是**真的被改坏的模块**（`rotated_roots = tuple(roots)`）
    → 它的 roots 与手算期望**不等** → 断言**有牙**。

    **若把 `apply_stage_rotation` 的 roots 换成「不旋」的版本**，这条立刻变红。
    """
    mutated = _load_mutated_stage_rotation(
        tmp_path,
        name="pipeline_stage_rotation_without_root_rotation",
        old="    rotated_roots = tuple(rotate_root_point(root, angle) for root in roots)",
        new="    rotated_roots = tuple(roots)",
    )

    aligned = mutated.apply_stage_rotation(
        world_frames=[_world_frame()],
        roots=[(1.0, 0.0, -2.0)],
        facings=[0.0],
        radians=math.pi / 2,
    )

    assert aligned.roots[0] != pytest.approx((-2.0, 0.0, -1.0), abs=1e-12)


def test_the_body_and_the_facing_stay_consistent_after_the_alignment() -> None:
    """**背面机位**（方案 §5.5.1 单测 ④）：**身体方向**与 `facing` **同向**。

    * 舞者**朝镜头**（材料帧 facing = 0）→ 舞台帧 facing = π（**面向 5 点**），身体也朝 −Z；
    * 舞者**朝观众**（材料帧 facing = π）→ 舞台帧 facing = 0（**面向 1 点**），身体也朝 +Z。

    ⚠️ **只旋 root 与 facing 的实现**：身体留在材料帧 → 这两条**必然红**（**不报错**的错误）。

    **若把关节漏旋**，这条立刻变红。
    """
    # 舞者朝镜头（材料帧 facing = 0）
    toward_camera = _world_frame()
    aligned = apply_stage_rotation(
        world_frames=[toward_camera],
        roots=[(0.0, 0.0, 0.0)],
        facings=[0.0],
        radians=math.pi,
    )
    assert aligned.facings[0] == pytest.approx(math.pi, abs=1e-12)
    assert facing_to_points(aligned.facings[0]) == "5点"
    assert _forward(aligned.world_frames[0]) == pytest.approx((0.0, 0.0, -1.0), abs=1e-12)

    # 舞者朝观众（材料帧 facing = π = 左右肩对调）
    toward_audience = _world_frame(swapped_shoulders=True)
    aligned2 = apply_stage_rotation(
        world_frames=[toward_audience],
        roots=[(0.0, 0.0, 0.0)],
        facings=[math.pi],
        radians=math.pi,
    )
    assert aligned2.facings[0] == pytest.approx(2 * math.pi, abs=1e-12)
    assert facing_to_points(aligned2.facings[0]) == "1点"
    assert _forward(aligned2.world_frames[0]) == pytest.approx((0.0, 0.0, 1.0), abs=1e-12)


# ------------------------------------------------- ④ 不变式 ⑧（只旋 root 与 facing 必红）


def test_rotating_only_the_root_and_the_facing_is_caught_by_the_alignment_invariant() -> None:
    """**反例**：**只旋 root 与 facing**（**不旋关节**）→ 舞台对齐不变式**必须**报违规。

    ⚠️ 这正是审计 E2 点名的「**不报错**的错误」：背面机位素材里「人偶身体」与
    「朝向箭头 / 8 点文案」差 180° → 8 点方位**系统性错位** → 没有任何异常抛出。

    **若把 `apply_stage_rotation` 改成只旋 root 与 facing**，这条立刻变红。
    """
    material = _world_frame()
    theta = math.pi

    # 坏版本：root 与 facing 旋了，**关节留在材料帧**
    bad_roots = tuple(rotate_root_point(root, theta) for root in ((0.0, 0.0, 0.0),))
    bad_facings = tuple(rotate_facing(facing, theta) for facing in (0.0,))
    assert bad_roots and bad_facings

    violations = check_stage_alignment(material, bad_facings[0])
    assert violations, "只旋 root 与 facing → 舞台对齐不变式**必须**报违规"
    with pytest.raises(StageRotationError):
        assert_stage_alignment(material, bad_facings[0])

    # 正确版本：整帧旋转 → 无违规
    good = apply_stage_rotation(
        world_frames=[material], roots=[(0.0, 0.0, 0.0)], facings=[0.0], radians=theta
    )
    assert check_stage_alignment(good.world_frames[0], good.facings[0]) == ()
    assert_stage_alignment(good.world_frames[0], good.facings[0])


def test_the_alignment_invariant_is_kept_after_the_alignment() -> None:
    """**整帧**旋转后，不变式 ⑧ 仍成立（旋转**保持**手性与朝向公式）。

    **若把旋转写成绕 X / Z 轴**（或只旋部分关节），这条立刻变红。
    """
    material = _world_frame()
    for radians in (0.0, math.pi / 2, math.pi, -math.pi / 2, 0.7):
        aligned = apply_stage_rotation(
            world_frames=[material],
            roots=[(0.0, 0.0, 0.0)],
            facings=[0.0],
            radians=radians,
        )
        assert check_stage_alignment(aligned.world_frames[0], aligned.facings[0]) == (), radians


# ------------------------------------------------- ⑤ root 轨同样要旋


def test_the_root_track_is_rotated_as_well() -> None:
    """**root 轨也要旋**：`x` / `z` 按**同一公式**旋，`facing` 同样 `+ θ`。

    ⚠️ **root 轨的 x / z 也是材料帧的量** → 不旋它 = **走位与身体不同向**
    → 俯视队形图里「人」与「箭头」打架，**不报错**。

    **若把 `rotate_root_track` 改成原样返回**，这条立刻变红。
    """
    track = build_root_track(
        member_id="center",
        roots=[(1.0, 0.0), (0.0, 2.0)],
        facings=[0.0, math.pi / 2],
        source=MANUAL_SOURCE,
        # ⚠️ **非零**（第四十八轮 **AU2**）：原先用默认的 `start_index = 0` →
        # 断言退化成 `0 == 0` → **恒真断言**（断言在，但不咬）。
        start_index=30,
    )
    rotated = rotate_root_track(track, math.pi / 2)

    assert rotated.member_id == track.member_id
    # ⚠️ **全局帧基准**（`AGENTS.md` §3.3）：旋转**不改变**帧号 → 必须是 **30**（不是 0）
    assert rotated.start_index == 30
    assert rotated.start_index == track.start_index
    assert rotated.source == track.source
    assert len(rotated.samples) == len(track.samples)

    # 第 0 个样本：(x, z) = (1, 0) → θ = π/2 → (0, −1)（手算）
    assert rotated.samples[0].x == pytest.approx(0.0, abs=1e-12)
    assert rotated.samples[0].z == pytest.approx(-1.0, abs=1e-12)
    assert rotated.samples[0].facing == pytest.approx(math.pi / 2, abs=1e-12)
    # 第 1 个样本：(x, z) = (0, 2) → θ = π/2 → (2, 0)（手算）
    assert rotated.samples[1].x == pytest.approx(2.0, abs=1e-12)
    assert rotated.samples[1].z == pytest.approx(0.0, abs=1e-12)
    assert rotated.samples[1].facing == pytest.approx(math.pi, abs=1e-12)


def test_the_root_track_keeps_its_warnings_after_the_rotation() -> None:
    """**降级告警原样保留**：旋转**不许**把 `warnings` 静默丢掉（**不许**静默通过）。

    ⚠️ **第四十八轮 AU2**：`rotate_root_track` 的 `warnings` **零断言** →
    把它改成 `warnings=()` **全套用例照样全绿** → 旋转后的走位轨**可以静默丢掉降级告警**
    → 「朝向无法解算」这件事**消失得无声无息**。

    **若把 `rotate_root_track` 的 `warnings` 改成 `()`**，这条立刻变红。
    """
    track = build_root_track(
        member_id="center",
        roots=[(1.0, 0.0), (0.0, 2.0)],
        facings=[0.0, None],  # 第二帧的朝向**无法解算** → 必然产生一条告警
        source=MANUAL_SOURCE,
        start_index=30,
    )
    assert track.warnings, "样本必须真的带一条告警（否则下面的断言是恒真的）"
    assert track.warnings[0].code == "facing_unavailable"

    rotated = rotate_root_track(track, math.pi / 2)

    assert rotated.warnings == track.warnings
    assert rotated.warnings[0].code == "facing_unavailable"
    assert rotated.warnings[0].frame_indices == track.warnings[0].frame_indices


def test_the_root_track_guards_catch_a_version_that_drops_the_start_index(tmp_path: Path) -> None:
    """**AU2 反例（真加载坏版本）**：丢掉 `start_index` → 断言**必须红**。

    **若把 `rotate_root_track` 的 `start_index` 改成 `0`**，这条立刻变红。
    """
    mutated = _load_mutated_stage_rotation(
        tmp_path,
        name="pipeline_stage_rotation_without_start_index",
        old="        start_index=track.start_index,",
        new="        start_index=0,",
    )
    track = build_root_track(
        member_id="center",
        roots=[(1.0, 0.0), (0.0, 2.0)],
        facings=[0.0, math.pi / 2],
        source=MANUAL_SOURCE,
        start_index=30,
    )

    rotated = mutated.rotate_root_track(track, math.pi / 2)

    assert rotated.start_index != 30


def test_the_root_track_guards_catch_a_version_that_drops_the_warnings(tmp_path: Path) -> None:
    """**AU2 反例（真加载坏版本）**：丢掉 `warnings` → 断言**必须红**。

    **若把 `rotate_root_track` 的 `warnings` 改成 `()`**，这条立刻变红。
    """
    mutated = _load_mutated_stage_rotation(
        tmp_path,
        name="pipeline_stage_rotation_without_warnings",
        old="        warnings=track.warnings,",
        new="        warnings=(),",
    )
    track = build_root_track(
        member_id="center",
        roots=[(1.0, 0.0), (0.0, 2.0)],
        facings=[0.0, None],
        source=MANUAL_SOURCE,
        start_index=30,
    )

    rotated = mutated.rotate_root_track(track, math.pi / 2)

    assert rotated.warnings != track.warnings


def test_the_root_track_and_the_full_track_agree_on_the_facing() -> None:
    """**root 轨与 full 轨的 facing 同源同值**（旋转后仍同值）。

    ⚠️ 两条轨的 **facing 落位不同**（root 轨 = stride 3 的第 3 个；full 轨 = stride 77
    的第 77 个）→ **不许**混用；本条守的是「**值**必须同源」。

    **若只给其中一条轨加角**，这条立刻变红。
    """
    facings = [0.0, 0.5, math.pi]
    material = _world_frame()
    aligned = apply_stage_rotation(
        world_frames=[material] * len(facings),
        roots=[(0.0, 0.0, 0.0)] * len(facings),
        facings=facings,
        radians=math.pi / 2,
    )
    track = build_root_track(
        member_id="center",
        roots=[(0.0, 0.0)] * len(facings),
        facings=facings,
        source=MANUAL_SOURCE,
    )
    rotated = rotate_root_track(track, math.pi / 2)

    for index, facing in enumerate(aligned.facings):
        assert rotated.samples[index].facing == pytest.approx(facing, abs=1e-12)


def test_a_root_sample_with_an_unknown_facing_stays_unknown() -> None:
    """某帧的朝向**无法解算** → 旋转后**仍然是** `None`（**不用 0 冒充**）。

    **若把 `None` 变成 0.0**，这条立刻变红。
    """
    assert rotate_root_sample(1.0, 0.0, None, math.pi / 2)[2] is None


def test_the_root_point_is_rotated_with_the_same_formula() -> None:
    """**root 的水平坐标**与关节走**同一公式**（不是另一份）。

    **若 root 用了另一套符号**，这条立刻变红。
    """
    root = rotate_root_point((1.0, 0.0, 0.0), math.pi / 2)
    point = rotate_point((1.0, 0.0, 0.0), math.pi / 2)

    assert root == pytest.approx(point, abs=1e-12)


# ------------------------------------------------- ⑥ 机位映射表只有一份


def test_the_preset_mapping_is_the_one_of_ingest() -> None:
    """**复用** `ingest.resolve_stage_rotation` —— **不许**写第二份映射表。

    ⚠️ 档位 → 角度的表**只有一份**（在 `ingest.py`）→ 两处各写一份 = **两边慢慢分叉**，
    **且不报错**。

    **若在本模块里另写一份档位表**，下面的「源码里没有第二份表」那条立刻变红。
    """
    from pipeline import ingest

    assert resolve_stage_rotation is ingest.resolve_stage_rotation
    assert resolve_stage_rotation("front") == pytest.approx(0.0, abs=1e-12)
    assert resolve_stage_rotation("dancer_left") == pytest.approx(math.pi / 2, abs=1e-12)
    assert resolve_stage_rotation("back") == pytest.approx(math.pi, abs=1e-12)
    assert resolve_stage_rotation("dancer_right") == pytest.approx(-math.pi / 2, abs=1e-12)


def test_the_module_holds_no_second_preset_table() -> None:
    """**源码级**：本模块**不得**出现第二份「档位 → 角度」的表（**字符串常量**级别）。

    ⚠️ **AST 级**判据（不是行前缀匹配）→ 多行 / 括号写法**也抓得住**。

    **若在本模块里写一份 `{"front": 0.0, ...}`**，这条立刻变红。
    """
    constants = module_string_constants(SRC_DIR / "stage_rotation.py")
    forbidden = {"front", "dancer_left", "dancer_right", "back"}
    hits = sorted(value for value in constants if value.strip().lower() in forbidden)
    assert hits == [], f"机位 → 角度的映射表只许有一份（ingest.py）：{hits}"


def test_the_module_imports_the_angle_resolver_from_ingest() -> None:
    """**源码级**：机位映射**必须**来自 `pipeline.ingest`（**导入层面**）。

    **若改成自己实现一份**，这条立刻变红。
    """
    imported = module_imported_names(SRC_DIR / "stage_rotation.py")
    assert "pipeline.ingest" in imported
    assert "resolve_stage_rotation" in imported


# ------------------------------------------------- ⑦ 纯函数 / 边界


def test_the_module_is_pure() -> None:
    """**纯函数**：无时钟、无随机、无 IO 副作用（同样的输入 → 逐位相同的输出）。

    ⚠️ **共享层与管线的通用红线**：动画逻辑不许读时钟 / 用随机数。

    **若在本模块里引入 `time` / `random` / `os` 之类的依赖**，这条立刻变红。
    """
    imported = module_imported_names(SRC_DIR / "stage_rotation.py")
    forbidden = {"time", "random", "os", "pathlib", "shutil", "json", "io", "subprocess"}
    hits = sorted(name for name in imported if name.split(".")[0] in forbidden)
    assert hits == [], f"舞台对齐必须是纯函数（不许有这些依赖）：{hits}"


def test_the_rotation_is_deterministic() -> None:
    """**确定性**：同样输入 → 逐位相同的输出（不依赖时钟 / 随机 / 遍历序）。

    **若把旋转改成依赖随机数 / 迭代序**，这条立刻变红。
    """
    material = _world_frame()
    first = apply_stage_rotation(
        world_frames=[material], roots=[(0.0, 0.0, 0.0)], facings=[0.3], radians=0.7
    )
    second = apply_stage_rotation(
        world_frames=[material], roots=[(0.0, 0.0, 0.0)], facings=[0.3], radians=0.7
    )

    assert first.world_frames == second.world_frames
    assert first.roots == second.roots
    assert first.facings == second.facings
    assert first.stage_rotation == second.stage_rotation


def test_an_invalid_angle_is_reported_instead_of_producing_nan() -> None:
    """**非法角度** → **明确报错**（不静默产出 `NaN`）。

    ⚠️ `NaN` 会一路流进 `package.json` → Python 的 `json.loads` 接受、
    **JS 的 `JSON.parse` 直接崩**（几层各说各话，审计 AM6）。

    **若把角度校验去掉**，这条立刻变红。
    """
    with pytest.raises(StageRotationError):
        rotate_point((1.0, 0.0, 0.0), math.nan)
    with pytest.raises(StageRotationError):
        rotate_point((1.0, 0.0, 0.0), math.inf)
    with pytest.raises(StageRotationError):
        apply_stage_rotation(world_frames=[], roots=[], facings=[], radians=math.nan)


def test_a_missing_joint_stays_missing() -> None:
    """缺失的关节 → 旋转后**仍然是** `None`（**不用 0 冒充**）。

    **若把 `None` 变成 (0, 0, 0)**，这条立刻变红（画面上多出一个假关节）。
    """
    frame: list[WorldJoint] = list(_world_frame())
    frame[JOINT_NAMES.index("l_wrist")] = None

    rotated = rotate_world_frame(tuple(frame), math.pi / 2)

    assert rotated[JOINT_NAMES.index("l_wrist")] is None
    assert rotated[JOINT_NAMES.index("r_wrist")] is not None


def test_inconsistent_inputs_are_reported() -> None:
    """帧数不一致 / 关节数不对 → **明确报错**（不静默截断 / 补齐）。

    **若把校验去掉**，这条立刻变红。
    """
    material = _world_frame()
    with pytest.raises(StageRotationError):
        apply_stage_rotation(
            world_frames=[material],
            roots=[(0.0, 0.0, 0.0), (0.0, 0.0, 0.0)],
            facings=[0.0],
            radians=math.pi,
        )
    with pytest.raises(StageRotationError):
        rotate_world_frame(tuple(material[:5]), math.pi)


def test_the_module_does_not_read_the_beat_products() -> None:
    """**不读 `beats.py` 的任何产物**（节拍只用于候选标注的时间点）。

    ⚠️ **AST 级**（第四十七轮 **AT2** 的口径）：多行导入写法**也抓得住**。
    """
    from source_guards import assert_no_imported_module

    assert_no_imported_module(SRC_DIR / "stage_rotation.py", "beats", "舞台对齐不读节拍产物")


def test_the_module_does_not_assemble_a_package() -> None:
    """**边界**：T17 **只做旋转** —— 组包与「把 `stage_rotation` 字段写进素材包」属 **T18**。

    ⚠️ **源码级**判据：模块里**不得**出现 `package.json` 这类**组包**痕迹。

    **若在本模块里顺手写了包**，这条立刻变红。
    """
    constants = module_string_constants(SRC_DIR / "stage_rotation.py")
    hits = sorted(value for value in constants if "package.json" in value)
    assert hits == [], f"组包属 T18，本模块只做旋转：{hits}"


# ------------------------------------------------- ⑧ 契约零变化


def test_the_data_contract_is_unchanged() -> None:
    """**契约零变化**：`schema_version` 仍为 **1**，`stage_rotation` 字段**早已存在**。

    ⚠️ T17 **不新增字段、不改格式** → **不递增** `schema_version`。

    **若顺手改了 schema**，这条立刻变红。
    """
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    properties = schema["$defs"]["v1"]["properties"]

    assert properties["schema_version"]["const"] == 1
    assert "stage_rotation" in properties
    assert properties["stage_rotation"]["type"] == "number"


def test_the_aligned_segment_is_immutable() -> None:
    """产物是**不可变**的（`frozen`）→ 调用方改不动它。

    **若把 `frozen` 去掉**，这条立刻变红。
    """
    aligned = apply_stage_rotation(
        world_frames=[_world_frame()], roots=[(0.0, 0.0, 0.0)], facings=[0.0], radians=0.0
    )
    assert isinstance(aligned, StageAlignedSegment)

    with pytest.raises(FrozenInstanceError):
        aligned.stage_rotation = 1.0  # type: ignore[misc]
