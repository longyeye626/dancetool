"""**合成素材**（阶段 ② · T13 的单测用）—— 假人偶 landmark + 合成视频。

与同目录的 `synthetic_audio.py`（T12 的合成 click 轨）同一路数：**单测不依赖真模型、
不联网、不依赖真 ffmpeg**。

**为什么测试侧要留一份「自己的」MP 索引表**（`MP_INDEX_BY_JOINT`）：

生产代码里那张表（`pipeline.joints.DIRECT_MP_INDICES`）是**唯一真相源**；
但如果测试**也从生产表里**取索引来**造输入**，那么「把生产表的 11 / 12 对调」这个变异
会**同时改坏输入构造** → 输出照样对得上 → **变异存活**（恒真断言的典型形态）。
→ 测试侧**故意**保留一份独立拷贝（照 `实施方案.md` §5.5.1 的映射表手写），
输入与期望各由它决定 → 改坏生产表**必红**。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Final

import numpy as np
from pipeline.joints import MP_LANDMARK_COUNT, MpLandmark

__all__ = [
    "EXPECTED_PROJECT_POSITIONS",
    "MP_INDEX_BY_JOINT",
    "PROJECT_FIGURE",
    "expected_project_positions",
    "mp_landmarks_from_project",
    "project_to_mp",
    "rotate_project",
    "write_synthetic_video",
]

#: 测试侧**独立**的 MP 索引表（理由见模块 docstring；照方案 §5.5.1 手写）。
MP_INDEX_BY_JOINT: Final[Mapping[str, int]] = MappingProxyType(
    {
        "head": 0,
        "l_shoulder": 11,
        "r_shoulder": 12,
        "l_elbow": 13,
        "r_elbow": 14,
        "l_wrist": 15,
        "r_wrist": 16,
        "l_hip": 23,
        "r_hip": 24,
        "l_knee": 25,
        "r_knee": 26,
        "l_ankle": 27,
        "r_ankle": 28,
        "l_toe": 31,
        "r_toe": 32,
    }
)

#: 假人偶的**项目坐标**（米）——「面朝相机、抬起右手」的站立姿态。
#:
#: 参考姿态取自 `packages/material/fixtures/README.md` §4.1（左手在 **+X** 侧、
#: 右手在 **−X** 侧）；本表在此基础上**抬高右手**、并把各关节的三个分量都取成
#: **互不相同**的值 → 任何一个轴的符号写反、任何一个索引对调都会被抓出来。
PROJECT_FIGURE: Final[Mapping[str, tuple[float, float, float]]] = MappingProxyType(
    {
        "head": (0.00, 0.62, 0.03),
        "l_shoulder": (0.18, 0.45, 0.00),
        "r_shoulder": (-0.18, 0.45, 0.00),
        "l_elbow": (0.22, 0.20, 0.05),
        "r_elbow": (-0.20, 0.25, 0.04),
        "l_wrist": (0.26, -0.10, 0.08),
        "r_wrist": (-0.24, 0.70, 0.06),
        "l_hip": (0.10, -0.02, 0.00),
        "r_hip": (-0.09, -0.03, -0.01),
        "l_knee": (0.11, -0.47, -0.02),
        "r_knee": (-0.10, -0.45, -0.03),
        "l_ankle": (0.12, -0.88, 0.00),
        "r_ankle": (-0.11, -0.87, -0.01),
        "l_toe": (0.12, -0.97, 0.12),
        "r_toe": (-0.11, -0.96, 0.10),
    }
)

#: 19 个关节的**期望项目坐标**（**手算**的期望值，不复用生产代码的公式）。
#:
#: 派生关节按方案 §5.5.1 的映射表手算：
#: ```text
#: hips  = midpoint(l_hip, r_hip) = ((0.10-0.09)/2, (-0.02-0.03)/2, (0.00-0.01)/2)
#: chest = midpoint(l_shoulder, r_shoulder) = (0.0, 0.45, 0.0)
#: spine = 0.5 * (hips + chest)
#: neck  = chest + 0.35 * (head - chest)
#: ```
EXPECTED_PROJECT_POSITIONS: Final[Mapping[str, tuple[float, float, float]]] = MappingProxyType(
    {
        "hips": (0.005, -0.025, -0.005),
        "spine": (0.0025, 0.2125, -0.0025),
        "chest": (0.0, 0.45, 0.0),
        "neck": (0.0, 0.5095, 0.0105),
        "head": (0.00, 0.62, 0.03),
        "l_shoulder": (0.18, 0.45, 0.00),
        "r_shoulder": (-0.18, 0.45, 0.00),
        "l_elbow": (0.22, 0.20, 0.05),
        "r_elbow": (-0.20, 0.25, 0.04),
        "l_wrist": (0.26, -0.10, 0.08),
        "r_wrist": (-0.24, 0.70, 0.06),
        "l_hip": (0.10, -0.02, 0.00),
        "r_hip": (-0.09, -0.03, -0.01),
        "l_knee": (0.11, -0.47, -0.02),
        "r_knee": (-0.10, -0.45, -0.03),
        "l_ankle": (0.12, -0.88, 0.00),
        "r_ankle": (-0.11, -0.87, -0.01),
        "l_toe": (0.12, -0.97, 0.12),
        "r_toe": (-0.11, -0.96, 0.10),
    }
)


def project_to_mp(point: tuple[float, float, float]) -> tuple[float, float, float]:
    """项目坐标 → **MP 原始坐标**（轴映射的**逆变换**，在测试侧独立写死）。

    规则（方案 §5.5.1 的第 1 ~ 3 步）：`x = mp.x`、`y = −mp.y`、`z = −mp.z`。

    :param point: 项目坐标（米）
    :returns: MP 原始坐标（米）
    """
    return (point[0], -point[1], -point[2])


def mp_landmarks_from_project(
    figure: Mapping[str, tuple[float, float, float]] | None = None,
    *,
    visibility: float = 0.95,
    presence: float = 0.9,
) -> tuple[MpLandmark, ...]:
    """按**项目坐标**的假人偶造出 **33 个 MP landmark**。

    :param figure: 项目坐标表（默认 = `PROJECT_FIGURE`）
    :param visibility: 可见度（写给每个 landmark）
    :param presence: 存在度（写给每个 landmark）
    :returns: 33 个 MP landmark（MP 编号顺序）
    """
    source = PROJECT_FIGURE if figure is None else figure
    slots: list[tuple[float, float, float] | None] = [None] * MP_LANDMARK_COUNT
    for name, index in MP_INDEX_BY_JOINT.items():
        slots[index] = project_to_mp(source[name])
    filler = project_to_mp((0.0, 0.0, 0.0))
    return tuple(
        MpLandmark(
            x=point[0] if point is not None else filler[0],
            y=point[1] if point is not None else filler[1],
            z=point[2] if point is not None else filler[2],
            visibility=visibility,
            presence=presence,
        )
        for point in slots
    )


def rotate_project(point: tuple[float, float, float], angle: float) -> tuple[float, float, float]:
    """把一个**项目坐标**的点绕竖直轴转 `angle` 弧度（俯视逆时针为正）。

    :param point: 原坐标（米）
    :param angle: 角度（弧度）
    :returns: 旋转后的坐标（米）
    """
    cos_a = float(np.cos(angle))
    sin_a = float(np.sin(angle))
    x, y, z = point
    return (x * cos_a + z * sin_a, y, -x * sin_a + z * cos_a)


def expected_project_positions() -> dict[str, tuple[float, float, float]]:
    """期望的 19 个项目坐标（**副本**，避免调用方改到常量）。

    :returns: 关节名 → 坐标
    """
    return dict(EXPECTED_PROJECT_POSITIONS)


def write_synthetic_video(
    path: Path, *, frames: int = 5, fps: int = 30, width: int = 64, height: int = 64
) -> Path:
    """用 **PyAV** 造一段合成视频（**不依赖真 ffmpeg 可执行文件**）。

    :param path: 输出路径
    :param frames: 帧数
    :param fps: 帧率
    :param width: 宽（像素）
    :param height: 高（像素）
    :returns: 输出路径
    :raises RuntimeError: 本机的 PyAV **一个可用编码器都没有**时
    """
    import av

    last_error: Exception | None = None
    for codec in ("libx264", "mpeg4"):
        try:
            container = av.open(str(path), "w")
        except av.FFmpegError as exc:
            last_error = exc
            continue
        with container:
            stream = container.add_stream(codec, rate=fps)
            stream.width = width
            stream.height = height
            stream.pix_fmt = "yuv420p"
            for index in range(frames):
                array = np.full((height, width, 3), (index * 20) % 256, dtype=np.uint8)
                frame = av.VideoFrame.from_ndarray(array, format="rgb24")
                for packet in stream.encode(frame):
                    container.mux(packet)
            for packet in stream.encode():
                container.mux(packet)
        return path
    raise RuntimeError(f"合成视频写不出来（没有可用编码器）：{last_error}")
