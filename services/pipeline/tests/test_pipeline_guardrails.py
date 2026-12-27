"""**管线端到端守门断言**（阶段 ② · **T18-B1** · `实施方案.md` §5.5.1 的 ① ~ ⑧）。

**一条断言一个测试名**（便于审计逐条核）。每条都从「**关节读数**」出发，
一路跑到「**组好的包**」（`assemble.assemble_package` → 落盘 → **读回字节**），
再在**产物**上断言 —— 不是在中间变量上断言。

⚠️ **判据逐条照抄规格**（`实施方案.md` §5.5.1 的「必须有的单元测试」）：

| 断言 | 判据（规格原文） |
|---|---|
| ① | 接地：每一帧最低脚 world y ≥ −ε（ε = 1e-3 m），且**至少有一帧** ≈ 0 |
| ② | 高度：已知身高 **1.70 m** 的合成人偶 → 输出身高 ≈ 1.70 m（**±1%**） |
| ③ | 左右：MP 索引构造的「面朝相机抬右手」假人偶 → `r_wrist.x < 0`、`l_wrist.x > 0`、`facing ≈ 0` |
| ④ | 舞台对齐：`stage_rotation = π` → **两个方向都断言**（facing **与**身体方向） |
| ⑤ | 8 点方位：1 点 / 7 点 / 5 点 / 边界归属（+22.5° → 1 点、−22.5° → 2 点） |
| ⑥ | 镜像守门：**分三条**（⑥-a 画面左右 / ⑥-b 真实视频叠加 / ⑥-c 俯视队形图） |
| ⑦ | scale 整段常量：整段只有一个 `scale`；身体尺寸不随帧抖动；`\\|scale − 1.7 / P95\\| < 1e-6` |
| ⑧ | 不变式：未被覆盖的帧 `facing` 必须 == `cross(l−r, up)`；被覆盖的区间跳过 |

⚠️ **合成人偶按 MP landmark 索引构造**（审计 **E12**）：输入是 **MP 的 `worldLandmarks`**
（原点髋部、+Y 向下、+Z 远离相机、+X 图像右）→ 断言写在**转换后**。
若直接按项目坐标造输入，断言就失去意义（它守的是「**映射没搞反**」）。
⚠️ **测试侧保留一份独立的 MP 索引表**（照 §5.5.1 的映射表手写）→ 生产表被改坏必红。
⚠️ 本文件**不依赖 MediaPipe、不联网**（用**合成**关节序列）。
"""

from __future__ import annotations

import json
import math
import struct
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Final

import pytest
from pipeline.assemble import FULL_STRIDE, FullFrame, MemberSpec, PackageSpec, assemble_package
from pipeline.beats import BeatGrid
from pipeline.facing import (
    FacingOverride,
    FacingTrack,
    check_facing_invariant,
    facing_to_points,
    geometric_facing,
    normalize_facing,
    resolve_facing,
)
from pipeline.formation import RootSample
from pipeline.joints import JOINT_NAMES, JointFrame, MpLandmark, map_frame
from pipeline.stage_rotation import apply_stage_rotation
from pipeline.store import Workspace
from pipeline.transform import (
    HEAD_TOP_COMPENSATION_M,
    TARGET_HEIGHT_M,
    compute_hip_height,
    compute_scale,
    estimate_frame_height,
    percentile_nearest_rank,
    to_world,
)
from probes.probe_args import CAMERA_POSE_PROBE_ARGS, run_probe

#: 仓库根（共享层源码在它下面）。
ROOT: Path = Path(__file__).resolve().parents[3]

#: 帧率（合成段统一用它 → 秒值可手算）。
FPS: Final[int] = 30

#: 段长（**≥ 20** → 走 P95 而不是降级成 median；见 `transform.MIN_SCALE_SAMPLES`）。
FRAME_COUNT: Final[int] = 30

#: 素材 id（**格式**由 schema 的 `id` 约束）。
MATERIAL_ID: Final[str] = "guard_song__music_show__edit01"

#: **测试侧独立**的 MP landmark 索引表（照 `实施方案.md` §5.5.1 的映射表手写）。
#:
#: ⚠️ **为什么不用生产表**：若测试也从 `pipeline.joints.DIRECT_MP_INDICES` 取索引来造输入
#: → 「把生产表的 11 / 12 对调」这个变异会**同时改坏输入构造** → 输出照样对得上
#: → **变异存活**（恒真断言的典型形态）。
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

#: **髋部中点**在设计坐标里的位置（米；设计坐标 = 地面 y = 0、+Z 朝向镜头）。
HIP_HEIGHT_M: Final[float] = 0.95

