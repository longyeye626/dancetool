"""**缺帧沿用**（真实素材实测 · 2027-01-02）—— 没检出人的帧不许让整份素材作废。

⚠️ **为什么有这一组**：真实舞蹈视频**必然**有检测丢帧（片头没有人 / 遮挡 / 运动模糊）
→ 原先的口径是「缺 `hips` 的帧 → 整份素材作废」→ **任何真实视频都做不出包**。
→ 现在：缺帧沿用**相邻有效帧**的姿态，但**置信度写 0**（数据自身标记「非新鲜读数」）。

**反例**：把「置信度写 0」去掉 → 缺帧会被当成**正常帧**（渲染端照常画）→ 本组变红。
"""

from __future__ import annotations

import pytest

from pipeline.joints import JOINT_NAMES, JointFrame, JointReading, hold_missing_frames


def _frame(*, valid: bool, confidence: float = 0.9, x: float = 1.0) -> JointFrame:
    """造一帧：**valid = True** 时每个关节都有坐标与置信度；否则**整帧缺失**。"""
    return JointFrame(
        joints=tuple(
            JointReading(
                position=(x, 0.0, 0.0) if valid else None,
                confidence=confidence if valid else None,
                visibility=None,
                presence=None,
            )
            for _ in JOINT_NAMES
        )
    )


def test_a_missing_frame_in_the_middle_holds_the_previous_pose() -> None:
    """中间的缺帧 → 沿用**上一**个有效帧的坐标。"""
    frames = [_frame(valid=True, x=1.0), _frame(valid=False), _frame(valid=True, x=3.0)]

    held_frames, held = hold_missing_frames(frames)

    assert held == (1,)
    assert held_frames[1].position_of("hips") == pytest.approx((1.0, 0.0, 0.0))
    assert held_frames[2].position_of("hips") == pytest.approx((3.0, 0.0, 0.0))


def test_the_held_frame_is_marked_as_not_fresh_by_its_confidence() -> None:
    """沿用帧的**置信度写 0** → 数据自身标着「不是新鲜读数」。

    ⚠️ **反例**：把 `confidence=0.0` 改回原值 → 缺帧被当成**正常帧** → 本条立刻变红。
    """
    frames = [_frame(valid=True, confidence=0.95), _frame(valid=False)]

    held_frames, _ = hold_missing_frames(frames)

    assert held_frames[1].confidence_of("hips") == pytest.approx(0.0)
    assert held_frames[0].confidence_of("hips") == pytest.approx(0.95)


def test_the_leading_missing_frames_hold_the_next_valid_frame() -> None:
    """**开头**的缺帧（还没有上一帧）→ 沿用**下一个**有效帧。"""
    frames = [_frame(valid=False), _frame(valid=False), _frame(valid=True, x=2.0)]

    held_frames, held = hold_missing_frames(frames)

    assert held == (0, 1)
    assert held_frames[0].position_of("hips") == pytest.approx((2.0, 0.0, 0.0))
    assert held_frames[1].position_of("hips") == pytest.approx((2.0, 0.0, 0.0))


def test_the_frames_with_readings_are_left_untouched() -> None:
    """有读数的帧**原样保留**（含它自己的置信度）。"""
    frames = [_frame(valid=True, confidence=0.8), _frame(valid=True, confidence=0.6)]

    held_frames, held = hold_missing_frames(frames)

    assert held == ()
    assert held_frames[0] is frames[0]
    assert held_frames[1] is frames[1]
    assert held_frames[1].confidence_of("hips") == pytest.approx(0.6)


def test_a_segment_without_any_pose_is_not_invented() -> None:
    """**整段都没有有效帧** → **原样返回**（**不编数据**）。

    ⚠️ **反例**：整段没人时若**编**一帧出来 → 上层拿到的是**假姿态** → 无从发现。
    """
    frames = [_frame(valid=False), _frame(valid=False)]

    held_frames, held = hold_missing_frames(frames)

    assert held == ()
    assert all(
        reading.position is None for frame in held_frames for reading in frame.joints
    )


def test_a_partially_missing_frame_keeps_its_missing_joints() -> None:
    """**部分**关节缺失的帧**不算**「没检出人」→ 不沿用（缺失仍然是缺失）。

    ⚠️ **不许拿 0 冒充**（`AGENTS.md` §9）：部分缺失的关节必须**继续是 `None`**。
    """
    frame = _frame(valid=True, x=1.0)
    joints = list(frame.joints)
    joints[8] = JointReading(position=None, confidence=None, visibility=None, presence=None)
    partial = JointFrame(joints=tuple(joints))

    held_frames, held = hold_missing_frames([partial])

    assert held == ()
    assert held_frames[0].joints[8].position is None
    assert held_frames[0].joints[0].position is not None