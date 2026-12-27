"""**root 口径的前提断言**（第四十九轮 **AV1** · `formation.check_root_projection` /
`formation.assert_root_projection`）。

**AV1 的问题**：红线里「root 的口径」**并存两句** —— 旧句「root = 髋部在地面上的投影」
与新句「不许把 hips 投影回灌给 `to_world`（= 重复施加权 → 偏移叠加、不幂等）」。
两句**只在「局部 `hips` ≡ (0,0,0)」时同时成立**，而该前提**代码里无断言**；
且新禁令的失败模式被写成**无条件结论** —— **生产数据下它并不成立**。

**本文件的裁决**（与 `AGENTS.md` §3.1 / §9 同步）：

* **root 的唯一口径**：`root = 角色在世界坐标里的位置`（地面 `Y = 0` 上的走位锚点）；
* **「root ≡ 髋部在地面上的投影」是它在「局部 `hips` ≡ (0,0,0)」下的推论**
  → 该前提**写成代码级断言**（本文件逐条验它）；
* **回灌禁令的成立条件写实**：**一旦局部 `hips` 的水平分量非 0** 就产生 cm 级偏移
  且**不幂等**；**生产口径下（局部 `hips` ≡ 0）回灌偏移恰为 0、且是幂等的 no-op**。

⚠️ **判据分型**：本文件同时包含**许可型**（生产口径 → 断言通过）与**拒绝型**
（非退化样本 → 断言报错）两组 —— **没有拒绝型，许可型就是恒真的**。
"""

from __future__ import annotations

import math
from collections.abc import Mapping

import pytest
from pipeline.formation import (
    ROOT_PROJECTION_TOLERANCE_M,
    FormationError,
    assert_root_projection,
    check_root_projection,
    root_from_hips,
)
from pipeline.joints import JointFrame, map_frame
from pipeline.transform import to_world
from synthetic_pose import PROJECT_FIGURE, mp_landmarks_from_project

#: 走位的世界坐标（**米**）—— 与合成人偶无关的常量。
_ROOT: tuple[float, float, float] = (0.5, 0.0, -1.25)

#: 世界化用的 `scale`（**整段常量**）—— 偏移 = `scale × 局部 hips 偏移`。
_SCALE: float = 2.0

#: 髋高（**米**）。
_HIP_HEIGHT: float = 0.95


def _frame(figure: Mapping[str, tuple[float, float, float]] | None = None) -> JointFrame:
    """造一帧（走 **T13 的映射链路** → 本项目坐标系）。

    :param figure: 项目坐标表（缺省 = `PROJECT_FIGURE`）
    :returns: 一帧的 19 个关节读数
    """
    source = dict(PROJECT_FIGURE) if figure is None else dict(figure)
    return map_frame(tuple(mp_landmarks_from_project(source)))


def _production_figure() -> dict[str, tuple[float, float, float]]:
    """**生产口径**的假人偶（局部 `hips` ≡ `(0, 0, 0)`）。

    ⚠️ MediaPipe 的 `worldLandmarks` **原点就是髋部中点** → 生产数据下局部 hips 恒为 0
    → 「root ≡ 髋部在地面上的投影」**恒成立**（第四十九轮 **AV1** 的前提）。
    """
    figure = {name: tuple(point) for name, point in PROJECT_FIGURE.items()}
    figure["l_hip"] = (0.10, 0.02, 0.0)
    figure["r_hip"] = (-0.10, -0.02, 0.0)
    return figure


def test_the_production_sample_makes_a_re_injection_a_no_op() -> None:
    """**AV1（许可型）**：**生产口径**（局部 hips ≡ 0）→ 回灌偏移 **恰为 0**、且**幂等**。

    ⚠️ **这是 AV1 的诚实登记**：回灌禁令的失败模式**在生产数据下不成立**
    → 禁令的真正理由是「`root` 的语义被误用」，**不是**「生产数据下必然偏移」。

    **若把「局部 hips ≡ 0」这个前提破坏掉**（或把断言去掉），这条立刻变红。
    """
    frame = _frame(_production_figure())
    local_hips = frame.position_of("hips")
    assert local_hips is not None
    assert local_hips == pytest.approx((0.0, 0.0, 0.0))

    world = to_world(frame, root=_ROOT, hip_height=_HIP_HEIGHT, scale=_SCALE)

    read_back = root_from_hips(world)
    assert read_back == pytest.approx(_ROOT)

    world2 = to_world(frame, root=read_back, hip_height=_HIP_HEIGHT, scale=_SCALE)
    read_back2 = root_from_hips(world2)
    assert read_back2 == pytest.approx(read_back)

    # 前提断言（**代码级**）：生产口径 → **通过**
    assert_root_projection(_ROOT, world)