#: **合成人偶**的设计坐标（**项目坐标** = 地面 y = 0、+Z 朝向镜头、+X = 图像右）。
#:
#: ⚠️ **真值**：鼻尖 y = **1.55**、最低脚（脚趾）y = **0.00**
#: → 「(鼻尖 + 0.15 头顶补偿) − 最低脚」= **1.70 m** → **已知身高 1.70 m 的合成人偶**。
#: ⚠️ **髋中点 = (0, 0.95, 0)** → 转换后的**局部 hips ≡ (0, 0, 0)**
#: （MediaPipe `worldLandmarks` 的原点就是髋部中点 → 生产口径）。
#: ⚠️ **各关节的三个分量都取成互不相同** → 任何一个轴的符号写反都会被抓出来。
DESIGN_BY_MP_INDEX: Final[Mapping[int, tuple[float, float, float]]] = MappingProxyType(
    {
        0: (0.00, 1.55, 0.03),  # 鼻尖（head）
        11: (0.18, 1.35, 0.00),  # 解剖学**左**肩
        12: (-0.18, 1.35, 0.00),  # 解剖学**右**肩
        13: (0.22, 1.05, 0.05),  # 左肘
        14: (-0.20, 1.12, 0.04),  # 右肘
        15: (0.26, 0.80, 0.08),  # 解剖学**左**手腕
        16: (-0.24, 1.25, 0.06),  # 解剖学**右**手腕（**抬起**）
        23: (0.09, 0.95, 0.01),  # 左髋
        24: (-0.09, 0.95, -0.01),  # 右髋
        25: (0.11, 0.50, -0.02),  # 左膝
        26: (-0.10, 0.52, -0.03),  # 右膝
        27: (0.12, 0.09, 0.00),  # 左踝
        28: (-0.11, 0.10, -0.01),  # 右踝
        31: (0.12, 0.00, 0.12),  # 左脚趾（**着地**）
        32: (-0.11, 0.02, 0.10),  # 右脚趾
    }
)

#: **真值**：设计里「(鼻尖 + 0.15) − 最低脚」= 1.70 m。
TRUE_HEIGHT_M: Final[float] = 1.70

#: 接地断言的容差（米）—— 规格写死 `ε = 1e-3 m`。
GROUND_EPS_M: Final[float] = 1e-3

#: 高度断言的容差（**±1%**，审计 E1 收紧后的口径）。
HEIGHT_TOLERANCE_RATIO: Final[float] = 0.01


#: **髋部**的两个 MP 索引（起伏时**它们不动** —— MP 的原点就是髋部中点）。
_HIP_MP_INDICES: Final[tuple[int, ...]] = (23, 24)


def _mp_landmarks(
    overrides: Mapping[int, tuple[float, float, float]] | None = None,
    *,
    body_offset_y: float = 0.0,
) -> tuple[MpLandmark, ...]:
    """按 **MP landmark 索引**造出 33 个 MP landmark（**`worldLandmarks` 口径**）。

    **轴映射（§5.5.1 的第 1 ~ 3 步的逆变换）**：MP 原点 = 髋部中点、
    **+Y 向下**、**+Z 远离相机**、**+X 图像右** →
    `mp = (design_x, HIP_Y − design_y, −design_z)`。

    :param overrides: MP 索引 → 设计坐标 的覆盖
    :returns: 33 个 MP landmark（MP 编号顺序）
    """
    source = overrides or {}
    slots: list[tuple[float, float, float] | None] = [None] * 33
    for index in MP_INDEX_BY_JOINT.values():
        design = source.get(index, DESIGN_BY_MP_INDEX[index])
        # ⚠️ **起伏只动「非髋部」的关节**：MP 的原点**就是髋部中点** →
        # 髋部必须留在原点；起伏体现在**脚 / 头**相对髋部的位置上。
        offset = 0.0 if index in _HIP_MP_INDICES else body_offset_y
        slots[index] = (design[0], HIP_HEIGHT_M - (design[1] + offset), -design[2])
    filler = (0.0, 0.0, 0.0)
    return tuple(
        MpLandmark(
            x=point[0] if point is not None else filler[0],
            y=point[1] if point is not None else filler[1],
            z=point[2] if point is not None else filler[2],
            visibility=0.95,
            presence=0.9,
        )
        for point in slots
    )


def _rotated_design(angle: float) -> dict[int, tuple[float, float, float]]:
    """把设计坐标绕竖直轴旋 `angle`（俯视逆时针为正）。

    :param angle: 角度（弧度）
    :returns: 新的「MP 索引 → 设计坐标」表
    """
    cos_a = math.cos(angle)
    sin_a = math.sin(angle)
    rotated: dict[int, tuple[float, float, float]] = {}
    for index, (x, y, z) in DESIGN_BY_MP_INDEX.items():
        rotated[index] = (x * cos_a + z * sin_a, y, -x * sin_a + z * cos_a)
    return rotated


