"""舞台对齐 / **整帧**旋转（阶段 ② · T17 · `pipeline/stage_rotation.py`）。

对应方案 §5.5 处理管线的 **⑩ 舞台对齐**（§5.5.1 第 7 步）与 `AGENTS.md` §3.1 的 `stage_rotation`。

**职责边界（不与 T14 / T15 / T16 / T18 重叠）**：

* **本模块负责**：把**整帧**（每个关节的世界坐标 + 每帧 root + 每帧 facing）绕 Y 轴旋转
  `stage_rotation`；**root 轨**（x, z, facing）的**同口径**旋转；**舞台对齐不变式**的自检；
* **本模块不负责**：归一化 / 接地 / 世界化（**T14**）· 朝向解算与消歧（**T15**）·
  走位 / root 轨迹的**生产**（**T16**）· 候选标注与**组包**（**T18**）·
  **把 `stage_rotation` 字段写进素材包**（**T18**）· 节拍（**不读 `beats.py` 的任何产物**）。

**九条硬口径**（逐条都有**真能触发它的反例**，见 `tests/test_stage_rotation.py`）：

1. **施加对象 = 整帧**（红线）：**每个关节 + root + facing 一起**旋。
   ⚠️ **只旋 root 与 facing 是规格级缺陷**：关节坐标是**材料帧**（相机轴）的量 →
   不旋它 = **身体没跟着转** → 背面机位素材（`stage_rotation = π`）渲染出来
   「人偶身体」与「朝向箭头 / 8 点文案」**差 180°**，**不报错**（审计 E2）。
2. **旋转公式的符号必须钉死**（方案 §5.5.1 第 7 步）：

       x' = x·cosθ + z·sinθ ；y' = y ；z' = z·cosθ − x·sinθ

   ⚠️ 本项目是**右手系**（`+X` = 角色左手方向、`+Y` = 上、`+Z` = 正前方），
   「正值 = 俯视逆时针」→ 绕 +Y 的正向旋转把 `+Z` 转向 `+X` → 上式**唯一正确**。
   ⚠️ **正负号写错 = 整体镜像 / 反向，且不报错** → 必须有**已知向量**的反例守着。
3. **facing 单独加角**：`facing_舞台 = facing_材料 + θ`（**不**再取其它变换）。
4. **root 轨同样要旋**：root 轨是 **stride 3**（x, z, facing）→ x / z 按**同一公式**旋，
   facing 同样 `+ θ`；⚠️ **不许**把 full 轨的 stride 77 的偏移量用到 root 轨上（反之亦然）。
5. **机位 → 角度的映射表只有一份**：**复用** `pipeline.ingest.resolve_stage_rotation`
   （本模块**只重导出**，**不复制**第二份表）。
6. **施加时机 = 转换阶段**：施加后**包内坐标即舞台坐标** → 渲染器**不读**这个字段（R8）；
   ⚠️ **本模块不写素材包**（**T18** 组包时才写那个字段）。
7. **舞台对齐不变式**（方案 §5.5.1 单测 ⑧）：
   `normalize(cross(l_shoulder − r_shoulder, up)) == (sin(facing), 0, cos(facing))`
   —— 它同时守住**手性、朝向公式与施加对象**。
8. **纯函数**：无时钟、无随机、无 IO 副作用（同样的输入 → 逐位相同的输出）。
9. **边界**：**不改** `schema_version`（`stage_rotation` 字段**早已存在**于 schema）·
   **不做**「与源视频左右叠加」的镜像守门 ②（**T18**）· **不做**自动多成员检测。

**依赖**：`pipeline.ingest`（机位映射 · 角度校验）+ `pipeline.joints`（关节顺序）+
`pipeline.formation`（root 轨的数据形状）→ 全部逻辑**可离线单测**。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from pipeline.formation import RootSample, RootTrack
from pipeline.ingest import resolve_stage_rotation, validate_stage_rotation
from pipeline.joints import JOINT_NAMES

__all__ = [
    "StageAlignedSegment",
    "StageRotationError",
    "apply_stage_rotation",
    "assert_stage_alignment",
    "check_stage_alignment",
    "resolve_stage_rotation",
    "rotate_facing",
    "rotate_point",
    "rotate_root_point",
    "rotate_root_sample",
    "rotate_root_track",
    "rotate_world_frame",
]

#: 一个三维点的坐标（米）。
Vec3 = tuple[float, float, float]

#: 世界坐标里一个关节的坐标（米）；`None` = 该关节本帧**缺失**（**不用 0 冒充**）。
WorldJoint = tuple[float, float, float] | None

#: 夹角比较的**默认容差**（弧度）—— 浮点误差量级（1e-12 ~ 1e-15）。
_DEFAULT_TOLERANCE: Final[float] = 1e-9

#: 肩向量**退化**的判定阈值（米）—— 左右肩重合时无法解算朝向。
_DEGENERATE_EPS_M: Final[float] = 1e-12

#: `l_shoulder` / `r_shoulder` 在 `JOINT_NAMES` 里的下标（不变式 ⑧ 只看肩）。
_LEFT_SHOULDER_INDEX: Final[int] = JOINT_NAMES.index("l_shoulder")
_RIGHT_SHOULDER_INDEX: Final[int] = JOINT_NAMES.index("r_shoulder")


class StageRotationError(RuntimeError):
    """舞台对齐的输入**不满足硬约束**（**明确报错**，不静默降级）。"""


@dataclass(frozen=True, slots=True)
class StageAlignedSegment:
    """**已对齐到舞台坐标**的一段素材。

    :param world_frames: 逐帧的**舞台坐标**关节（顺序 = `JOINT_NAMES`；`None` = 该关节缺失）
    :param roots: 逐帧的**舞台坐标** root（`(x, 0.0, z)`，米）
    :param facings: 逐帧的**舞台坐标**朝向（**弧度**；`None` = 该帧**无法解算**）
    :param stage_rotation: 实际施加的角（**弧度**，已规约到 `(-π, π]`）
    """

    world_frames: tuple[tuple[WorldJoint, ...], ...]
    roots: tuple[Vec3, ...]
    facings: tuple[float | None, ...]
    stage_rotation: float


def _checked_angle(radians: float) -> float:
    """校验并规约机位角（**复用** `ingest.validate_stage_rotation` —— 唯一的校验口径）。

    :param radians: 机位角（弧度）
    :returns: 规约到 `(-π, π]` 的机位角（弧度）
    :raises StageRotationError: 非有限数 / 超出取值域时
    """
    try:
        return validate_stage_rotation(radians)
    except ValueError as exc:
        raise StageRotationError(str(exc)) from exc


def rotate_point(point: Vec3, radians: float) -> Vec3:
    """把一个点绕 **+Y 轴**旋转 `radians`（**俯视逆时针为正**）。

    ```text
    x' = x·cosθ + z·sinθ ；y' = y ；z' = z·cosθ − x·sinθ
    ```

    ⚠️ **符号不能写反**（方案 §5.5.1 第 7 步）：本项目是**右手系**
    （`+X` = 角色左手方向、`+Y` = 上、`+Z` = 正前方），
    「正值 = 俯视逆时针（角色转向自己的左手一侧）」→ 绕 +Y 的正向旋转把 `+Z` 转向 `+X`
    → 上式**唯一正确**。写反 = **整体镜像 / 反向，且不报错**。

    :param point: 原坐标（米）
    :param radians: 旋转角（**弧度**，俯视逆时针为正）
    :returns: 旋转后的坐标（米）
    :raises StageRotationError: 角非法（非有限数 / 越界）时
    """
    angle = _checked_angle(radians)
    cos_a = math.cos(angle)
    sin_a = math.sin(angle)
    x, y, z = point
    return (x * cos_a + z * sin_a, y, z * cos_a - x * sin_a)


def rotate_facing(facing: float, radians: float) -> float:
    """朝向角随舞台对齐**加角**：`facing_舞台 = facing_材料 + θ`（**弧度**）。

    ⚠️ **只加角，不做别的变换** —— 不变式 ⑧ 的右半边就是它
    （`(sin(facing), 0, cos(facing)`）。
    ⚠️ **不规约**：返回值就是「原值 + θ」（相差 2π 的等价由读侧处理）→ 与规格**逐字一致**。

    :param facing: 材料帧的朝向（**弧度**）
    :param radians: 旋转角（**弧度**，俯视逆时针为正）
    :returns: 舞台坐标的朝向（**弧度**）
    :raises StageRotationError: 角非法（非有限数 / 越界）时
    """
    angle = _checked_angle(radians)
    return facing + angle


def rotate_root_point(root: Vec3, radians: float) -> Vec3:
    """旋转 **root**（髋部在地面上的投影）的水平坐标。

    ⚠️ root 的 `y` **必须**为 0（地面投影）→ 旋转**不改变** `y`。

    :param root: 原 root（`(x, 0.0, z)`，米）
    :param radians: 旋转角（**弧度**，俯视逆时针为正）
    :returns: 舞台坐标的 root（`(x', 0.0, z')`，米）
    :raises StageRotationError: 角非法（非有限数 / 越界）时
    """
    angle = _checked_angle(radians)
    return rotate_point(root, angle)


def rotate_world_frame(frame: Sequence[WorldJoint], radians: float) -> tuple[WorldJoint, ...]:
    """旋转**一帧**的世界坐标关节（**整帧**的一部分）。

    ⚠️ **缺失的关节保持 `None`**（**不用 0 冒充**）。

    :param frame: 一帧的世界坐标关节（顺序 = `JOINT_NAMES`；`None` = 缺失）
    :param radians: 旋转角（**弧度**，俯视逆时针为正）
    :returns: 舞台坐标的关节（顺序不变）
    :raises StageRotationError: 角非法 / 关节数不对时
    """
    angle = _checked_angle(radians)
    if len(frame) != len(JOINT_NAMES):
        raise StageRotationError(f"关节数必须是 {len(JOINT_NAMES)}，收到 {len(frame)}")
    # ⚠️ **公式只写一处**（rotate_point）→ 不存在「两处各算一次」的漂移。
    return tuple(None if point is None else rotate_point(point, angle) for point in frame)


def rotate_root_sample(
    x: float, z: float, facing: float | None, radians: float
) -> tuple[float, float, float | None]:
    """旋转 **root 轨**的一个样本（**stride 3**：x, z, facing）。

    ⚠️ **root 轨的 x / z 也是材料帧的量** → 必须**按同一公式**旋；
    `facing` 同样 `+ θ`（**不许**只旋 x / z）。
    ⚠️ `facing` 为 `None`（该帧**无法解算**）→ **保持 `None`**（不用 0 冒充）。

    :param x: 走位的 x（**世界坐标**，米）
    :param z: 走位的 z（**世界坐标**，米）
    :param facing: 朝向（**弧度**；`None` = 该帧**无法解算**）
    :param radians: 旋转角（**弧度**，俯视逆时针为正）
    :returns: `(x', z', facing')`
    :raises StageRotationError: 角非法（非有限数 / 越界）时
    """
    angle = _checked_angle(radians)
    # ⚠️ **公式只写一处**（rotate_point / rotate_facing）。
    rotated = rotate_point((x, 0.0, z), angle)
    rotated_facing = None if facing is None else rotate_facing(facing, angle)
    return (rotated[0], rotated[2], rotated_facing)


def rotate_root_track(track: RootTrack, radians: float) -> RootTrack:
    """旋转**一整条 root 轨**（**每个样本**的 x / z / facing 都旋）。

    ⚠️ **轨的其余属性原样保留**（`member_id` / `start_index` / `source` / `warnings`）
    —— **`start_index` 是全局帧基准**（`AGENTS.md` §3.3），旋转**不改变**帧数与帧号。

    :param track: 原 root 轨（T16 的产物）
    :param radians: 旋转角（**弧度**，俯视逆时针为正）
    :returns: 舞台坐标的 root 轨
    :raises StageRotationError: 角非法（非有限数 / 越界）时
    """
    angle = _checked_angle(radians)
    samples = tuple(
        RootSample(
            x=rotated[0],
            z=rotated[2],
            facing=None if sample.facing is None else rotate_facing(sample.facing, angle),
        )
        for sample in track.samples
        for rotated in (rotate_point((sample.x, 0.0, sample.z), angle),)
    )
    return RootTrack(
        member_id=track.member_id,
        start_index=track.start_index,
        samples=samples,
        source=track.source,
        warnings=track.warnings,
    )


def apply_stage_rotation(
    *,
    world_frames: Sequence[Sequence[WorldJoint]],
    roots: Sequence[Vec3],
    facings: Sequence[float | None],
    radians: float,
) -> StageAlignedSegment:
    """把**一整段**素材对齐到舞台坐标（**整帧**：关节 + root + facing 一起旋）。

    ⚠️ **施加对象 = 整帧**（红线）：只旋 root 与 facing → **身体没跟着转** →
    背面机位素材「人偶身体」与「朝向箭头 / 8 点文案」**差 180°**，**不报错**。

    :param world_frames: 逐帧的**材料帧**世界坐标关节（顺序 = `JOINT_NAMES`）
    :param roots: 逐帧的**材料帧** root（`(x, 0.0, z)`，米）
    :param facings: 逐帧的**材料帧**朝向（**弧度**；`None` = 该帧**无法解算**）
    :param radians: 机位角（**弧度**，俯视逆时针为正）
    :returns: 已对齐到舞台坐标的一段素材
    :raises StageRotationError: 三者帧数不一致 / 角非法 / 关节数不对时
    """
    angle = _checked_angle(radians)
    if not (len(world_frames) == len(roots) == len(facings)):
        raise StageRotationError(
            "世界坐标 / root / 朝向的帧数必须一致："
            f"{len(world_frames)} 帧 vs {len(roots)} 个 root vs {len(facings)} 个朝向"
        )
    rotated_frames: list[tuple[WorldJoint, ...]] = []
    for frame in world_frames:
        if len(frame) != len(JOINT_NAMES):
            raise StageRotationError(f"关节数必须是 {len(JOINT_NAMES)}，收到 {len(frame)}")
        rotated_frames.append(rotate_world_frame(frame, angle))
    rotated_roots = tuple(rotate_root_point(root, angle) for root in roots)
    rotated_facings = tuple(
        None if facing is None else rotate_facing(facing, angle) for facing in facings
    )
    return StageAlignedSegment(
        world_frames=tuple(rotated_frames),
        roots=rotated_roots,
        facings=rotated_facings,
        stage_rotation=angle,
    )


def check_stage_alignment(
    world_frame: Sequence[WorldJoint],
    facing: float,
    *,
    tolerance: float = _DEFAULT_TOLERANCE,
) -> tuple[str, ...]:
    """**舞台对齐不变式**的自检（方案 §5.5.1 单测 ⑧）。

    ```text
    normalize(cross(l_shoulder − r_shoulder, up)) == (sin(facing), 0, cos(facing))
    ```

    ⚠️ **它同时守住三件事**：手性（右手系）· 朝向公式 · **施加对象**
    （只旋 root 与 facing 的实现 → 身体留在材料帧 → **必然红**）。
    ⚠️ **与镜像守门 ② 不可互相替代**：它只保证**内部自洽** → 镜像的世界同样自洽
    （「与源视频左右叠加」属 **T18**）。

    :param world_frame: 一帧的**舞台坐标**关节（顺序 = `JOINT_NAMES`）
    :param facing: 该帧的**舞台坐标**朝向（**弧度**）
    :param tolerance: 夹角容差（**弧度**）
    :returns: 违规描述（**空元组** = 全过）
    """
    if len(world_frame) != len(JOINT_NAMES):
        return (f"关节数必须是 {len(JOINT_NAMES)}，收到 {len(world_frame)}",)
    left = world_frame[_LEFT_SHOULDER_INDEX]
    right = world_frame[_RIGHT_SHOULDER_INDEX]
    if left is None or right is None:
        return ("肩缺失 → 无法校验舞台对齐不变式（该帧的朝向**无法解算**）",)
    delta_x = left[0] - right[0]
    delta_z = left[2] - right[2]
    horizontal = math.hypot(delta_x, delta_z)
    if horizontal <= _DEGENERATE_EPS_M:
        return ("肩向量退化（左右肩重合）→ 无法校验舞台对齐不变式",)
    # forward = normalize(cross(l − r, up))，up = (0, 1, 0) → (−Δz, 0, Δx)
    forward = (-delta_z / horizontal, 0.0, delta_x / horizontal)
    expected = (math.sin(facing), 0.0, math.cos(facing))
    dot = forward[0] * expected[0] + forward[2] * expected[2]
    angle = math.acos(max(-1.0, min(1.0, dot)))
    if angle <= tolerance:
        return ()
    return (
        f"舞台对齐不变式不成立：normalize(cross(l−r, up)) 与 (sin(facing), 0, cos(facing)) "
        f"差 {angle:.9f} rad（容差 {tolerance:.1e}）",
    )


def assert_stage_alignment(
    world_frame: Sequence[WorldJoint],
    facing: float,
    *,
    tolerance: float = _DEFAULT_TOLERANCE,
) -> None:
    """**舞台对齐不变式**的断言版（有违规 → **明确抛错**）。

    :param world_frame: 一帧的**舞台坐标**关节（顺序 = `JOINT_NAMES`）
    :param facing: 该帧的**舞台坐标**朝向（**弧度**）
    :param tolerance: 夹角容差（**弧度**）
    :raises StageRotationError: 不变式不成立时
    """
    violations = check_stage_alignment(world_frame, facing, tolerance=tolerance)
    if violations:
        raise StageRotationError("舞台对齐不变式不成立：" + "；".join(violations))
