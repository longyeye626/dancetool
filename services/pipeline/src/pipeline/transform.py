"""坐标转换 / 归一化 / 接地 / 世界化（阶段 ② · T14 · `pipeline/transform.py`）。

对应方案 §5.5 处理管线的 **⑤ 坐标转换（归一化部分）** 与 **⑥ 垂直基准**，
公式见 §5.5.1 第 4 / 5 / 6 步与 §5.5.3 的「脚着地假设」。

**职责边界（与 T13 / T15 / T16 / T17 不重叠）**：

* **本模块负责**：P95 身高归一化（**整段常量** `scale`）、逐帧 `hip_height(t)`、
  世界化（`world = root + scale × local` —— **局部坐标必须乘 `scale`**）；
* **本模块不负责**：**坐标轴映射**（**已在 `pipeline/joints.py` 施加** —— T13；本模块**只消费**
  已转换的坐标，**不再翻轴**，见第四十四轮 **AQ2**）、朝向解算（**T15**；复用
  `pipeline.joints.facing_from_shoulders()`，**不另写一份叉积**）、走位 / root 轨迹（**T16**）、
  舞台整帧旋转（**T17**）、节拍（**不读 `beats.py` 的任何产物**）。

**输入**：逐帧的 **19 关节读数**（`pipeline.joints.JointFrame`，**已经是本项目坐标系**）
+ 每帧的 root（走位由 T16 给）。
**输出**：逐帧世界坐标 + **整段常量** `scale` + 逐帧 `hip_height(t)` + warnings。

**七条硬口径**：

1. **`scale` 是整段常量**（**不是逐帧**）—— 逐帧缩放会伪装成「人在长高 / 变矮」。
2. **P95 用最近秩**（`sorted[ceil(0.95 × n) − 1]`，**不插值**）—— 算法写死 → 跨机器可复现
   （`scale` **会写进 `.bin`**）。
3. **估高 = 头顶高 − 最低脚 y**，两者用**同一个脚参考点**；「头顶高 = 鼻尖局部高 + 0.15 m」；
   接地取**脚趾**（不是踝）—— 混用会让落地身高偏 **+4.9%**（**不报错**）。
4. **只用可信脚点**（判据在 `pipeline.joints`：`presence` 或 `visibility` < 0.5 即缺失）——
   幻觉脚点会把落地身高拉到 **2.87 m**（**不报错**）。
5. **可信脚点不足 → 降级 + warning**（用整段统计），**不许**拿幻觉点算。
6. **`hip_height(t)` 逐帧**推导（脚着地假设），**不是常量**（写死成常量 → 个体比例一变
   就脚陷地下 / 整体浮空 5 ~ 12 cm）。
7. **世界化必须乘 `scale`**：`world = root + scale × local`（`local` 是**缩放前**的局部坐标）
   —— 漏乘 = **髋高缩放了、骨架没缩放** → 人偶身高与 `scale` **不自洽**（偏差可达 15%）
   → **不报错**（第四十五轮 **AR2**）。⚠️ `hip_height(t)` **本身已含 `scale`**
   （`hip_height(t) = −min(local_y) × scale`）→ `world.y` 里的 `local.y` **也要乘 `scale`**
   （否则最低脚不在 y = 0）。

**依赖**：**无**（只 import `pipeline.joints`）→ 全部逻辑**可离线单测**。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from pipeline.joints import JOINT_NAMES, JointFrame

__all__ = [
    "FOOT_JOINT_NAMES",
    "HEAD_TOP_COMPENSATION_M",
    "MIN_SCALE_SAMPLES",
    "P95_QUANTILE",
    "TARGET_HEIGHT_M",
    "HipHeightResult",
    "ScaleResult",
    "TransformError",
    "TransformResult",
    "TransformWarning",
    "compute_hip_height",
    "compute_scale",
    "estimate_frame_height",
    "foot_reference_y",
    "median_nearest_rank",
    "percentile_nearest_rank",
    "resolve_scale_value",
    "to_world",
    "transform_frames",
]

#: 归一化后的**目标身高**（米）—— 方案 §5.5.1 第 4 步的 `scale = 1.7 / h`。
TARGET_HEIGHT_M: Final[float] = 1.7

#: **鼻尖 → 头顶**的补偿（米）—— 成人鼻尖到头顶约 0.15 m（眼点才是 0.11 m；本方案用鼻尖）。
HEAD_TOP_COMPENSATION_M: Final[float] = 0.15

#: 整段身高的百分位（**最近秩**，不插值）。
P95_QUANTILE: Final[float] = 0.95

#: 样本数**低于**它 → 该百分位不稳 → **降级为 median** 并记 warning（素材太短，别硬算）。
MIN_SCALE_SAMPLES: Final[int] = 20

#: **脚部关节**（接地与估高只看这四个）：踝 + 趾（接地取**脚趾**，不是踝 —— 审计 E1）。
FOOT_JOINT_NAMES: Final[tuple[str, ...]] = ("l_ankle", "r_ankle", "l_toe", "r_toe")

#: root 的 `y` 必须为 0（root 是**髋部在地面上的投影**）—— 允许的浮点容差（米）。
_ROOT_Y_TOLERANCE_M: Final[float] = 1e-9

#: 世界坐标里一个关节的坐标（米）；`None` = 该关节本帧**缺失**（**不用 0 冒充**）。
WorldJoint = tuple[float, float, float] | None


class TransformError(RuntimeError):
    """坐标转换的输入**不满足硬约束**（**明确报错**，不静默降级）。"""


@dataclass(frozen=True, slots=True)
class TransformWarning:
    """一条**降级 / 告警**记录（**不许**静默通过）。

    :param code: 机器可读的代号（如 `scale_sample_too_few`）
    :param message: 人读的中文说明
    :param frame_indices: 涉及的帧号（可空）
    """

    code: str
    message: str
    frame_indices: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class ScaleResult:
    """整段的**身高归一化**结果。

    :param scale: **整段常量**的缩放系数（逐帧缩放是被拒绝的）
    :param height: 整段估计的身高（米）—— P95 或降级后的 median
    :param sample_count: 参与统计的逐帧样本数
    :param degraded: 是否**降级**成了 median（样本数不足）
    :param warnings: 降级 / 告警记录
    """

    scale: float
    height: float
    sample_count: int
    degraded: bool
    warnings: tuple[TransformWarning, ...] = ()


@dataclass(frozen=True, slots=True)
class HipHeightResult:
    """逐帧的 `hip_height(t)`（脚着地假设）。

    :param heights: 逐帧髋高（米）
    :param fallback_frames: **降级**（用整段统计填）的帧号
    :param warnings: 降级 / 告警记录
    """

    heights: tuple[float, ...]
    fallback_frames: tuple[int, ...]
    warnings: tuple[TransformWarning, ...] = ()


@dataclass(frozen=True, slots=True)
class TransformResult:
    """一整段素材的坐标转换结果。

    :param scale: 整段常量缩放系数
    :param hip_heights: 逐帧髋高
    :param world_frames: 逐帧世界坐标（每帧 19 项，顺序 = `JOINT_NAMES`）
    :param warnings: 全部降级 / 告警记录
    """

    scale: float
    hip_heights: tuple[float, ...]
    world_frames: tuple[tuple[WorldJoint, ...], ...]
    warnings: tuple[TransformWarning, ...] = ()


def percentile_nearest_rank(values: Sequence[float], quantile: float) -> float:
    """**最近秩**百分位（**不插值**）—— 方案 §5.5.1 第 4 步写死的算法。

    ```text
    sorted = sort(values) 升序 ；n = 帧数
    result = sorted[ ceil(quantile × n) − 1 ]        （0-based）
    ```

    ⚠️ **不用线性插值**：不同库的 `quantile` 默认值不同 → 同一个素材在不同实现下
    `scale` 差一个样本 → **写进 `.bin` 后跨机器不可复现**。

    :param values: 样本（**不能为空**）
    :param quantile: 分位（0 < q ≤ 1）
    :returns: 百分位的值
    :raises ValueError: 样本为空 / 分位越界时
    """
    if not values:
        raise ValueError("百分位不接受空样本")
    if not 0 < quantile <= 1:
        raise ValueError(f"分位必须落在 (0, 1]，收到 {quantile!r}")
    ordered = sorted(values)
    rank = math.ceil(quantile * len(ordered))
    index = min(max(rank, 1), len(ordered)) - 1
    return ordered[index]


def median_nearest_rank(values: Sequence[float]) -> float:
    """**最近秩**中位数 —— **与 P95 是同一个函数**（`percentile_nearest_rank(values, 0.5)`）。

    ```text
    sorted = sort(values) 升序 ；n = 帧数
    result = sorted[ ceil(0.5 × n) − 1 ]        （0-based；偶数个**取靠前**那个）
    ```

    ⚠️ **与 `percentile_nearest_rank(v, 0.5)` 恒等**（第四十五轮 **AR1**）：
    原先这里是 `ordered[n // 2]`（偶数时**取靠后**），而同一段的散文写着「偶数个**取靠前**那个」
    → **同一段素材有两套 `scale`**（n = 10 时 1.4 vs 1.5 → 落地身高差 **6.7%**）
    → `scale` **写进 `.bin`** → **跨实现不可复现**（**不报错**）。
    → 现在**只留一个实现**：本函数**委托** `percentile_nearest_rank`（不另写一份排序取样）。
    ⚠️ **不取两个中间值的算术平均** —— 那是一种插值，与 P95 的口径不一致。

    :param values: 样本（**不能为空**）
    :returns: 中位数的值
    :raises ValueError: 样本为空时
    """
    if not values:
        raise ValueError("中位数不接受空样本")
    return percentile_nearest_rank(values, 0.5)


def resolve_scale_value(scale: float | Sequence[float]) -> float:
    """校验缩放系数：**只接受标量**（逐帧 `scale` 被**显式拒绝**）。

    ⚠️ **为什么必须拒**：逐帧缩放会伪装成「人在长高 / 变矮」（审计 D8），
    而 `scale` **会写进 `.bin`** → 逐帧 `scale` 会把数据变成不可复现的序列。

    :param scale: 缩放系数（标量）
    :returns: 校验过的标量
    :raises TransformError: 给了逐帧序列 / 非有限数 / 非正数时
    """
    if isinstance(scale, Sequence) and not isinstance(scale, (str, bytes, bytearray)):
        raise TransformError(
            "scale 必须是**整段常量**（一个标量）—— 逐帧 scale 被显式拒绝"
            f"（收到长度 {len(scale)} 的序列）"
        )
    value = float(scale)
    if not math.isfinite(value):
        raise TransformError(f"scale 必须是有限数：{scale!r}")
    if value <= 0:
        raise TransformError(f"scale 必须是正数：{scale!r}")
    return value


def foot_reference_y(frame: JointFrame) -> float | None:
    """本帧**可信**脚点里最低的局部 y（米）；**没有可信脚点**时 `None`。

    ⚠️ **可信** = 该关节的坐标存在（`pipeline.joints` 已把低于 0.5 的
    `presence` / `visibility` 判成缺失 → `position = None`）。
    ⚠️ 这个参考点被**估高**与**接地**共用（**同一把尺子**）—— 混用会让落地身高偏 **+4.9%**。

    :param frame: 一帧的关节读数
    :returns: 最低的脚点局部 y（米）；没有可信脚点时 `None`
    """
    values: list[float] = []
    for name in FOOT_JOINT_NAMES:
        position = frame.position_of(name)
        if position is not None:
            values.append(position[1])
    return min(values) if values else None


def estimate_frame_height(frame: JointFrame) -> float | None:
    """逐帧的身高估计 `h_t`（米）：**头顶高 − 最低脚 y**。

    ```text
    h_t = (鼻尖局部高 + 0.15 m 头顶补偿) − 最低脚局部 y
    ```

    ⚠️ 「最低脚局部 y」与**接地**用**同一个参考点**（`foot_reference_y`）——
    估高用踝、接地用脚趾（或反过来）→ 落地身高偏 **+4.9%**，**不报错**。
    ⚠️ 头顶（鼻尖）或可信脚点缺失 → **`None`**（该帧**不产出样本**）。

    :param frame: 一帧的关节读数
    :returns: `h_t`（米）；无法估计时 `None`
    """
    head = frame.position_of("head")
    if head is None:
        return None
    reference = foot_reference_y(frame)
    if reference is None:
        return None
    return (head[1] + HEAD_TOP_COMPENSATION_M) - reference


def compute_scale(frames: Sequence[JointFrame]) -> ScaleResult:
    """整段的**身高归一化**：`scale = 1.7 / h`，`h = P95(h_t)`（**最近秩**）。

    * `h` 取**逐帧量**的统计量（**不跨帧拼接**「整段最高头顶 − 整段最低脚踝」——
      拼出来的值偏大 → `scale` 偏小 → 人偶**偏矮**）；
    * 样本数 `n < 20` → **降级为 median** 并记 warning（不许静默）；
    * 整段**一个样本都没有** → **明确报错**（不拿幻觉点算）。

    :param frames: 逐帧的关节读数（**已转换坐标**）
    :returns: 归一化结果（`scale` 是**整段常量**）
    :raises TransformError: 整段没有可用样本时
    """
    samples: list[float] = []
    skipped: list[int] = []
    for index, frame in enumerate(frames):
        height = estimate_frame_height(frame)
        if height is None or height <= 0:
            skipped.append(index)
            continue
        samples.append(height)

    warnings: list[TransformWarning] = []
    if skipped:
        warnings.append(
            TransformWarning(
                code="height_sample_skipped",
                message=(
                    f"{len(skipped)} 帧没有可信的头顶 / 脚点（缺关节或低置信）→ "
                    "这些帧**不产出** h_t、不进 P95 样本（不许拿幻觉点算）"
                ),
                frame_indices=tuple(skipped),
            )
        )

    count = len(samples)
    if count == 0:
        raise TransformError(
            "整段没有一个可用的身高样本（头顶或可信脚点全部缺失）—— 明确报错，不静默降级"
        )

    degraded = count < MIN_SCALE_SAMPLES
    if degraded:
        height = median_nearest_rank(samples)
        warnings.append(
            TransformWarning(
                code="scale_sample_too_few",
                message=(
                    f"身高样本数 {count} < {MIN_SCALE_SAMPLES} → P95 不稳 → "
                    "**降级为 median**（最近秩口径）"
                ),
            )
        )
    else:
        height = percentile_nearest_rank(samples, P95_QUANTILE)

    return ScaleResult(
        scale=TARGET_HEIGHT_M / height,
        height=height,
        sample_count=count,
        degraded=degraded,
        warnings=tuple(warnings),
    )


def compute_hip_height(
    frames: Sequence[JointFrame], *, scale: float | Sequence[float]
) -> HipHeightResult:
    """逐帧的 `hip_height(t)`（脚着地假设）：**每帧最低的脚落在 y = 0**。

    ```text
    hip_height(t) = −min(local_y(可信脚点)) × scale
    ```

    ⚠️ **逐帧**推导（**不是常量**）：写死成常量 → 个体比例一变就脚陷地下 / 整体浮空。
    ⚠️ 一帧里**没有可信脚点** → **降级**：用**整段统计**（有可信脚点的那些帧的髋高中位数）
    填该帧 + 记 warning（**不许**拿幻觉点算）。

    :param frames: 逐帧的关节读数（**已转换坐标**）
    :param scale: **整段常量**的缩放系数（逐帧 scale 被拒绝）
    :returns: 逐帧髋高
    :raises TransformError: 整段没有一帧有可信脚点时
    """
    value = resolve_scale_value(scale)
    heights: list[float | None] = []
    fallback: list[int] = []
    measured: list[float] = []

    for index, frame in enumerate(frames):
        reference = foot_reference_y(frame)
        if reference is None:
            heights.append(None)
            fallback.append(index)
            continue
        height = -reference * value
        heights.append(height)
        measured.append(height)

    warnings: list[TransformWarning] = []
    if fallback:
        if not measured:
            raise TransformError(
                "整段没有一帧有可信脚点 → 无法推导 hip_height（明确报错，不拿幻觉点算）"
            )
        fallback_height = median_nearest_rank(measured)
        for index in fallback:
            assert heights[index] is None
            heights[index] = fallback_height
        warnings.append(
            TransformWarning(
                code="foot_reference_unavailable",
                message=(
                    f"{len(fallback)} 帧没有可信脚点 → 接地**降级**为整段统计"
                    f"（中位数 {fallback_height:.4f} m）"
                ),
                frame_indices=tuple(fallback),
            )
        )

    resolved = [height for height in heights if height is not None]
    assert len(resolved) == len(heights)
    return HipHeightResult(
        heights=tuple(resolved),
        fallback_frames=tuple(fallback),
        warnings=tuple(warnings),
    )


def to_world(
    frame: JointFrame,
    *,
    root: tuple[float, float, float],
    hip_height: float,
    scale: float | Sequence[float],
) -> tuple[WorldJoint, ...]:
    """世界化：`world = root + scale × local`（`root` = 髋部在地面上的投影）。

    ```text
    world.x = root.x + local.x × scale
    world.y = hip_height(t) + local.y × scale
    world.z = root.z + local.z × scale
    ```

    ⚠️ **必须乘 `scale`**（第四十五轮 **AR2**）：`local` 是**缩放前**的局部坐标（米），
    `scale` 是整段常量的身高归一化系数 → 漏乘 = **髋高缩放了、骨架没缩放**
    → 人偶身高与 `scale` **不自洽**（偏差可达 15%）→ **不报错**。
    ⚠️ `hip_height(t)` **本身已含 `scale`**（`hip_height(t) = −min(local_y) × scale`）
    → `world.y` 里的 `local.y` **也要乘 `scale`**（否则最低脚不在 y = 0）。
    ⚠️ **root 是髋部在地面上的投影**（`root.y` 必须为 0）—— 它的**水平坐标 (x, z) = 走位**。
    ⚠️ **root 恒为世界坐标**（米；第四十八轮 **AT6** 裁决）—— 本函数的 `root` **必须**
    **已经**是世界坐标的走位锚点：**不得**再乘 `scale`、**不得**是缩放前的局部坐标。
    ⚠️ **回灌禁令**：**不许**把 `formation.root_from_hips(world)` 的产出再喂回本函数的
    `root`（= 重复施加权 → 偏移叠加、**不幂等**；`AGENTS.md` §3.1 / §9）。
    ⚠️ **走位与骨架必须是同一份数据**（不是「只把 hips 搬走、其余关节留在局部坐标」）。
    ⚠️ 本帧**缺失**的关节 → 输出 `None`（**不用 0 冒充**）。

    :param frame: 一帧的关节读数（**已转换坐标**）
    :param root: 髋部在地面上的投影 `(x, y, z)`（`y` 必须为 0）
    :param hip_height: 本帧的髋高（米）
    :param scale: **整段常量**的缩放系数（逐帧 scale 被拒绝）
    :returns: 19 项世界坐标（顺序 = `JOINT_NAMES`）
    :raises TransformError: `root.y` 不为 0 / `scale` 不是标量时
    """
    value = resolve_scale_value(scale)
    root_x, root_y, root_z = root
    if abs(root_y) > _ROOT_Y_TOLERANCE_M:
        raise TransformError(f"root 是髋部在地面上的投影 → root.y 必须为 0，收到 {root_y!r}")

    world: list[WorldJoint] = []
    for _name, reading in zip(JOINT_NAMES, frame.joints, strict=True):
        position = reading.position
        if position is None:
            world.append(None)
            continue
        world.append(
            (
                root_x + position[0] * value,
                hip_height + position[1] * value,
                root_z + position[2] * value,
            )
        )
    return tuple(world)


def transform_frames(
    frames: Sequence[JointFrame], roots: Sequence[tuple[float, float, float]]
) -> TransformResult:
    """整段素材的坐标转换（归一化 → 接地 → 世界化）。

    ⚠️ 世界化的公式 = `world = root + scale × local`（**逐关节乘同一个整段常量 `scale`**）
    —— 详见 `to_world` 的 docstring（第四十五轮 **AR2**）。

    :param frames: 逐帧的关节读数（**已转换坐标**，顺序 = 帧序）
    :param roots: 每帧的 root（髋部在地面上的投影；`y` 必须为 0）
    :returns: 逐帧世界坐标 + `scale` + 逐帧 `hip_height(t)` + warnings
    :raises TransformError: 帧数与 root 数不一致 / 整段没有可用样本时
    """
    if len(roots) != len(frames):
        raise TransformError(f"帧数与 root 数不一致：{len(frames)} 帧 vs {len(roots)} 个 root")
    scale_result = compute_scale(frames)
    hip_result = compute_hip_height(frames, scale=scale_result.scale)
    world_frames = tuple(
        to_world(frame, root=root, hip_height=height, scale=scale_result.scale)
        for frame, root, height in zip(frames, roots, hip_result.heights, strict=True)
    )
    return TransformResult(
        scale=scale_result.scale,
        hip_heights=hip_result.heights,
        world_frames=world_frames,
        warnings=scale_result.warnings + hip_result.warnings,
    )