def _frames(
    *,
    count: int = FRAME_COUNT,
    overrides: Mapping[int, tuple[float, float, float]] | None = None,
    nose_heights: Sequence[float] | None = None,
    body_offsets: Sequence[float] | None = None,
) -> tuple[JointFrame, ...]:
    """造一整段「关节读数」（**逐帧走 T13 的映射链路**）。

    :param count: 帧数
    :param overrides: MP 索引 → 设计坐标 的覆盖（整段共用）
    :param nose_heights: 逐帧的鼻尖设计高度（**逐帧不同**时用它）
    :param body_offsets: 逐帧的**身体起伏**（米；**除髋部外**整体上下平移）
    :returns: 逐帧的关节读数
    """
    frames: list[JointFrame] = []
    for index in range(count):
        frame_overrides = dict(overrides or {})
        if nose_heights is not None:
            height = nose_heights[index % len(nose_heights)]
            frame_overrides[0] = (DESIGN_BY_MP_INDEX[0][0], height, DESIGN_BY_MP_INDEX[0][2])
        offset = 0.0 if body_offsets is None else body_offsets[index % len(body_offsets)]
        frames.append(map_frame(_mp_landmarks(frame_overrides, body_offset_y=offset)))
    return tuple(frames)


@dataclass(frozen=True, slots=True)
class Segment:
    """**跑完一整条管线**的一段素材（中间量 + 产物目录）。

    :param frames: 逐帧的关节读数（**局部坐标**）
    :param scale: 整段常量缩放系数
    :param hip_heights: 逐帧髋高（米）
    :param world_frames: 逐帧的世界坐标关节
    :param facings: 逐帧朝向（**弧度**）
    :param material_dir: 组好的素材包目录
    """

    frames: tuple[JointFrame, ...]
    scale: float
    hip_heights: tuple[float, ...]
    world_frames: tuple[tuple[tuple[float, float, float] | None, ...], ...]
    facings: tuple[float | None, ...]
    material_dir: Path


def _beat_grid() -> BeatGrid:
    """造一个**最小**的节拍网格（组包必填）。

    :returns: 节拍网格
    """
    beats = tuple(index / 2.0 for index in range(8))
    return BeatGrid(
        bpm=120.0,
        offset=0.0,
        beats=beats,
        downbeats=(0.0, 2.0, 4.0, 6.0),
        eight_counts=(),
    )


def _run_pipeline(
    frames: Sequence[JointFrame],
    *,
    tmp_path: Path,
    stage_rotation: float = 0.0,
) -> Segment:
    """把一整段关节读数**跑完管线**（归一化 → 接地 → 世界化 → 朝向 → 舞台对齐 → 组包）。

    :param frames: 逐帧的关节读数
    :param tmp_path: 临时目录（产物落在这里）
    :param stage_rotation: 舞台对齐角（**弧度**）
    :returns: 一段素材
    """
    scale_result = compute_scale(frames)
    hip_result = compute_hip_height(frames, scale=scale_result.scale)
    world_frames = tuple(
        to_world(frame, root=(0.0, 0.0, 0.0), hip_height=hip, scale=scale_result.scale)
        for frame, hip in zip(frames, hip_result.heights, strict=True)
    )
    track = resolve_facing(frames, member_id="center", fps=FPS)
    facings = tuple(track.facings)
    facing_roots = tuple(RootSample(x=0.0, z=0.0, facing=facing) for facing in facings)
    aligned = apply_stage_rotation(
        world_frames=world_frames,
        roots=tuple((0.0, 0.0, 0.0) for _ in frames),
        facings=facings,
        radians=stage_rotation,
    )
    member = MemberSpec(
        member_id="center",
        kind="full",
        start_index=0,
        roots=facing_roots,
        frames=tuple(
            FullFrame(
                joints=frame,
                confidences=tuple(0.9 for _ in range(19)),
                facing=facing,
            )
            for frame, facing in zip(aligned.world_frames, aligned.facings, strict=True)
        ),
        name="主体",
        role="center",
    )
    spec = PackageSpec(
        material_id=MATERIAL_ID,
        song={"title": "Guard", "version_type": "music_show"},
        source={
            "kind": "editorial",
            "url": "https://example.com/source/guard",
            "license": "permission_granted",
        },
        beats_grid=_beat_grid(),
        fps=FPS,
        frame_count=len(frames),
        members=(member,),
        stage_rotation=stage_rotation,
    )
    workspace = Workspace(root=tmp_path)
    result = assemble_package(spec, workspace=workspace)
    return Segment(
        frames=tuple(frames),
        scale=scale_result.scale,
        hip_heights=hip_result.heights,
        world_frames=aligned.world_frames,
        facings=aligned.facings,
        material_dir=result.material_dir,
    )


def _packed_joint(
    segment: Segment, frame_index: int, joint_name: str
) -> tuple[float, float, float]:
    """从**组好的包的 `.bin`** 里读出一个关节的世界坐标（**读回字节**）。

    :param segment: 跑完管线的一段素材
    :param frame_index: 帧号
    :param joint_name: 关节名
    :returns: 世界坐标（米）
    """
    joint_index = JOINT_NAMES.index(joint_name)
    payload = (segment.material_dir / "motion" / "center.bin").read_bytes()
    # ⚠️ **字节偏移**：stride 与关节偏移的单位都是 **float**（4 字节）→ 要乘 4。
    offset = (frame_index * FULL_STRIDE + joint_index * 3) * 4
    values = struct.unpack_from("<3f", payload, offset)
    return (values[0], values[1], values[2])