def test_the_degenerate_sample_makes_a_re_injection_shift_by_a_centimetre() -> None:
    """**AV1（拒绝型）**：**非退化**样本（局部 hips ≠ 0）→ 回灌偏移 **cm 级**、**不幂等**；
    前提断言**红**。

    ⚠️ 偏移 = `scale × 局部 hips 偏移`（**与样本有关**，不是固定数字）。

    **若把前提断言去掉**（或把容差放得太大），这条立刻变红。
    """
    frame = _frame()
    local_hips = frame.position_of("hips")
    assert local_hips is not None
    assert local_hips != pytest.approx((0.0, 0.0, 0.0))

    world = to_world(frame, root=_ROOT, hip_height=_HIP_HEIGHT, scale=_SCALE)

    read_back = root_from_hips(world)
    offset = (read_back[0] - _ROOT[0], read_back[2] - _ROOT[2])
    assert offset == pytest.approx((local_hips[0] * _SCALE, local_hips[2] * _SCALE))
    assert 0.001 < math.hypot(offset[0], offset[1]) < 0.05

    world2 = to_world(frame, root=read_back, hip_height=_HIP_HEIGHT, scale=_SCALE)
    read_back2 = root_from_hips(world2)
    assert read_back2 != pytest.approx(read_back)

    # 前提断言（**代码级**）：非退化 → **红**
    with pytest.raises(FormationError):
        assert_root_projection(_ROOT, world)


def test_the_root_projection_check_rejects_a_root_that_is_not_on_the_ground() -> None:
    """**root.y 必须为 0**（root 是**地面上的走位锚点**）。

    **若把 `root.y` 的检查去掉**，这条立刻变红。
    """
    frame = _frame(_production_figure())
    world = to_world(frame, root=_ROOT, hip_height=_HIP_HEIGHT, scale=_SCALE)

    problem = check_root_projection((_ROOT[0], 0.5, _ROOT[2]), world)
    assert problem is not None
    assert "root.y" in problem

    with pytest.raises(FormationError):
        assert_root_projection((_ROOT[0], 0.5, _ROOT[2]), world)


def test_the_root_projection_check_rejects_a_frame_without_hips() -> None:
    """**`hips` 缺失 → 无法核对前提 → 报错**（**不许**当成「核对通过」）。

    **若把 `hips` 缺失当成「跳过」**，这条立刻变红。
    """
    frame = _frame(_production_figure())
    world = to_world(frame, root=_ROOT, hip_height=_HIP_HEIGHT, scale=_SCALE)
    broken = list(world)
    broken[0] = None

    problem = check_root_projection(_ROOT, tuple(broken))
    assert problem is not None
    assert "hips" in problem

    with pytest.raises(FormationError):
        assert_root_projection(_ROOT, tuple(broken))


def test_the_root_projection_check_rejects_a_frame_with_the_wrong_joint_count() -> None:
    """**关节数不对 → 报错**（不是「凑合着看第一个」）。

    **若把关节数检查去掉**，这条立刻变红。
    """
    frame = _frame(_production_figure())
    world = to_world(frame, root=_ROOT, hip_height=_HIP_HEIGHT, scale=_SCALE)

    problem = check_root_projection(_ROOT, tuple(world)[:-1])
    assert problem is not None
    assert "关节数" in problem


def test_the_projection_tolerance_is_tight_enough_to_catch_a_millimetre() -> None:
    """**容差不许放大到「cm 级」**（否则非退化样本会被放过）。

    ⚠️ 容差守的是**前提**，不是「走位允许有误差」。

    **若把容差改成 1 cm**，这条立刻变红。
    """
    assert ROOT_PROJECTION_TOLERANCE_M < 0.001

    frame = _frame()
    world = to_world(frame, root=_ROOT, hip_height=_HIP_HEIGHT, scale=_SCALE)
    problem = check_root_projection(_ROOT, world)
    assert problem is not None
