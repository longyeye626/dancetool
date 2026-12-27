"""走位 / root 轨迹（阶段 ② · T16 · `pipeline/formation.py`）。

对应方案 §5.5 处理管线的 **⑨ 走位 / 队形**（§5.5.4）与 `AGENTS.md` §3.1 的 root 定义。

**职责边界（不与 T13 / T14 / T15 / T17 重叠）**：

* **本模块负责**：**root** 的定义落地（髋部在地面上的水平投影）、**单人像素代理** →
  舞台坐标的映射、**root 轨**（x, z, facing 三元组序列 + `start_index`）的装配；
* **本模块不负责**：归一化 / 接地 / 世界化（**T14**）· 朝向解算（**T15**）·
  **舞台整帧旋转**（**T17** —— `stage_rotation`）· 节拍（**不读 `beats.py` 的任何产物**）·
  组包（**T18**）。

**九条硬口径**（逐条都有**真能触发它的反例**，见 `tests/test_formation.py`）：

1. **root = 髋部在地面上的水平投影**（`root.y = 0`）—— `AGENTS.md` §3.1；
   root 的水平坐标 `(x, z)` **就是走位**。
2. **v1 走位的唯一自动数据源 = 单人像素代理**（MediaPipe 是**单人**检测器）；
   **多成员队形 = 人工标注** → 本模块**不做**任何多目标检测。
3. **root 轨的布局是 schema 已定的**：`kind = "root"` · `root_format = "bin_root_f32_v1"` ·
   `root_layout = "xz_facing"` · **stride = 3**（x, z, facing）· **无 `skeleton`**。
4. **不许把 full 轨的 facing 偏移量用到 root 轨上**：full 轨的 facing 是 **stride 77** 的
   第 **77** 个 float，root 轨的是 **stride 3** 的第 **3** 个。
5. **scale 自洽**：root 的 x / z 是**世界坐标**（**已经乘过 `scale`**）→ **不许**再乘一次
   `scale`，**不许**拿**缩放前**的局部坐标当走位（走位与骨架**不同尺度** → 队形图里高矮不一
   → **不报错**）。
   ⚠️ **唯一口径 + 回灌禁令**（第四十八轮 **AT6** 裁决）：**root = 角色在世界坐标里的位置**
   （走位锚点）· `to_world` 的 `root` **必须**已经是**世界坐标** ·
   `root_from_hips` 是**读侧**（**不是**走位的生产者）· **不许**把它的产出**回灌**给
   `to_world`（重复施加权 → 偏移叠加、**不幂等**）。
6. **`start_index` 的全局帧基准**：与朝向登记**同一套**（`AGENTS.md` §3.3）。
7. **`stage_rotation` 属 T17** → 本模块**不旋** root（x / z 原样）。
8. **节拍产物不是走位数据源**：节拍只用于候选标注的时间点。
9. **纯函数**：无时钟、无随机、无 IO 副作用。

**依赖**：**无**（只 import `pipeline.joints` / `pipeline.transform` 的类型）
→ 全部逻辑**可离线单测**。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

from pipeline.joints import JOINT_NAMES
from pipeline.transform import WorldJoint

__all__ = [
    "MANUAL_SOURCE",
    "PIXEL_PROXY_SOURCE",
    "ROOT_TRACK_FORMAT",
    "ROOT_TRACK_LAYOUT",
    "ROOT_TRACK_STRIDE",
    "STAGE_X_RANGE_M",
    "STAGE_Z_RANGE_M",
    "FormationError",
    "FormationSource",
    "FormationWarning",
    "RootSample",
    "RootTrack",
    "build_root_track",
    "pixel_proxy_root",
    "root_from_hips",
]

#: root 轨的二进制格式（**schema 已定**，不许改）。
ROOT_TRACK_FORMAT: Final[str] = "bin_root_f32_v1"

#: root 轨的布局（**schema 已定**，不许改）：**stride = 3**（x, z, facing）。
ROOT_TRACK_LAYOUT: Final[str] = "xz_facing"

#: root 轨的 **stride**（x, z, facing）。
#:
#: ⚠️ **不是** full 轨的 77 —— full 轨的 facing 在**第 77** 个 float，
#: root 轨的在**第 3** 个 → **不许**把 full 轨的偏移量用到 root 轨上（审计 T16 准入清单第 5 条）。
ROOT_TRACK_STRIDE: Final[int] = 3

#: 舞台的横向范围（米）—— `AGENTS.md` §3.1。
STAGE_X_RANGE_M: Final[tuple[float, float]] = (-3.0, 3.0)

#: 舞台的纵深范围（米）—— `AGENTS.md` §3.1（**+Z 为舞台前方**）。
STAGE_Z_RANGE_M: Final[tuple[float, float]] = (-4.0, 4.0)

#: 走位的**来源**（两种，**没有第三种**）。
#:
#: ⚠️ **没有「自动多成员」** —— MediaPipe 是**单人**检测器，v1 的多成员队形**一律人工标注**
#: （方案 §5.5.4）→ 管线**不许**假装有自动多目标检测。
FormationSource = Literal["pixel_proxy", "manual"]

#: 单人**像素代理**（v1 的**唯一自动**来源）。
PIXEL_PROXY_SOURCE: Final[FormationSource] = "pixel_proxy"

#: **人工标注**（多成员队形的**唯一**来源；单人素材也可用它覆盖代理结果）。
MANUAL_SOURCE: Final[FormationSource] = "manual"

#: `hips` 在 `JOINT_NAMES` 里的下标（root 的定义就是髋部的水平投影）。
_HIPS_INDEX: Final[int] = JOINT_NAMES.index("hips")


class FormationError(RuntimeError):
    """走位解算的输入**不满足硬约束**（**明确报错**，不静默降级）。"""


@dataclass(frozen=True, slots=True)
class FormationWarning:
    """一条**降级 / 告警**记录（**不许**静默通过）。

    :param code: 机器可读的代号（如 `facing_unavailable`）
    :param message: 人读的中文说明
    :param frame_indices: 涉及的帧号（可空）
    """

    code: str
    message: str
    frame_indices: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class RootSample:
    """**一帧**的 root（走位）+ 朝向。

    ⚠️ **x / z 是世界坐标**（米，**已经乘过 `scale`**）→ **不许**再乘一次 `scale`
    （走位与骨架**不同尺度** → 队形图里高矮不一 → **不报错**）。

    :param x: 走位的 x（**世界坐标**，米）
    :param z: 走位的 z（**世界坐标**，米）
    :param facing: 朝向（**弧度**）；`None` = 该帧**无法解算**（**不用 0 冒充**）
    """

    x: float
    z: float
    facing: float | None


@dataclass(frozen=True, slots=True)
class RootTrack:
    """**一个成员**的 root 轨（走位 + 朝向）。

    :param member_id: 成员 id
    :param start_index: 该轨在**全局帧序列**中的起始帧（`tracks[].start_index`）——
        **与朝向登记同一套基准**（`AGENTS.md` §3.3）
    :param samples: 逐帧的 root 采样（长度 = 轨长）
    :param source: 走位来源（`pixel_proxy` / `manual`）
    :param warnings: 告警记录
    """

    member_id: str
    start_index: int
    samples: tuple[RootSample, ...]
    source: FormationSource
    warnings: tuple[FormationWarning, ...] = ()

    @property
    def frame_count(self) -> int:
        """轨长（帧数）。"""
        return len(self.samples)

    def global_frame_range(self) -> tuple[int, int]:
        """该轨覆盖的**全局帧区间**（`[start, end)`，**半开**）。

        :returns: （起始全局帧号, 结束全局帧号）
        """
        return (self.start_index, self.start_index + len(self.samples))

    def to_track_spec(self, *, data: str) -> dict[str, object]:
        """转成**包内** `choreo.tracks[]` 的一项（root 轨的**六**个字段）。

        ⚠️ **无 `skeleton`** —— schema 对 `kind == "root"` 明确**禁止**该字段
        （给了就**非法**）→ root 轨**只带 member_id**（名字 / role 在 `choreo.members[]`）。

        :param data: `.bin` 的**包内相对路径**
        :returns: 轨道记录字典
        """
        return {
            "member_id": self.member_id,
            "kind": "root",
            "root_format": ROOT_TRACK_FORMAT,
            "root_layout": ROOT_TRACK_LAYOUT,
            "data": data,
            "start_index": self.start_index,
        }


def root_from_hips(world_frame: Sequence[WorldJoint]) -> tuple[float, float, float]:
    """**root = 髋部在地面上的水平投影**（`root.y = 0`）。

    ```text
    root = (world_hips.x, 0.0, world_hips.z)
    ```

    ⚠️ **输入是【世界坐标】**（**已经乘过 `scale`**）→ **不许**再乘一次 `scale`
    （走位与骨架**不同尺度** → 队形图里高矮不一 → **不报错**）。
    ⚠️ **不许**拿**缩放前**的局部坐标当走位。

    ⚠️ **口径（第四十八轮 AT6 裁决）**：本函数是**读侧** —— 它把**已经世界化**的一帧里
    `hips` 关节的坐标**投影到地面**；它**不是**走位（root）的**生产者**
    （走位由**像素代理 / 人工标注**产出，见 `pixel_proxy_root` / `build_root_track`）。

    ⚠️ **回灌禁令**：**不许**把本函数的产出再喂回 `transform.to_world(root=…)` ——
    `to_world` 的公式是 `world = root + scale × local` → 它的 `root` **必须**已经是
    **世界坐标** → 回灌 = **重复施加权**：每步偏移 = `scale × 局部 hips 偏移`
    （**cm 级**）→ **连续两次累计位移加倍 → 不幂等**（`AGENTS.md` §3.1 / §9）。

    :param world_frame: 一帧的**世界坐标**关节（顺序 = `JOINT_NAMES`；`None` = 该关节缺失）
    :returns: `(x, 0.0, z)` —— 该帧的髋部在地面上的水平投影（**世界坐标**）
    :raises FormationError: 关节数不对 / `hips` 缺失时
    """
    if len(world_frame) != len(JOINT_NAMES):
        raise FormationError(
            f"世界坐标帧的关节数必须是 {len(JOINT_NAMES)}，收到 {len(world_frame)}"
        )
    hips = world_frame[_HIPS_INDEX]
    if hips is None:
        raise FormationError("hips 缺失 → 无法推导 root（该帧的髋部没有有效读数）")
    return (hips[0], 0.0, hips[2])


def pixel_proxy_root(
    pixel_x: float,
    pixel_y: float,
    *,
    stage_x_range: tuple[float, float] = STAGE_X_RANGE_M,
    stage_z_range: tuple[float, float] = STAGE_Z_RANGE_M,
) -> tuple[float, float]:
    """**单人像素代理** → 舞台坐标的走位（米）。

    ⚠️ **符号不能想当然**（方案 §5.5.4）：统一从「材料帧 +X = 图像右方向」推出，
    **不要**凭「左 / 右」直觉写符号：

    ```text
    x = lerp(stage_x_range, normalize(pixel_x))     图像右 = 材料帧的 +X
    z = lerp(stage_z_range, normalize(pixel_y))     图像下 = 材料帧的 +Z
    ```

    * `pixel_x` = 髋部在**图像**中的横坐标（**向右为正**，归一化到 [0, 1]）；
    * `pixel_y` = 纵坐标（**向下为正**，归一化到 [0, 1]）。

    ⚠️ **py 编码的是画面高度、不是深度** —— 「越靠后越靠上」只是**固定机位**下的近似；
    换机位 / 变焦 / 俯拍 / 镜头跟随**立即失效**（深度方向走位失真，**且不报错**）。

    :param pixel_x: 图像横坐标（归一化到 [0, 1]；向右为正）
    :param pixel_y: 图像纵坐标（归一化到 [0, 1]；向下为正）
    :param stage_x_range: 舞台的横向范围（米）
    :param stage_z_range: 舞台的纵深范围（米）
    :returns: `(x, z)`（米）
    :raises FormationError: 坐标不在 [0, 1] 时
    """
    if not (0.0 <= pixel_x <= 1.0) or not (0.0 <= pixel_y <= 1.0):
        raise FormationError(f"像素代理的坐标必须归一化到 [0, 1]，收到 ({pixel_x}, {pixel_y})")
    return (_lerp(stage_x_range, pixel_x), _lerp(stage_z_range, pixel_y))


def build_root_track(
    *,
    member_id: str,
    roots: Sequence[tuple[float, float]],
    facings: Sequence[float | None],
    source: FormationSource,
    start_index: int = 0,
) -> RootTrack:
    """装配**一个成员**的 root 轨（x, z, facing 三元组序列 + `start_index`）。

    ⚠️ **roots 是【世界坐标】**（米，**已经乘过 `scale`**）→ 本模块**不碰** `scale`。
    ⚠️ **facings 来自 T15 的消歧结果**（**弧度**）—— 与 full 轨的 facing **同源同值**，
    但**落位不同**（root 轨 = **stride 3** 的第 3 个 float；full 轨 = stride 77 的第 77 个）。
    ⚠️ **`start_index` 是【全局帧基准】** —— 与朝向登记**同一套**（`AGENTS.md` §3.3）。
    ⚠️ **不旋 root**：`stage_rotation` 属 **T17**。

    :param member_id: 成员 id
    :param roots: 逐帧的走位 `(x, z)`（**世界坐标**，米）
    :param facings: 逐帧的朝向（**弧度**；`None` = 该帧**无法解算**）
    :param source: 走位来源（`pixel_proxy` / `manual`）
    :param start_index: 该轨在**全局帧序列**中的起始帧（缺省 0）
    :returns: root 轨
    :raises FormationError: 长度不一致 / `start_index` 为负 / 来源未知 / 轨长为 0 时
    """
    if len(roots) != len(facings):
        raise FormationError(
            f"走位与朝向的帧数不一致：{len(roots)} 个走位 vs {len(facings)} 个朝向"
        )
    if start_index < 0:
        raise FormationError(f"start_index 必须是非负的全局帧偏移：{start_index!r}")
    if source not in (PIXEL_PROXY_SOURCE, MANUAL_SOURCE):
        raise FormationError(f"未知的走位来源：{source!r}")
    if not roots:
        raise FormationError("root 轨至少要有一帧（轨长为 0 = 数据损坏）")

    samples: list[RootSample] = []
    missing_facing: list[int] = []
    for index, (root, facing) in enumerate(zip(roots, facings, strict=True)):
        samples.append(RootSample(x=root[0], z=root[1], facing=facing))
        if facing is None:
            missing_facing.append(index)

    warnings: list[FormationWarning] = []
    if missing_facing:
        warnings.append(
            FormationWarning(
                code="facing_unavailable",
                message=(
                    f"{len(missing_facing)} 帧的朝向**无法解算** → root 轨的该帧 facing 为空"
                    "（**不用 0 冒充**）"
                ),
                frame_indices=tuple(missing_facing),
            )
        )

    return RootTrack(
        member_id=member_id,
        start_index=start_index,
        samples=tuple(samples),
        source=source,
        warnings=tuple(warnings),
    )


def _lerp(span: tuple[float, float], ratio: float) -> float:
    """把 [0, 1] 的比例线性映射到一段区间。

    :param span: 区间（下界, 上界）
    :param ratio: 比例（0 ~ 1）
    :returns: 映射后的值
    """
    low, high = span
    return low + (high - low) * ratio