def _foot_world_y(segment: Segment, frame_index: int) -> float:
    """某帧的**最低脚**的世界 y（米）。

    :param segment: 跑完管线的一段素材
    :param frame_index: 帧号
    :returns: 最低脚的世界 y（米）
    """
    values = [
        _packed_joint(segment, frame_index, name)[1]
        for name in ("l_ankle", "r_ankle", "l_toe", "r_toe")
    ]
    return min(values)


def _body_forward(segment: Segment, frame_index: int) -> tuple[float, float, float]:
    """某帧的**身体正前方**（`normalize(cross(l_shoulder − r_shoulder, up))`）。

    :param segment: 跑完管线的一段素材
    :param frame_index: 帧号
    :returns: 单位向量
    """
    left = _packed_joint(segment, frame_index, "l_shoulder")
    right = _packed_joint(segment, frame_index, "r_shoulder")
    delta_x = left[0] - right[0]
    delta_z = left[2] - right[2]
    length = math.hypot(delta_x, delta_z)
    assert length > 0
    return (-delta_z / length, 0.0, delta_x / length)


# ------------------------------------------------- ① 接地


def test_guardrail_1_every_frame_is_grounded_and_some_frame_touches_the_ground(
    tmp_path: Path,
) -> None:
    """**① 接地**：每一帧最低脚的 world y **≥ −ε**（ε = 1e-3 m），且**至少有一帧** ≈ 0。

    ⚠️ **在组好的包的字节上断言**（不是中间变量）→ 端到端。
    ⚠️ 这条同时守住「脚着地假设」与「髋高推导」—— 一旦有人把 `hip_height` 写回常量，
    这条立刻红。

    **若把 `hip_height` 写成常量**（或漏乘 `scale`），这条立刻变红。
    """
    # ⚠️ **夹具故意让髋高逐帧不同**（身体起伏）：否则「把 hip_height 写成常量」
    # 在本夹具上是**恒等变换** → 那个变异会**存活但无效** → 守门就没牙。
    segment = _run_pipeline(
        _frames(body_offsets=(0.0, 0.04, -0.02)),
        tmp_path=tmp_path,
    )

    lowest_values = [_foot_world_y(segment, index) for index in range(len(segment.frames))]
    for frame_index, lowest in enumerate(lowest_values):
        assert lowest >= -GROUND_EPS_M, f"第 {frame_index} 帧的最低脚陷到 {lowest} m"

    assert any(abs(value) <= GROUND_EPS_M for value in lowest_values), (
        "没有任何一帧的最低脚落在地面上 → 「脚着地假设」没成立"
    )


# ------------------------------------------------- ② 高度


def test_guardrail_2_the_output_height_matches_the_known_1_70_m_puppet(
    tmp_path: Path,
) -> None:
    """**② 高度**：合成人偶的**真值** 1.70 m → 输出「(head y + 0.15) − (最低脚 y)」≈ 1.70 m。

    ⚠️ **必须用独立真值**（审计 **D3**）：上一版这条断言是**恒真断言**
    （scale 就是拿这个差算出来的 → 定义上必然成立 → 永远不会红）。
    → 本条用**两条**独立断言：

    1. **规格的公式**：输出「(head 关节 y + 0.15 头顶补偿) − (最低脚 y)」≈ **1.70 m**（±1%）；
    2. **独立的设计真值**：合成人偶的**设计**里鼻尖在 **1.55 m**、脚趾在 **0.00 m**
       → 归一化后**世界坐标**里鼻尖也必须 ≈ **1.55 m**、脚趾 ≈ **0.00 m**
       → 这两条**不依赖**「输出身高 = h_t × scale」这个定义 → 估高口径一旦偏了就红。

    **若把头顶补偿 0.15 去掉**（或估高换成踝高口径），这条立刻变红。
    """
    segment = _run_pipeline(_frames(), tmp_path=tmp_path)

    for frame_index in range(len(segment.frames)):
        head_y = _packed_joint(segment, frame_index, "head")[1]
        lowest = _foot_world_y(segment, frame_index)
        measured = (head_y + HEAD_TOP_COMPENSATION_M) - lowest
        assert measured == pytest.approx(TRUE_HEIGHT_M, rel=HEIGHT_TOLERANCE_RATIO), (
            f"第 {frame_index} 帧的输出身高是 {measured} m（真值 {TRUE_HEIGHT_M} m）"
        )

    head_y = _packed_joint(segment, 0, "head")[1]
    toe_y = _packed_joint(segment, 0, "l_toe")[1]
    assert head_y == pytest.approx(1.55, rel=HEIGHT_TOLERANCE_RATIO)
    assert toe_y == pytest.approx(0.0, abs=GROUND_EPS_M)


# ------------------------------------------------- ③ 左右


