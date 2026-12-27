"""`pipeline/transform.py` 的单测（阶段 ② · T14）。

覆盖**第四十四轮审计 §7W.2 的 T14 准入清单**（逐条都有**真能触发它的反例**）：

1. **轴映射不在 T14 再做一次**（**AQ2**）—— T13 → T14 串起来的 y / z 符号与 §3.1 一致；
2. **帧率只有一个真相源**（本模块**不碰**帧率）；
3. **AQ1 的可信判据** —— 幻觉脚点（`presence = 3.0e-07`）**不得**进入接地与归一化；
4. **`scale` 是整段常量**（不是逐帧）；
5. **P95 用最近秩**（**不插值**）；
6. **估高 = 头顶高 − 最低脚 y**，与接地**同一个脚参考点**（审计 E1 的 **+4.9%**）；
7. **样本数不足（n < 20）→ 降级 median + warning**；
8. **`hip_height(t)` 逐帧**推导（脚着地假设）；
9. **世界化**：root = 髋部在地面上的投影；
10. **`stage_rotation` 属 T17**（不抢活）· **不读 `beats.py` 的产物**；
11. **median 的偶数口径**（第四十五轮 **AR1**）—— 与 `percentile_nearest_rank(v, 0.5)` **恒等**；
12. **世界化必须乘 `scale`**（第四十五轮 **AR2**）—— `scale ≠ 1` 的反例（否则删掉 `* value` 全绿）。

⚠️ 本文件**不依赖 MediaPipe、不联网**（用**合成关节序列**）。
⚠️ **期望值是手算的**（不复用生产代码的公式）→ 否则断言会变成「用同一个式子自证」。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from pipeline.joints import JOINT_NAMES, JointFrame, MpLandmark, map_frame
from pipeline.transform import (
    FOOT_JOINT_NAMES,
    HEAD_TOP_COMPENSATION_M,
    TARGET_HEIGHT_M,
    TransformError,
    compute_hip_height,
    compute_scale,
    estimate_frame_height,
    foot_reference_y,
    median_nearest_rank,
    percentile_nearest_rank,
    resolve_scale_value,
    to_world,
    transform_frames,
)
from source_guards import (
    ROTATION_PATTERN,
    SRC_DIR,
    assert_legal_python,
    assert_no_identifier_matching,
    assert_no_imported_module,
    assert_no_rotation_entry,
)
from synthetic_pose import MP_INDEX_BY_JOINT, PROJECT_FIGURE, mp_landmarks_from_project

#: 审计实测里「不在画面里」的那个踝关节的置信度（**正数** —— 不是 0）。
HALLUCINATED_PRESENCE: float = 3.0e-07

#: 审计实测：鼻尖局部高（米）与幻觉最低脚局部 y（米）。
AUDIT_NOSE_HEIGHT: float = 0.5797
AUDIT_HALLUCINATED_FOOT_Y: float = -0.2765


def _figure(**overrides: tuple[float, float, float]) -> dict[str, tuple[float, float, float]]:
    """假人偶坐标表（默认 `PROJECT_FIGURE` + 覆盖）。

    :param overrides: 关节名 → 坐标
    :returns: 坐标表
    """
    figure = {name: tuple(point) for name, point in PROJECT_FIGURE.items()}
    figure.update(overrides)
    return figure


def _landmarks(
    figure: Mapping[str, tuple[float, float, float]],
    *,
    visibility: float = 0.95,
    presence: float = 0.9,
    presence_by_joint: Mapping[str, float] | None = None,
    visibility_by_joint: Mapping[str, float] | None = None,
) -> tuple[MpLandmark, ...]:
    """按坐标表造 33 个 MP landmark（**逐关节**覆盖可见度 / 存在度）。

    :param figure: 项目坐标表
    :param visibility: 默认可见度
    :param presence: 默认存在度
    :param presence_by_joint: 逐关节覆盖的**存在度**
    :param visibility_by_joint: 逐关节覆盖的**可见度**
    :returns: 33 个 landmark
    """
    landmarks = list(mp_landmarks_from_project(figure, visibility=visibility, presence=presence))
    for overrides, attribute in (
        (presence_by_joint or {}, "presence"),
        (visibility_by_joint or {}, "visibility"),
    ):
        for name, value in overrides.items():
            index = MP_INDEX_BY_JOINT[name]
            landmarks[index] = replace(landmarks[index], **{attribute: value})
    return tuple(landmarks)


def _frame(
    figure: Mapping[str, tuple[float, float, float]] | None = None,
    *,
    presence_by_joint: Mapping[str, float] | None = None,
    visibility_by_joint: Mapping[str, float] | None = None,
) -> JointFrame:
    """造一帧（走 **T13 的映射链路** → 本项目坐标系）。

    :param figure: 项目坐标表（默认 `PROJECT_FIGURE`）
    :param presence_by_joint: 逐关节覆盖的**存在度**
    :param visibility_by_joint: 逐关节覆盖的**可见度**
    :returns: 一帧的 19 个关节读数
    """
    source = dict(PROJECT_FIGURE) if figure is None else figure
    return map_frame(
        _landmarks(
            source,
            presence_by_joint=presence_by_joint,
            visibility_by_joint=visibility_by_joint,
        )
    )


def _frame_with_height(height: float, *, foot_y: float = -0.95) -> JointFrame:
    """造一帧，使它的 `h_t` 恰好 = `height`（脚趾局部 y = `foot_y`）。

    :param height: 目标 `h_t`（米）
    :param foot_y: 脚趾的局部 y（米）
    :returns: 一帧的 19 个关节读数
    """
    figure = _figure(
        head=(0.0, height - HEAD_TOP_COMPENSATION_M + foot_y, 0.03),
        l_ankle=(0.12, foot_y + 0.05, 0.0),
        r_ankle=(-0.11, foot_y + 0.05, -0.01),
        l_toe=(0.12, foot_y, 0.12),
        r_toe=(-0.11, foot_y, 0.10),
    )
    return _frame(figure)


def _world_index(name: str) -> int:
    """关节名 → 在 19 项世界坐标里的下标。

    :param name: 语义关节名
    :returns: 下标
    """
    return JOINT_NAMES.index(name)


# ------------------------------------------------- ① 轴映射（AQ2）：不再翻轴


def test_transform_does_not_flip_the_axes_again() -> None:
    """**T13 → T14 串起来**：y / z 的符号关系与 §3.1 一致（**不再翻一次轴**）。

    ⚠️ 再翻一次 = `y` 回「向下」、`z` 回「远离相机」→ **画面上下颠倒 + 深度反向**
    （左右看着仍对）→ **不报错**。
    """
    figure = _figure(head=(0.0, 0.62, 0.20), l_shoulder=(0.18, 0.45, -0.05))
    frame = _frame(figure)

    head = frame.position_of("head")
    shoulder = frame.position_of("l_shoulder")
    assert head is not None and shoulder is not None
    # T13 的产物：+Y 向上（头在肩之上）、+Z 朝向镜头（更近的点 z 更大）
    assert head[1] > shoulder[1]
    assert head[2] > shoulder[2]

    frames = [frame] * 25
    scale = compute_scale(frames).scale
    hip = compute_hip_height(frames, scale=scale)
    world = to_world(frame, root=(0.0, 0.0, 0.0), hip_height=hip.heights[0], scale=scale)

    world_head = world[_world_index("head")]
    world_shoulder = world[_world_index("l_shoulder")]
    assert world_head is not None and world_shoulder is not None
    # T14 之后：**符号关系不变**
    assert (world_head[1] - world_shoulder[1]) * (head[1] - shoulder[1]) > 0
    assert (world_head[2] - world_shoulder[2]) * (head[2] - shoulder[2]) > 0


def test_transform_does_not_define_a_second_axis_mapping() -> None:
    """**轴映射的唯一施加点**（AQ2）：T14 **只消费**已转换的坐标。"""
    text = (SRC_DIR / "transform.py").read_text(encoding="utf-8")
    assert "MP_TO_PROJECT_AXIS" not in text, "T14 不该再引入轴映射常量"
    assert "MpLandmark" not in text, "T14 只消费已转换的坐标，不该碰 MP 原始 landmark"


def test_transform_does_not_define_its_own_fps_mapping() -> None:
    """**帧率只有一个真相源**（`pipeline.ingest.resolve_target_fps`）—— T14 不碰帧率。"""
    text = (SRC_DIR / "transform.py").read_text(encoding="utf-8")
    assert "resolve_target_fps" not in text
    imports = [line for line in text.splitlines() if line.strip().startswith(("import ", "from "))]
    assert not any("ingest" in line for line in imports)


# ------------------------------------------------- ② AQ1：可信判据


def test_a_hallucinated_ankle_with_a_tiny_presence_is_treated_as_missing() -> None:
    """**AQ1 反例 ①**：不在画面里的踝关节给的是 `presence = 3.0e-07 > 0`
    → 必须被判为**缺失**（旧判据 `presence <= 0` **触发 0/4** → 幻觉点被当成真脚）。"""
    frame = _frame(
        presence_by_joint={
            "l_ankle": HALLUCINATED_PRESENCE,
            "r_ankle": 2.9e-07,
            "l_toe": 9.5e-07,
            "r_toe": 9.0e-07,
        }
    )
    for name in FOOT_JOINT_NAMES:
        assert frame.position_of(name) is None, name
        assert frame.confidence_of(name) is None, name


def test_hallucinated_feet_never_produce_a_scale() -> None:
    """**AQ1 反例 ②**：污染场景**不得**产出 `scale = 1.6896` / 落地身高 **2.87 m**。

    ⚠️ 旧口径（`presence <= 0`）会算出的值（**手算**，只作对照）：
    `h_t = (0.5797 + 0.15) − (−0.2765) = 1.0062` → `scale = 1.6896` → 落地身高 2.87 m。
    """
    polluted = _frame(
        _figure(
            head=(0.0, AUDIT_NOSE_HEIGHT, 0.03),
            l_ankle=(0.12, AUDIT_HALLUCINATED_FOOT_Y, 0.0),
            r_ankle=(-0.11, 0.006938692647963762, -0.01),
            l_toe=(0.12, -0.015712976455688477, 0.12),
            r_toe=(-0.11, 0.21957601606845856, 0.10),
        ),
        presence_by_joint={name: HALLUCINATED_PRESENCE for name in FOOT_JOINT_NAMES},
    )

    # 旧口径会算出的值（手算对照）
    old_height = (AUDIT_NOSE_HEIGHT + HEAD_TOP_COMPENSATION_M) - AUDIT_HALLUCINATED_FOOT_Y
    old_scale = TARGET_HEIGHT_M / old_height
    assert old_scale == pytest.approx(1.6896, abs=1e-4)
    assert TARGET_HEIGHT_M * old_scale == pytest.approx(2.87, abs=1e-2)

    # 新口径：整段没有一帧有可信脚点 → **明确报错**（**不产出任何 scale**）
    with pytest.raises(TransformError):
        compute_scale([polluted] * 25)
    with pytest.raises(TransformError):
        compute_hip_height([polluted] * 25, scale=1.0)


def test_a_segment_with_polluted_frames_keeps_the_correct_scale() -> None:
    """污染帧被**排除** → 整段 `scale` 仍来自可信帧 → 落地身高 **1.70 m**（不是 2.87 m）。"""
    good = [_frame_with_height(1.70) for _ in range(25)]
    polluted = _frame(
        _figure(
            head=(0.0, AUDIT_NOSE_HEIGHT, 0.03),
            l_ankle=(0.12, AUDIT_HALLUCINATED_FOOT_Y, 0.0),
        ),
        presence_by_joint={name: HALLUCINATED_PRESENCE for name in FOOT_JOINT_NAMES},
    )

    result = compute_scale([*good, polluted])

    assert result.sample_count == 25
    assert result.degraded is False
    assert result.scale == pytest.approx(1.0, abs=1e-12)
    assert TARGET_HEIGHT_M * result.scale == pytest.approx(1.70, abs=1e-9)
    assert result.scale != pytest.approx(1.6896, abs=1e-3)
    assert any(warning.code == "height_sample_skipped" for warning in result.warnings)


def test_a_hallucinated_foot_below_the_real_feet_cannot_lift_the_body() -> None:
    """幻觉脚点比真脚**更低**时，接地**不得**被它带偏（否则整个人悬空 25 cm）。"""
    frame = _frame(
        _figure(
            l_ankle=(0.12, -1.20, 0.0),
            r_ankle=(-0.11, -1.20, -0.01),
            l_toe=(0.12, -0.95, 0.12),
            r_toe=(-0.11, -0.95, 0.10),
        ),
        presence_by_joint={
            "l_ankle": HALLUCINATED_PRESENCE,
            "r_ankle": HALLUCINATED_PRESENCE,
        },
    )

    result = compute_hip_height([frame] * 25, scale=1.0)

    # 真脚（脚趾）在 −0.95 m → 髋高 0.95 m；幻觉点在 −1.20 m（更低）→ **不得**被取用
    assert result.heights[0] == pytest.approx(0.95, abs=1e-12)
    assert result.fallback_frames == ()


# ------------------------------------------------- ③ scale：整段常量 / 逐帧被拒


def test_scale_is_one_constant_for_the_whole_segment() -> None:
    """**`scale` 是整段常量**（审计 D8）—— 逐帧缩放会伪装成「人在长高 / 变矮」。"""
    frames = [_frame_with_height(1.70 if index % 2 == 0 else 1.60) for index in range(26)]

    result = compute_scale(frames)

    assert result.sample_count == 26
    assert result.degraded is False
    assert isinstance(result.scale, float)
    # 同一把尺子喂给每一帧 → 逐帧髋高按**同一个**系数换算
    heights = compute_hip_height(frames, scale=result.scale)
    assert len(heights.heights) == 26


def test_per_frame_scale_is_rejected() -> None:
    """**逐帧 `scale` 必须被拒绝**（`scale` 会写进 `.bin` → 必须跨机器一致）。"""
    frame = _frame_with_height(1.70)

    with pytest.raises(TransformError):
        resolve_scale_value([1.0, 1.1])
    with pytest.raises(TransformError):
        compute_hip_height([frame], scale=[1.0, 1.1])
    with pytest.raises(TransformError):
        to_world(frame, root=(0.0, 0.0, 0.0), hip_height=0.95, scale=(1.0, 1.1))


# ------------------------------------------------- ④ P95 最近秩（不插值）


def test_percentile_uses_the_nearest_rank_not_interpolation() -> None:
    """**P95 = 最近秩**（`sorted[ceil(0.95 × n) − 1]`）—— **不插值**（审计 F4）。

    ⚠️ 线性插值（numpy 默认）在 n = 20 时会给 2.805，最近秩给 2.80 → **两者不同**。
    """
    values = [1.0 + 0.1 * index for index in range(20)]
    frames = [_frame_with_height(value) for value in values]

    result = compute_scale(frames)

    assert result.degraded is False
    assert result.sample_count == 20
    assert result.height == pytest.approx(2.80, abs=1e-12)
    # 线性插值会给的值（手算对照）
    linear = 2.80 + 0.05 * (2.90 - 2.80)
    assert linear == pytest.approx(2.805, abs=1e-12)
    assert result.height != pytest.approx(linear, abs=1e-9)


def test_percentile_formula_is_the_specified_one() -> None:
    """**百分位算法写死**（`ceil(0.95 × n) − 1`，0-based）。"""
    values = [1.0 + 0.1 * index for index in range(20)]
    assert percentile_nearest_rank(values, 0.95) == pytest.approx(2.80, abs=1e-12)
    assert percentile_nearest_rank([1.0], 0.95) == pytest.approx(1.0, abs=1e-12)
    assert percentile_nearest_rank([3.0, 1.0, 2.0], 0.95) == pytest.approx(3.0, abs=1e-12)


def test_short_segments_degrade_to_median_with_a_warning() -> None:
    """**n < 20 → 降级为 median + warning**（不许静默）。"""
    frames = [_frame_with_height(1.0 + 0.1 * index) for index in range(10)]

    result = compute_scale(frames)

    assert result.degraded is True
    assert result.sample_count == 10
    # median（最近秩口径，**与 P95 同一个函数**）：sorted[ceil(0.5 × 10) − 1] = sorted[4] = 1.4
    assert result.height == pytest.approx(1.4, abs=1e-12)
    # 旧实现（偶数时靠后）= 1.5 → 实现**不得**取它（第四十五轮 AR1）
    assert result.height != pytest.approx(1.5, abs=1e-9)
    # 两个中间值的算术平均 = 1.45 → 实现**不得**取它（那是一种插值）
    assert result.height != pytest.approx(1.45, abs=1e-9)
    # 落地身高随口径而变（1.7 / 1.4 = 1.2143 vs 1.7 / 1.5 = 1.1333，差 6.7%）
    assert result.scale == pytest.approx(1.7 / 1.4, abs=1e-9)
    assert result.scale != pytest.approx(1.7 / 1.5, abs=1e-6)
    assert any(warning.code == "scale_sample_too_few" for warning in result.warnings)


def test_median_uses_the_nearest_rank_not_the_average() -> None:
    """**median 的算法写死**（与 P95 **同一个函数**：最近秩，偶数个取靠前那个）。

    ⚠️ 第四十五轮 **AR1**：原先 docstring 写「偶数个**取靠前**那个」而实现取的是
    `ordered[n // 2]`（偶数时**靠后**）→ **同一份样本两个函数给出不同答案**
    （`percentile_nearest_rank(v, 0.5)` = 1.4 vs `median_nearest_rank(v)` = 1.5）
    → 同一段素材有**两套 `scale`**（差 6.7%）→ `scale` 写进 `.bin` → 跨实现不可复现。
    """
    values = [1.0 + 0.1 * index for index in range(10)]
    # **偶数样本**（n = 10）→ 取靠前那个 = sorted[ceil(0.5 × 10) − 1] = sorted[4] = 1.4
    assert median_nearest_rank(values) == pytest.approx(1.4, abs=1e-12)
    assert median_nearest_rank([1.0, 2.0, 3.0]) == pytest.approx(2.0, abs=1e-12)
    # **恒等**：与 `percentile_nearest_rank(v, 0.5)` 是**同一个实现**（不两套口径）
    assert median_nearest_rank(values) == percentile_nearest_rank(values, 0.5)
    assert median_nearest_rank([3.0, 1.0, 2.0, 4.0]) == percentile_nearest_rank(
        [3.0, 1.0, 2.0, 4.0], 0.5
    )
    # 旧实现（偶数时靠后）= 1.5 → **不得**被取用
    assert median_nearest_rank(values) != pytest.approx(1.5, abs=1e-9)
    # 两中间值的算术平均 = 1.45 → 那是一种插值，**不得**被取用
    assert median_nearest_rank(values) != pytest.approx(1.45, abs=1e-9)


# ------------------------------------------------- ⑤ 估高与接地：同一把尺子


def test_height_estimate_and_grounding_share_the_same_foot_reference() -> None:
    """**审计 E1 的 +4.9%**：接地取**脚趾**（不是踝）→ 落地身高 **1.70 m**（±1%）。"""
    # 鼻尖局部高 1.55 m + 头顶补偿 0.15 = 头顶高 1.70 m；脚趾在 y = 0（地面）、踝在 y = 0.08
    figure = _figure(
        head=(0.0, 1.55, 0.03),
        l_ankle=(0.12, 0.08, 0.0),
        r_ankle=(-0.11, 0.08, -0.01),
        l_toe=(0.12, 0.0, 0.12),
        r_toe=(-0.11, 0.0, 0.10),
    )
    frames = [_frame(figure) for _ in range(25)]

    result = compute_scale(frames)

    assert result.scale == pytest.approx(1.0, abs=1e-12)
    assert TARGET_HEIGHT_M * result.scale == pytest.approx(1.70, abs=1e-9)
    # 旧口径（拿踝当地面参考）：h = (1.55 + 0.15) − 0.08 = 1.62 → scale = 1.0494 → 落地 1.784 m
    wrong_scale = TARGET_HEIGHT_M / ((1.55 + HEAD_TOP_COMPENSATION_M) - 0.08)
    assert wrong_scale == pytest.approx(1.0494, abs=1e-4)
    assert 1.70 * wrong_scale == pytest.approx(1.784, abs=1e-3)
    assert result.scale != pytest.approx(wrong_scale, abs=1e-6)


def test_grounding_puts_the_lowest_foot_on_the_ground() -> None:
    """**接地**：每帧最低的脚落在 y = 0（ε = 1e-3 m 的守门断言）。"""
    frames = [_frame_with_height(1.70) for _ in range(25)]
    scale = compute_scale(frames).scale
    hip = compute_hip_height(frames, scale=scale)

    for frame, height in zip(frames, hip.heights, strict=True):
        world = to_world(frame, root=(0.0, 0.0, 0.0), hip_height=height, scale=scale)
        foot_ys = [world[_world_index(name)][1] for name in FOOT_JOINT_NAMES]
        assert min(foot_ys) == pytest.approx(0.0, abs=1e-12)
        assert all(value >= -1e-3 for value in foot_ys)


def test_hip_height_varies_per_frame() -> None:
    """**`hip_height(t)` 逐帧**推导（脚着地假设）—— 写死成常量 → 脚陷地下 / 整体浮空。"""
    standing = _frame_with_height(1.70, foot_y=-0.95)
    crouching = _frame_with_height(1.30, foot_y=-0.60)
    frames = [standing, crouching] * 13

    result = compute_hip_height(frames, scale=1.0)

    assert result.heights[0] == pytest.approx(0.95, abs=1e-12)
    assert result.heights[1] == pytest.approx(0.60, abs=1e-12)
    assert result.heights[0] != pytest.approx(result.heights[1], abs=1e-6)


def test_a_frame_without_trusted_feet_degrades_to_the_segment_statistic() -> None:
    """**可信脚点不足 → 降级 + warning**（用整段统计，**不许**拿幻觉点算）。"""
    good = [_frame_with_height(1.70) for _ in range(12)]
    broken = _frame(presence_by_joint={name: HALLUCINATED_PRESENCE for name in FOOT_JOINT_NAMES})
    frames = [*good, broken]

    result = compute_hip_height(frames, scale=1.0)

    assert result.fallback_frames == (12,)
    assert result.heights[12] == pytest.approx(0.95, abs=1e-12)
    assert any(warning.code == "foot_reference_unavailable" for warning in result.warnings)


# ------------------------------------------------- ⑥ 世界化


def test_world_coordinates_use_the_root_and_the_hip_height() -> None:
    """**世界化**：`world = (root.x, hip_height(t), root.z) + local`（走位与骨架同一份数据）。"""
    frames = [_frame_with_height(1.70) for _ in range(25)]
    scale = compute_scale(frames).scale
    hip = compute_hip_height(frames, scale=scale)
    root = (0.5, 0.0, -1.25)

    world = to_world(frames[0], root=root, hip_height=hip.heights[0], scale=scale)

    assert len(world) == 19
    for name, joint in zip(JOINT_NAMES, world, strict=True):
        local = frames[0].position_of(name)
        assert local is not None, name
        assert joint is not None, name
        assert joint[0] == pytest.approx(root[0] + local[0] * scale, abs=1e-12)
        assert joint[1] == pytest.approx(hip.heights[0] + local[1] * scale, abs=1e-12)
        assert joint[2] == pytest.approx(root[2] + local[2] * scale, abs=1e-12)


def test_world_coordinates_multiply_the_local_coordinates_by_the_scale() -> None:
    """**AR2 反例**：`scale ≠ 1` 时，世界坐标**必须**逐关节等于 `root + local × scale`。

    ⚠️ 第四十五轮 **AR2（P2）**：这条约束原先**没有任何反例在守** ——
    现有用例里 `scale` **恒等于 1.0**（`h_t = 1.70` → `scale = 1.0`）→
    把 `to_world` 里的 `* value` 删掉，**全套单测照样全绿**。
    → 本条是**唯一**能抓住它的反例（`scale ≠ 1`）。
    """
    frame = _frame_with_height(1.53)
    frames = [frame] * 25
    scale_result = compute_scale(frames)
    # `h_t = 1.53` → `scale = 1.7 / 1.53 = 1.1111`（**不是 1.0**）
    assert scale_result.scale == pytest.approx(1.7 / 1.53, abs=1e-12)
    assert scale_result.scale != pytest.approx(1.0, abs=1e-6)

    hip = compute_hip_height(frames, scale=scale_result.scale)
    root = (0.3, 0.0, -0.8)
    world = to_world(frame, root=root, hip_height=hip.heights[0], scale=scale_result.scale)

    # ① 逐关节 `world == root + local × scale`（19 项）
    assert len(world) == 19
    for name, joint in zip(JOINT_NAMES, world, strict=True):
        local = frame.position_of(name)
        assert local is not None, name
        assert joint is not None, name
        assert joint[0] == pytest.approx(root[0] + local[0] * scale_result.scale, abs=1e-12)
        assert joint[1] == pytest.approx(hip.heights[0] + local[1] * scale_result.scale, abs=1e-12)
        assert joint[2] == pytest.approx(root[2] + local[2] * scale_result.scale, abs=1e-12)

    # ② 接地后最低脚 `y == 0`（`hip_height` 与 `local.y` **都**含 `scale`）
    foot_ys = [world[_world_index(name)][1] for name in FOOT_JOINT_NAMES]
    assert min(foot_ys) == pytest.approx(0.0, abs=1e-12)

    # ③ 归一化后代表帧的落地身高**精确 = 1.70 m**（方案 §5.5.1 第 4 步写死的不变式）
    head = frame.position_of("head")
    assert head is not None
    local_height = (head[1] + HEAD_TOP_COMPENSATION_M) - min(
        frame.position_of(name)[1] for name in FOOT_JOINT_NAMES
    )
    assert local_height * scale_result.scale == pytest.approx(1.70, abs=1e-9)


def test_root_must_be_the_ground_projection() -> None:
    """**root = 髋部在地面上的投影** → `root.y` 必须为 0（否则明确报错）。"""
    frame = _frame_with_height(1.70)
    with pytest.raises(TransformError):
        to_world(frame, root=(0.0, 0.95, 0.0), hip_height=0.95, scale=1.0)


def test_transform_frames_runs_the_whole_chain() -> None:
    """**整段编排**：归一化 → 接地 → 世界化（结果可复现）。"""
    frames = [_frame_with_height(1.70) for _ in range(25)]
    roots = [(0.0, 0.0, 0.0)] * 25

    result = transform_frames(frames, roots)

    assert len(result.world_frames) == 25
    assert len(result.world_frames[0]) == 19
    assert result.scale == pytest.approx(1.0, abs=1e-12)
    assert result.hip_heights[0] == pytest.approx(0.95, abs=1e-12)
    # 同样输入 → 同样输出（纯函数）
    again = transform_frames(frames, roots)
    assert again.world_frames == result.world_frames
    assert again.scale == result.scale


def test_transform_frames_rejects_a_mismatched_root_count() -> None:
    """**帧数与 root 数不一致 → 明确报错**（不静默补齐）。"""
    frames = [_frame_with_height(1.70) for _ in range(3)]
    with pytest.raises(TransformError):
        transform_frames(frames, [(0.0, 0.0, 0.0)] * 2)


# ------------------------------------------------- ⑦ 越界与单一真相源


def test_transform_does_not_read_the_beat_products() -> None:
    """**T14 不读 `beats.py` 的任何产物**（审计 §7W.2 第 12 条）。

    ⚠️ **AST 级**（第四十八轮 **AU3**）：原先的判据是**行前缀匹配**
    （「取以 import / from 开头的行 → 看里面有没有 'beats'」）→ **多行**写法
    `from pipeline import (\n    beats,\n)` **整条绕过** → 守卫失明
    （审计实测：单行写法抓得住、多行写法存活）。
    → 现在按**导入的语法节点**（`ast.Import` / `ast.ImportFrom`）判定。

    **若把这条退回「逐行前缀匹配」**，下面那条反例立刻变红。
    """
    assert_no_imported_module(SRC_DIR / "transform.py", "beats", "T14 不读节拍产物")
    assert "downbeats" not in (SRC_DIR / "transform.py").read_text(encoding="utf-8")


def test_the_beat_import_guard_catches_the_multi_line_form_in_transform(tmp_path: Path) -> None:
    """**AU3 反例**：`transform.py` 改成**多行**导入节拍产物 → 守卫**必须**红。

    ⚠️ 审计实测（变异 **AU-M31**）：多行 `from pipeline import (beats,)` → **全套用例全绿**
    （变异存活）→ 证明「单行抓得住、多行抓不住」正是盲区。

    **若把守卫退回「逐行前缀匹配」**，这条立刻变红。
    """
    source = (SRC_DIR / "transform.py").read_text(encoding="utf-8")
    mutated = tmp_path / "transform_mutated.py"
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
        assert_no_imported_module(mutated, "beats", "T14 不读节拍产物")


def test_transform_does_not_implement_stage_rotation() -> None:
    """**`stage_rotation` 是 T17 的活**（整帧旋转）—— T14 **不做**。

    ⚠️ **大小写不敏感 + 行为级**（审计 **AQ5**：原先的子串匹配能被 `STAGE_ROTATION` 绕过）。
    """
    assert_no_identifier_matching(
        SRC_DIR / "transform.py",
        ROTATION_PATTERN,
        "stage_rotation 属 T17",
    )
    from pipeline import transform

    assert_no_rotation_entry(transform, "stage_rotation 属 T17")


def test_foot_reference_only_uses_trusted_feet() -> None:
    """**脚参考点只看可信脚点**（判据唯一一处 = `pipeline.joints`）。"""
    frame = _frame(
        presence_by_joint={"l_ankle": HALLUCINATED_PRESENCE, "r_ankle": HALLUCINATED_PRESENCE}
    )
    # 只剩两只脚趾可信 → 参考点 = 脚趾的 y
    assert foot_reference_y(frame) == pytest.approx(-0.97, abs=1e-12)
    assert estimate_frame_height(frame) == pytest.approx(
        (0.62 + HEAD_TOP_COMPENSATION_M) - (-0.97), abs=1e-12
    )