def test_guardrail_3_the_left_and_right_semantics_survive_the_conversion(
    tmp_path: Path,
) -> None:
    """**③ 左右**：MP 索引构造的「面朝相机抬右手」假人偶 → `r_wrist.x < 0`、`l_wrist.x > 0`。

    ⚠️ **输入是 MP 的 `worldLandmarks`**（审计 **E12**）：11 = 解剖学左肩、12 = 右肩、0 = 鼻尖；
    MP 原点 = 髋部中点、+Y 向下、+Z 远离相机、+X 图像右。
    ⚠️ **断言写在转换后**（本项目坐标）。
    ⚠️ 在**组好的包的字节**上断言 → 端到端（映射搞反 → 直接红）。

    **若把 MP 的 11 / 12 对调**（或把 x 翻转），这条立刻变红。
    """
    segment = _run_pipeline(_frames(), tmp_path=tmp_path)

    r_wrist = _packed_joint(segment, 0, "r_wrist")
    l_wrist = _packed_joint(segment, 0, "l_wrist")
    assert r_wrist[0] < 0, f"解剖学右手腕的 x 应该是负的：{r_wrist}"
    assert l_wrist[0] > 0, f"解剖学左手腕的 x 应该是正的：{l_wrist}"

    facing = segment.facings[0]
    assert facing is not None
    assert facing == pytest.approx(0.0, abs=1e-9), f"面朝镜头时朝向应当是 0：{facing}"


# ------------------------------------------------- ④ 舞台对齐


def test_guardrail_4_the_stage_rotation_turns_the_whole_frame(tmp_path: Path) -> None:
    """**④ 舞台对齐**：`stage_rotation = π` → **两个方向都断言**（facing **与**身体方向）。

    · 舞者**朝镜头**（材料帧 facing = 0）→ 舞台帧 facing = π（**面向 5 点**），
      且**身体**朝 **−Z**；
    · 舞者**朝观众**（材料帧 facing = π）→ 舞台帧 facing = 0（**面向 1 点**），
      且**身体**朝 **+Z**。

    ⚠️ **必须同时断言身体方向与 facing**（审计 **E2**）：只旋 root 与 facing 的实现
    → 身体留在材料帧 → **不报错**的错误正是这类。

    **若 `apply_stage_rotation` 只旋 root 与 facing**，这条立刻变红。
    """
    toward_camera = _run_pipeline(_frames(), tmp_path=tmp_path / "a", stage_rotation=math.pi)
    facing = toward_camera.facings[0]
    assert facing is not None
    assert normalize_facing(facing) == pytest.approx(math.pi, abs=1e-9)
    assert facing_to_points(normalize_facing(facing)) == "5点"
    forward = _body_forward(toward_camera, 0)
    assert forward[2] == pytest.approx(-1.0, abs=1e-6), f"身体应当朝 −Z：{forward}"

    away_design = _rotated_design(math.pi)
    away_frames = _frames(overrides=away_design)
    away = _run_pipeline(
        away_frames,
        tmp_path=tmp_path / "b",
        stage_rotation=math.pi,
    )
    # 材料帧的朝向（**舞台帧**的朝向在 `segment.facings` 里 —— 两者差一个 stage_rotation）。
    material_track = resolve_facing(away_frames, member_id="center", fps=FPS)
    material_facing = material_track.facings[0]
    assert material_facing is not None
    assert normalize_facing(material_facing) == pytest.approx(math.pi, abs=1e-9)
    stage_facing = away.facings[0]
    assert stage_facing is not None
    assert normalize_facing(stage_facing) == pytest.approx(0.0, abs=1e-9)
    assert facing_to_points(normalize_facing(stage_facing)) == "1点"
    forward = _body_forward(away, 0)
    assert forward[2] == pytest.approx(1.0, abs=1e-6), f"身体应当朝 +Z：{forward}"


# ------------------------------------------------- ⑤ 8 点方位


def test_guardrail_5_the_eight_point_direction_labels_follow_the_dancers_idiom() -> None:
    """**⑤ 8 点方位**：§4.2 的四条断言（1 点 / 7 点 / 5 点 / 边界归属）。

    ⚠️ **边界归属的两个符号各自的期望值**（审计 **E11**）：
    `+22.5° → 1 点`、`−22.5° → 2 点`。
    ⚠️ **舞者口径**（R12）：3 点 = 角色右手、7 点 = 角色左手 → 面朝 +X 是 **7 点**。

    **若把度域 + floor 换成弧度域 + round**（或在边界上取错一侧），这条立刻变红。
    """
    assert facing_to_points(0.0) == "1点"
    assert facing_to_points(math.pi / 2) == "7点"
    assert facing_to_points(math.pi) == "5点"
    assert facing_to_points(math.radians(22.5)) == "1点"
    assert facing_to_points(math.radians(-22.5)) == "2点"


# ------------------------------------------------- ⑥ 镜像守门


def test_guardrail_6a_the_anatomical_left_hand_lands_on_the_right_of_the_screen(
    tmp_path: Path,
) -> None:
    """**⑥-a（已自动化 · 数据链 + 相机约定）**：解剖学左手落在**画面右侧**（与源视频一致）。

    ⚠️ **这条是以「源视频」为参照的**：MP 的 `worldLandmarks` 口径里
    **+X = 图像右方向** → 索引 15（**解剖学左手腕**）的 MP x > 0 → 它在**源画面**的
    **右侧** → 渲染画面里也必须落在**右侧**。
    ⚠️ **三段证据**（缺一不可）：

    1. **源侧**：MP 索引 15 的 x > 0（它在源画面里就在右边）；
    2. **数据侧**：转换 + 组包后，手腕的世界 x 仍是同号（**没被镜像**）；
    3. **渲染侧**：**玩家自己的相机**（`player/camera.ts` 的 `front` 档）站在 **+Z** 一侧、
       up = +Y → 相机右手 = 世界 +X → 世界 +X 落在**画面右侧**。

    ⚠️ **像素级**的那一半由**既有门禁 ⑪**（镜像守门 ① · 假人偶版 · 常开）守 ——
    本条守的是「**数据链没被镜像** + **相机约定没被改**」这一段。
    ⚠️ **真实视频叠加**（⑥-b）与**俯视队形图叠加**（⑥-c）**本棒做不了** → 见
    `test_guardrail_6b_*` / `test_guardrail_6c_*` 的登记。

    **若把 MP 的 x 翻转**（或把相机的左右约定改掉），这条立刻变红。
    """
    landmarks = _mp_landmarks()
    mp_left_wrist_x = landmarks[MP_INDEX_BY_JOINT["l_wrist"]].x
    assert mp_left_wrist_x > 0, "源侧的解剖学左手腕不在画面右侧 → 样本本身错了"

    segment = _run_pipeline(_frames(), tmp_path=tmp_path)
    assert _packed_joint(segment, 0, "l_wrist")[0] > 0
    assert _packed_joint(segment, 0, "r_wrist")[0] < 0

    pose = _front_camera_pose()
    assert pose["position"]["z"] > pose["target"]["z"], (
        f"front 档的相机不在 +Z 一侧 → 画面左右会反过来：{pose}"
    )
    assert pose["up"] == {"x": 0.0, "y": 1.0, "z": 0.0}


def _front_camera_pose() -> dict[str, dict[str, float]]:
    """问**玩家自己的相机代码**要 `front` 档的机位（跨层探针）。

    ⚠️ **为什么问玩家而不自己算**：相机的**左右约定**是渲染侧的事实
    → 自己重算一遍 = 「用同一个式子自证」。
    → 这里直接调用 `packages/material/src/player/camera.ts` 的 `resolveCameraPose`。

    :returns: 机位（位置 / 注视点 / 上方向）
    :raises RuntimeError: node 不可用 / 探针执行失败时
    """
    # 📌 **共用入口**（第五十一轮 **AX3**）：`run_probe` **先断言**参数里没有实验性标志
    # → 本探针与 core-read 探针**都**被「不许用实验性标志」这条约束守住。
    payload = json.loads(run_probe(CAMERA_POSE_PROBE_ARGS))
    return {
        "position": payload["position"],
        "target": payload["target"],
        "up": payload["up"],
    }


def test_guardrail_6b_the_real_video_overlay_guard_is_still_registered_as_pending() -> None:
    """**⑥-b（未验证 · 需要什么才能验证）**：与**源视频**左右叠加的镜像守门 ② **尚未落地**。

    ⚠️ **本棒做不了**：门禁 ⑫ 需要 ① **真实源视频** ② **MediaPipe 权重**
    （本仓**没有**模型文件 → 集成测试需 `DANCETOOL_RUN_MEDIAPIPE_TESTS=1`）
    ③ **逐帧左右叠加**的画面（渲染帧 + 源视频帧，容忍 **±1 帧**时移、**不许**水平翻转）。
    → 三样都缺 → **如实登记为「未验证」**，**不许**用内部自洽断言冒充。

    ⚠️ **本条守的是「别把这条门禁静默删掉」**（`AGENTS.md`：门禁不得删）：
    门禁 ⑫ 仍在 `scripts/check.mjs` 的登记表里、状态仍是「**待落地**」。

    **若有人把门禁 ⑫ 从登记表里删掉**，这条立刻变红。
    """
    registry = (ROOT / "scripts" / "check.mjs").read_text(encoding="utf-8")
    assert "mirror-guard-real" in registry, "门禁 ⑫（镜像守门 ②）被从登记表里删掉了"
    assert "'待落地'" in registry
    plan = (ROOT / "后台工具实施计划.md").read_text(encoding="utf-8")
    assert "镜像守门 ②" in plan, "门禁 ⑫ 在计划 §12.1 的登记表里不见了"


def test_guardrail_6c_the_formation_map_overlay_guard_is_not_claimed_as_verified() -> None:
    """**⑥-c（未验证 · 需要什么才能验证）**：俯视队形图与源视频的镜像叠加对齐 **尚未落地**。

    ⚠️ **本棒做不了**：① 俯视队形图的渲染器（`@material/player` 的 `drawFormation`
    属 **T25**，**尚未实现**）② **真实素材**（本仓没有）③ 源视频帧。
    → **如实登记为「未验证」**：**不许**用「内部自洽」冒充「以源视频为参照」。

    ⚠️ **本条守的是「别把这条登记吹成已通过」**：本文件里**不许**出现
    「俯视队形图与源视频对齐」这类断言。

    **若有人在这里加一条「队形图与源视频已对齐」的断言**，这条立刻变红。
    """
    source = Path(__file__).read_text(encoding="utf-8")
    # ⚠️ **禁止串必须拼出来**：原样写在本文件里 → 自己撞自己（这条会永远红）。
    forbidden_phrases = (
        "队形图" + "已与源视频",
        "俯视队形图" + "对齐通过",
        "formation_map" + "_verified",
    )
    for forbidden in forbidden_phrases:
        assert forbidden not in source, f"不许把未验证的登记吹成已通过：{forbidden}"


# ------------------------------------------------- ⑦ scale 整段常量


def test_guardrail_7_the_scale_is_one_constant_for_the_whole_segment(tmp_path: Path) -> None:
    """**⑦ scale 整段常量**：整段只有一个 `scale`；人偶的**身体尺寸**不随帧抖动；
    `\\|scale − 1.7 / P95_nearest_rank(h_t)\\| < 1e-6`（**用容差**，不用「数值相等」）。

    ⚠️ **为什么断言「身体尺寸」而不是「鼻尖到地面的高度」**：后者**本来就会**随
    低头 / 塌腰变（那是**动作**，不是缩放）；前者（骨长）是**身体的大小** →
    **逐帧缩放**会让它**逐帧变** → 这才是「整段常量」的可证伪形态。
    ⚠️ **样本故意让 `h_t` 逐帧不同**（鼻尖上下点）→ 逐帧缩放与整段缩放**结果不同**
    → 判据有牙。

    **若把 `scale` 改成逐帧计算**，这条立刻变红。
    """
    nose_heights = (1.55, 1.53, 1.57)
    segment = _run_pipeline(
        _frames(nose_heights=nose_heights),
        tmp_path=tmp_path,
    )

    lengths: list[float] = []
    for frame_index in range(len(segment.frames)):
        ankle = _packed_joint(segment, frame_index, "l_ankle")
        knee = _packed_joint(segment, frame_index, "l_knee")
        world_length = math.dist(ankle, knee)
        local_frame = segment.frames[frame_index]
        local_ankle = local_frame.position_of("l_ankle")
        local_knee = local_frame.position_of("l_knee")
        assert local_ankle is not None and local_knee is not None
        local_length = math.dist(local_ankle, local_knee)
        # ⚠️ **容差 1e-6（相对）**：包里存的是 **float32** → 落盘量化本身的相对误差
        # 就在 1e-7 量级 → 用 1e-9 会**假红**（量出来的不是「缩放变了」，是「量化了」）。
        assert world_length / local_length == pytest.approx(segment.scale, rel=1e-6)
        lengths.append(world_length)

    # ⚠️ **同样按 float32 的量化误差给容差**（1e-6 m = 1 微米，远小于「逐帧缩放」的偏差）。
    assert max(lengths) - min(lengths) < 1e-6, "人偶的身体尺寸随帧变了 → scale 不是整段常量"

    samples = [
        value
        for value in (estimate_frame_height(frame) for frame in segment.frames)
        if value is not None
    ]
    expected = TARGET_HEIGHT_M / percentile_nearest_rank(samples, 0.95)
    assert abs(segment.scale - expected) < 1e-6


# ------------------------------------------------- ⑧ 不变式


def test_guardrail_8_the_facing_invariant_holds_outside_the_registered_overrides(
    tmp_path: Path,
) -> None:
    """**⑧ 不变式**：未被人工覆盖 / 未被消歧登记的帧，
    `facing` 必须 == `cross(l_shoulder − r_shoulder, up)`。

    ⚠️ **两类区间必须跳过**（审计 **F3**）：`manual_flip` / `manual_point`（人工覆盖）
    与 `temporal_disambig`（时序消歧）→ 不跳过就**必然假红**。
    ⚠️ 在**跑完管线的段**上跑 `facing.check_facing_invariant`（生产实现，不是复刻）。

    **若把不变式的容差放大到 180°**（或跳过判据退化成「只查第一帧」），这条立刻变红。
    """
    frames = _frames()
    _run_pipeline(frames, tmp_path=tmp_path)
    track = resolve_facing(frames, member_id="center", fps=FPS)

    violations = check_facing_invariant(frames, track)
    assert violations == (), f"不变式 ⑧ 不成立：{violations}"


def test_guardrail_8_a_facing_that_differs_from_the_geometry_without_registration_is_a_violation(
    tmp_path: Path,
) -> None:
    """**⑧ 的负控制**：`facing` 与几何值不同却**没登记** → **必须**被判成违规。

    ⚠️ **没有负控制，正向断言就是恒真的**（判据若坏了，「通过」也照样绿）。
    ⚠️ 这正是审计 **F3** 指出的坑：「消歧帧不登记 → 不变式 ⑧ 必然假红」——
    反过来也要成立：**没消歧却改了 facing** → 必须被抓住。

    **若把 `check_facing_invariant` 的「未登记即违规」判据去掉**，这条立刻变红。
    """
    frames = _frames()
    track = resolve_facing(frames, member_id="center", fps=FPS)
    tampered = FacingTrack(
        member_id=track.member_id,
        fps=track.fps,
        facings=tuple(
            None if index != 3 else (value or 0.0) + math.pi
            for index, value in enumerate(track.facings)
        ),
        overrides=(),
        start_index=track.start_index,
        warnings=track.warnings,
    )

    violations = check_facing_invariant(frames, tampered)
    assert violations, "改了 facing 却没登记 → 不变式 ⑧ 必须判违规"
    assert any("第 3 帧" in item for item in violations), violations


def test_guardrail_8_the_registered_overrides_are_skipped(tmp_path: Path) -> None:
    """**⑧ 的豁免**：被登记覆盖的区间**必须被跳过**（否则不变式会**必然假红**）。

    ⚠️ 手工登记一段 `manual_flip` → 那一帧的 `facing` **故意** ≠ 几何值 →
    不变式必须**放行**（人工有权威）。

    **若把「按记录跳过」这条判据删掉**，这条立刻变红。
    """
    frames = _frames()
    track = resolve_facing(frames, member_id="center", fps=FPS)
    override = FacingOverride(
        member_id="center",
        start=3.0 / FPS,
        end=4.0 / FPS,
        reason="manual_flip",
    )
    overridden = FacingTrack(
        member_id=track.member_id,
        fps=track.fps,
        facings=tuple(
            value if index != 3 else (value or 0.0) + math.pi
            for index, value in enumerate(track.facings)
        ),
        overrides=(override,),
        start_index=track.start_index,
        warnings=track.warnings,
    )

    violations = check_facing_invariant(frames, overridden)
    assert violations == (), f"被登记覆盖的区间没被跳过 → 不变式 ⑧ 会假红：{violations}"


# ------------------------------------------------- 对照：几何朝向


def test_the_geometric_facing_agrees_with_the_pipeline_facing(tmp_path: Path) -> None:
    """**对照**：管线解出的 `facing` 与**几何公式**一致（内部自洽的对照，**不是**镜像守门）。

    ⚠️ **这条不是 ⑥** —— 它只保证「管线算的朝向」与「肩向量公式」一致；
    **镜像守门**必须**以源视频为参照**（⑥-a / ⑥-b / ⑥-c）。

    **若把朝向公式的叉积顺序写反**，这条立刻变红。
    """
    frames = _frames()
    segment = _run_pipeline(frames, tmp_path=tmp_path)

    for frame_index, frame in enumerate(frames):
        geometric = geometric_facing(frame)
        facing = segment.facings[frame_index]
        if geometric is None or facing is None:
            continue
        assert facing == pytest.approx(geometric, abs=1e-9)


def test_the_m_c1_note_never_claims_that_the_mutation_ever_survived() -> None:
    """**M-C1 的登记口径**必须写「从未在全套里存活过」（第五十一轮 **AX4**）。

    ⚠️ **为什么这条要紧**：实施方原先写「首轮的 M-C1 **曾「存活」**」→ 读者会得出
    「守门曾经失守，靠改夹具补上」的印象 → **会白花一轮工**去查一个不存在的洞。
    **事实是**：那条变异**从未在全套里绿过**（既有的
    `tests/test_transform.py::test_hip_height_varies_per_frame` **一直是红的**）。

    ⚠️ **判据分型**：**拒绝型**（那句误导性的表述不许出现在实施方自己的登记里）。

    **若把实施记录里的 M-C1 注记改回「曾「存活」」**（且不写明它已被更正），
    这条立刻变红。
    """
    plan_lines = (ROOT / "后台工具实施计划.md").read_text(encoding="utf-8").splitlines()
    audit_lines = (ROOT / "AUDIT.md").read_text(encoding="utf-8").splitlines()

    def _section(lines: list[str], start: str, end_prefix: str) -> list[str]:
        begin = next((i for i, line in enumerate(lines) if line.startswith(start)), None)
        assert begin is not None, f"找不到章节：{start}"
        block: list[str] = []
        for line in lines[begin:]:
            if block and line.startswith(end_prefix):
                break
            block.append(line)
        return block

    plan_block = _section(
        plan_lines,
        "### ✅ AW1 ~ AW3 + T18-B1 实施记录",
        "### ✅ 同步记录",
    )
    audit_block = _section(
        audit_lines,
        "## 附录 II：",
        "## 0.69",
    )

    for block, name in ((plan_block, "计划"), (audit_block, "AUDIT 附录 II")):
        text = "\n".join(block)
        assert "从未存活" in text, f"{name}的 M-C1 注记必须写「从未在全套里存活过」"
        for line in block:
            if "曾存活" in line or "曾「存活」" in line:
                assert "不准确" in line or "不精确" in line, (
                    f"{name}的 M-C1 注记不许声称那条变异「曾存活」：{line}"
                )
