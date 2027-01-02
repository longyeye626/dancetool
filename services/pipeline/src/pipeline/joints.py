"""33 → 19 关节映射 + 坐标轴映射（阶段 ② · T13 · `pipeline/joints.py`）。

对应方案 §5.5 处理管线 **④ 姿态** 的「**映射**」部分与 §5.5.1 的「33 点 → 19 关节映射」表。

**职责边界（避免与 T14 / T15 / T17 重叠）**：

* **本模块负责**：33 → 19 的**映射表**（**唯一一处**）、**派生关节**（确定性）、
  **置信度 / 可见性标记**、**坐标轴映射常量**；
* **本模块不负责**：身高归一化（P95）与脚着地假设（**T14**）、180° 时序消歧（**T15**）、
  舞台整帧旋转（**T17**）。

**规格依据**：`AGENTS.md` §3.1（右手系 / `+X` = 角色左手方向）、§3.2（19 个语义关节、
顺序固定）、§9（左右语义只在 BlazePose 索引映射一处定义）；`实施方案.md` §5.5.1
（BlazePose `worldLandmarks` 的原始约定 + 33 → 19 映射表）、§9.2.1（参考姿态）。

**三条硬口径**：

0. ⚠️ **本模块是坐标轴映射的「唯一施加点」**（第四十四轮 **AQ2**）：
   BlazePose → 本项目坐标系的轴映射**只在这里做一次**（`MP_TO_PROJECT_AXIS` + `_map_point`）
   → 下游（**T14 的 `transform.py`**：归一化 / 接地 / 世界化）**只消费**已转换的坐标，
   **不再翻轴**。⚠️ 再翻一次 = `y` 回「向下」、`z` 回「远离相机」→ **画面上下颠倒 + 深度反向**
   （左右看着仍对）→ **不报错**。
1. **坐标轴映射只有一处**（`MP_TO_PROJECT_AXIS`）：BlazePose `worldLandmarks` 是
   「原点 = 髋部中点、`+Y` = **向下**、`+Z` = **远离相机**、`+X` = 图像右方向」；
   本项目是「`+Y` = 向上、`+Z` = 朝向镜头、`+X` = 图像右方向
   （**参考姿态**下 = 角色左手方向）」→ **y 取反、z 取反、x 不取反**
   （方案 §5.5.1 的第 1 ~ 3 步）。
   ⚠️ **x 不取反**是审计 **D1** 的整改结论：左右语义由 MP 的 landmark 编号
   （**自带解剖学左右**）携带，**不靠符号翻转**。
2. **左右语义只在 `DIRECT_MP_INDICES` 一处定义**（`AGENTS.md` §9 点名）：
   本模块**任何其它地方都不再解释一次** `l_` / `r_` 的来历。
3. **派生关节必须确定性**：同样的输入 → **逐位相同**（纯算术；不依赖字典遍历序、
   不用随机、不读时钟）。

**依赖**：**无**（本模块**不 import mediapipe**）→ 映射 / 派生 / 坐标 / 朝向公式
**全部可离线单测**。
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, TypeAlias

__all__ = [
    "DERIVED_JOINTS",
    "DERIVED_ORDER",
    "DIRECT_MP_INDICES",
    "JOINT_NAMES",
    "JOINT_PARENTS",
    "JOINT_ROLES",
    "MP_LANDMARK_COUNT",
    "MP_TO_PROJECT_AXIS",
    "NECK_RATIO",
    "JointFrame",
    "JointReading",
    "MpLandmark",
    "Vec3",
    "facing_from_shoulders",
    "hold_missing_frames",
    "map_frame",
]

#: 三维坐标（元）。
Vec3: TypeAlias = tuple[float, float, float]

#: BlazePose `worldLandmarks` 的 landmark 数（**固定 33**；方案 §5.5.1）。
MP_LANDMARK_COUNT: Final[int] = 33

#: 本项目的 **19 个语义关节**（**顺序固定** = `AGENTS.md` §3.2 的枚举顺序）。
#:
#: ⚠️ **顺序即契约**：包内 `skeleton.joint_names` 与 `.bin` 的帧内偏移都按它排
#: （`AGENTS.md` §3.3 的 stride 77 = 19×3 + 19 + 1）→ **改顺序 = 改契约**。
JOINT_NAMES: Final[tuple[str, ...]] = (
    "hips",
    "spine",
    "chest",
    "neck",
    "head",
    "l_shoulder",
    "l_elbow",
    "l_wrist",
    "r_shoulder",
    "r_elbow",
    "r_wrist",
    "l_hip",
    "l_knee",
    "l_ankle",
    "l_toe",
    "r_hip",
    "r_knee",
    "r_ankle",
    "r_toe",
)

#: **坐标轴映射常量（唯一真相源）**：BlazePose `worldLandmarks` → 本项目坐标系。
#:
#: | 轴 | BlazePose 原始约定 | 本项目 | 符号 |
#: |---|---|---|---|
#: | `x` | 图像右方向 | 图像右方向（参考姿态下 = 角色左手方向） | **+1（不取反）** |
#: | `y` | **向下** | **向上** | **−1** |
#: | `z` | **远离相机** | **朝向镜头** | **−1** |
#:
#: ⚠️ **`x` 不取反**（方案 §5.5.1 第 3 步 / 审计 **D1**）：上一版靠「翻 X」来编码左右，
#: 那只在左手系下成立 → 改成右手系（`+X` = 左手）后必须**去掉那个翻转**，
#: 否则整个动画相对源视频**镜像**（**不报错**）。
#: ⚠️ `+Z` 的表述按审计 **D7**：MP 的 `+Z` = **远离**相机 → 取反后 `+Z` = 朝向镜头；
#: `+Z` **不是**舞台前方（舞台前方由 `stage_rotation` 标定，§3.1）。
MP_TO_PROJECT_AXIS: Final[Mapping[str, float]] = MappingProxyType(
    {
        "x": 1.0,
        "y": -1.0,
        "z": -1.0,
    }
)

#: **直接取用**的关节 → BlazePose landmark 索引（**左右语义唯一定义处**）。
#:
#: ⚠️ **MP 的编号自带解剖学左右**（方案 §5.5.1 的前提）：11 = 解剖学**左**肩、
#: 12 = 解剖学**右**肩 → 转换**不需要任何机位假设**。
#: ⚠️ 本表是**唯一一处**写 MP 索引的地方 —— 别处一律用**语义关节名**。
#:
#: | 关节 | MP 索引 | 取法与理由 |
#: |---|---|---|
#: | `head` | **0** | MP **鼻尖**（审计 **D3**），配套头顶补偿 0.15 m |
#: | `l_shoulder` / `r_shoulder` | **11 / 12** | 解剖学左 / 右肩 —— 朝向公式的**唯一**输入 |
#: | `l_elbow` / `r_elbow` | **13 / 14** | 解剖学左 / 右肘 |
#: | `l_wrist` / `r_wrist` | **15 / 16** | 解剖学左 / 右腕（镜像守门断言的对象） |
#: | `l_hip` / `r_hip` | **23 / 24** | 解剖学左 / 右髋 —— `hips` 的两个来源 |
#: | `l_knee` / `r_knee` | **25 / 26** | 解剖学左 / 右膝 |
#: | `l_ankle` / `r_ankle` | **27 / 28** | 解剖学左 / 右踝 —— 接地参考点之一（§5.5.3） |
#: | `l_toe` / `r_toe` | **31 / 32** | 解剖学左 / 右 **foot_index** —— 接地看**脚趾**（**E1**） |
DIRECT_MP_INDICES: Final[Mapping[str, int]] = MappingProxyType(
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

#: **派生**关节 → 公式（方案 §5.5.1 的 33 → 19 映射表）。
#:
#: | 关节 | 公式 | 为什么这样取 |
#: |---|---|---|
#: | `hips` | `midpoint(l_hip, r_hip)` | 髋部**中心**（MP 原点也是髋部中点 → 映射后 ≈ 原点） |
#: | `chest` | `midpoint(l_shoulder, r_shoulder)` | 胸腔**中心** —— 朝向与肩向量同源 |
#: | `spine` | `0.5 * (hips + chest)` | 脊柱**中点**（**不引入新信息**） |
#: | `neck` | `chest + 0.35 * (head - chest)` | 颈点 —— 胸到头之间取 35%（经验位置） |
DERIVED_JOINTS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "hips": "midpoint(l_hip, r_hip)",
        "chest": "midpoint(l_shoulder, r_shoulder)",
        "spine": "0.5 * (hips + chest)",
        "neck": "chest + 0.35 * (head - chest)",
    }
)

#: 派生关节的**计算顺序**（**≠ 输出顺序**）：`spine` 依赖 `chest`，故 `chest` 必须先算。
#:
#: ⚠️ **固定顺序 = 确定性**：派生只允许按这张表从前往后算 → 同输入**逐位相同**。
DERIVED_ORDER: Final[tuple[str, ...]] = ("hips", "chest", "spine", "neck")

#: `neck` 沿「`chest` → `head`」的插值比例（方案 §5.5.1 的映射表）。
NECK_RATIO: Final[float] = 0.35

#: **每个关节的角色**（进包时写进 `skeleton.joint_roles`）。
#:
#: ⚠️ **19 个关节必须全部给出**（schema 的 `joint_roles.required` 列了全部 19 个）→
#: 少一个就是**非法包**。
#: ⚠️ **单一真相源**（R5 · 审计 AE5）：关节的**顺序**由 `JOINT_NAMES` 定，
#: **角色 / 父子关系**由本表定 → **不许**在别处再抄一份。
JOINT_ROLES: Final[Mapping[str, str]] = MappingProxyType(
    {
        "hips": "torso",
        "spine": "torso",
        "chest": "torso",
        "neck": "torso",
        "head": "head",
        "l_shoulder": "arm",
        "l_elbow": "arm",
        "l_wrist": "hand",
        "r_shoulder": "arm",
        "r_elbow": "arm",
        "r_wrist": "hand",
        "l_hip": "leg",
        "l_knee": "leg",
        "l_ankle": "leg",
        "l_toe": "foot",
        "r_hip": "leg",
        "r_knee": "leg",
        "r_ankle": "leg",
        "r_toe": "foot",
    }
)

#: **每个关节的父关节**（进包时写进 `skeleton.joint_parents`；`hips` 的父是 `None`）。
#:
#: ⚠️ **父关节的下标必须小于自身**（`实施方案.md` §3.2 的硬校验 ① —— 杜绝成环）→
#: 本表的每一项都满足它（单测逐条核对）。
#: ⚠️ **单一真相源**（R5 · 审计 AE5）：**不许**在别处再抄一份。
JOINT_PARENTS: Final[Mapping[str, str | None]] = MappingProxyType(
    {
        "hips": None,
        "spine": "hips",
        "chest": "spine",
        "neck": "chest",
        "head": "neck",
        "l_shoulder": "chest",
        "l_elbow": "l_shoulder",
        "l_wrist": "l_elbow",
        "r_shoulder": "chest",
        "r_elbow": "r_shoulder",
        "r_wrist": "r_elbow",
        "l_hip": "hips",
        "l_knee": "l_hip",
        "l_ankle": "l_knee",
        "l_toe": "l_ankle",
        "r_hip": "hips",
        "r_knee": "r_hip",
        "r_ankle": "r_knee",
        "r_toe": "r_ankle",
    }
)

#: 上方向（`+Y`）—— 朝向公式里的 `up`。
_UP: Final[Vec3] = (0.0, 1.0, 0.0)

#: 关节**可信**的阈值（第四十四轮 **AQ1** 写死）：`presence` **或** `visibility` **低于**它
#: 即视为该 landmark **缺失 / 不可用**。
#:
#: ⚠️ **为什么不是 `presence == 0`**（真实 MediaPipe 输出实测）：**不在画面里**的踝关节给的是
#: `presence = 3.0e-07 > 0`（**正数**）→ 按 `== 0` 判 → 在真实数据上**触发 0/4**
#: → **幻觉脚点被当成真脚** → 接地与身高归一化被污染（`scale = 1.6896` → 落地身高 **2.87 m**）
#: → **不报错**（`scale` 会写进 `.bin`）。
#: ⚠️ **0.5 = MediaPipe 的惯例阈值**（写死；改动须走 `AGENTS.md` §11）：太高 → 把「勉强可见」的
#: 真脚点也砍掉 → 接地漂移；太低 → 幻觉点混进来。
_MIN_TRUSTED_CONFIDENCE: Final[float] = 0.5


@dataclass(frozen=True, slots=True)
class MpLandmark:
    """BlazePose 的**单个** landmark（`worldLandmarks` 口径：米，原点在髋部中点）。

    ⚠️ 本模块**不 import mediapipe** → 用本 dataclass 承载输入 → 映射逻辑**完全可离线单测**。

    :param x: MP 的 x（图像右方向为正）
    :param y: MP 的 y（**向下**为正）
    :param z: MP 的 z（**远离相机**为正）
    :param visibility: 可见度（0 ~ 1）；`None` = 该模型未提供
    :param presence: 存在度（0 ~ 1）；`None` = 该模型未提供
    """

    x: float
    y: float
    z: float
    visibility: float | None = None
    presence: float | None = None


@dataclass(frozen=True, slots=True)
class JointReading:
    """**一个**语义关节在**一帧**里的读数。

    ⚠️ **缺失用 `None` 表达，绝不用 0 冒充**（`AGENTS.md` §9「不得用 0 冒充」）：
    `position is None` = 本帧**没有**这个关节的有效读数（landmark 不在画面里，
    或它的来源缺失）；这与「坐标恰好是 0」是**两件事**。

    :param position: 本项目坐标系下的坐标（米）；`None` = 缺失
    :param confidence: 置信度（0 ~ 1）；`None` = 缺失
    :param visibility: 原始可见度（0 ~ 1）；`None` = 模型未提供
    :param presence: 原始存在度（0 ~ 1）；`None` = 模型未提供
    """

    position: Vec3 | None
    confidence: float | None
    visibility: float | None
    presence: float | None


@dataclass(frozen=True, slots=True)
class JointFrame:
    """**一帧**的 19 个关节读数（顺序 = `JOINT_NAMES`）。

    :param joints: 19 条读数（顺序固定）
    """

    joints: tuple[JointReading, ...]

    def position_of(self, name: str) -> Vec3 | None:
        """取某个关节的坐标。

        :param name: 语义关节名
        :returns: 坐标（米）；缺失时 `None`
        :raises KeyError: 关节名不在 `JOINT_NAMES` 里时
        """
        return self.joints[_joint_index(name)].position

    def confidence_of(self, name: str) -> float | None:
        """取某个关节的置信度。

        :param name: 语义关节名
        :returns: 置信度（0 ~ 1）；缺失时 `None`
        :raises KeyError: 关节名不在 `JOINT_NAMES` 里时
        """
        return self.joints[_joint_index(name)].confidence


def _joint_index(name: str) -> int:
    """语义关节名 → 在 `JOINT_NAMES` 里的下标。

    :param name: 语义关节名
    :returns: 下标
    :raises KeyError: 关节名未知时
    """
    try:
        return JOINT_NAMES.index(name)
    except ValueError as exc:
        raise KeyError(f"未知的语义关节名：{name!r}") from exc


def _confidence(visibility: float | None, presence: float | None) -> float | None:
    """把「可见度 / 存在度」合成**逐关节置信度**（取更保守的那个 = `min`）。

    ⚠️ **不用 0 冒充**：两个来源都没有 → `None`（不是 0）。

    :param visibility: 可见度（0 ~ 1）或 `None`
    :param presence: 存在度（0 ~ 1）或 `None`
    :returns: 置信度（0 ~ 1）或 `None`
    """
    available = [value for value in (visibility, presence) if value is not None]
    if not available:
        return None
    return min(available)


def _map_axis(value: float, axis: str) -> float:
    """按轴映射常量做一次符号变换。

    :param value: MP 原始坐标
    :param axis: 轴名（`x` / `y` / `z`）
    :returns: 本项目坐标系下的坐标
    """
    return MP_TO_PROJECT_AXIS[axis] * value


def _map_point(landmark: MpLandmark) -> Vec3:
    """MP landmark → 本项目坐标（**只做轴映射**，不做归一化 / 平移 —— 那是 T14）。

    :param landmark: MP landmark
    :returns: 本项目坐标（米）
    """
    return (
        _map_axis(landmark.x, "x"),
        _map_axis(landmark.y, "y"),
        _map_axis(landmark.z, "z"),
    )


def _is_missing(landmark: MpLandmark) -> bool:
    """该 landmark 本帧是否**缺失 / 不可信**（第四十四轮 **AQ1** 的判据）。

    **判据**：`presence` **或** `visibility` **< 0.5** → 缺失。
    ⚠️ **不是 `presence == 0`** —— 真实输出里不在画面里的踝关节给的是 `3.0e-07 > 0`
    （详见 `_MIN_TRUSTED_CONFIDENCE` 的注释）。
    ⚠️ 模型**没给**这两个信号（`None`）→ **不判缺失**（无从判断 → 保留坐标）。

    :param landmark: MP landmark
    :returns: 缺失时为 `True`
    """
    for value in (landmark.presence, landmark.visibility):
        if value is not None and value < _MIN_TRUSTED_CONFIDENCE:
            return True
    return False


def _read_direct(landmark: MpLandmark) -> JointReading:
    """读一个**直接取用**的关节。

    :param landmark: MP landmark
    :returns: 关节读数
    """
    if _is_missing(landmark):
        return JointReading(
            position=None,
            confidence=None,
            visibility=landmark.visibility,
            presence=landmark.presence,
        )
    return JointReading(
        position=_map_point(landmark),
        confidence=_confidence(landmark.visibility, landmark.presence),
        visibility=landmark.visibility,
        presence=landmark.presence,
    )


def _midpoint(first: Vec3, second: Vec3) -> Vec3:
    """两点的中点。

    :param first: 第一个点
    :param second: 第二个点
    :returns: 中点
    """
    return (
        (first[0] + second[0]) * 0.5,
        (first[1] + second[1]) * 0.5,
        (first[2] + second[2]) * 0.5,
    )


def _mix(base: Vec3, tip: Vec3, ratio: float) -> Vec3:
    """从 `base` 朝 `tip` 走 `ratio` 的位置。

    :param base: 起点
    :param tip: 终点
    :param ratio: 比例（0 ~ 1）
    :returns: 插值点
    """
    return (
        base[0] + ratio * (tip[0] - base[0]),
        base[1] + ratio * (tip[1] - base[1]),
        base[2] + ratio * (tip[2] - base[2]),
    )


def _derive(name: str, resolved: Mapping[str, JointReading]) -> JointReading:
    """算一个**派生**关节。

    ⚠️ **来源缺失即缺失**：只要有一个来源关节缺失 → 派生关节**也是缺失**
    （`position = None`）—— 宁可缺，**不拿半个身子冒充整个人**。

    ⚠️ **置信度取来源的最小值**：派生关节的可信度**不会高于**它最弱的那个来源。

    :param name: 派生关节名
    :param resolved: 已算好的关节读数（**直接**的 + **先算完的派生**的）
    :returns: 关节读数
    """
    if name == "hips":
        sources = ("l_hip", "r_hip")
    elif name == "chest":
        sources = ("l_shoulder", "r_shoulder")
    elif name == "spine":
        sources = ("hips", "chest")
    elif name == "neck":
        sources = ("chest", "head")
    else:
        raise KeyError(f"不是派生关节：{name!r}")

    readings = [resolved[source] for source in sources]
    if any(reading.position is None for reading in readings):
        return JointReading(position=None, confidence=None, visibility=None, presence=None)

    positions = [reading.position for reading in readings]
    assert all(position is not None for position in positions)
    if name in ("hips", "chest", "spine"):
        position = _midpoint(positions[0], positions[1])
    else:
        position = _mix(positions[0], positions[1], NECK_RATIO)

    confidences = [reading.confidence for reading in readings]
    available = [value for value in confidences if value is not None]
    return JointReading(
        position=position,
        confidence=min(available) if available else None,
        visibility=None,
        presence=None,
    )


def map_frame(landmarks: Sequence[MpLandmark]) -> JointFrame:
    """把**一帧**的 33 个 BlazePose landmark 映射成**本项目的 19 个语义关节**。

    **流程（固定顺序 → 确定性）**：

    1. **轴映射**（`MP_TO_PROJECT_AXIS`）→ 本项目坐标系；
    2. **直接取用**的 15 个关节（`DIRECT_MP_INDICES`）；
    3. **派生**的 4 个关节（`DERIVED_JOINTS`，按 `DERIVED_ORDER` 依次算）。

    ⚠️ **先翻轴、后派生**（而不是反过来）：两种顺序在数学上等价（符号翻转是线性的），
    但**浮点末位不一定相同** → 固定一种顺序 → 同输入**逐位相同**。

    :param landmarks: **33** 个 MP landmark（顺序 = MP 的编号顺序）
    :returns: 一帧的 19 个关节读数（顺序 = `JOINT_NAMES`）
    :raises ValueError: landmark 数量不是 33 时
    """
    if len(landmarks) != MP_LANDMARK_COUNT:
        raise ValueError(
            f"BlazePose landmark 数量必须是 {MP_LANDMARK_COUNT}，收到 {len(landmarks)}"
        )

    direct: dict[str, JointReading] = {}
    for name in JOINT_NAMES:
        mp_index = DIRECT_MP_INDICES.get(name)
        if mp_index is None:
            continue
        direct[name] = _read_direct(landmarks[mp_index])

    # 派生：**按依赖顺序**依次算（`spine` 依赖 `chest`，故 `chest` 必须先算）。
    resolved: dict[str, JointReading] = dict(direct)
    for name in DERIVED_ORDER:
        resolved[name] = _derive(name, resolved)

    readings: list[JointReading] = []
    for name in JOINT_NAMES:
        reading = resolved.get(name)
        if reading is None:
            raise KeyError(f"关节 {name!r} 既不在直接表也不在派生表里（映射表漏了）")
        readings.append(reading)
    return JointFrame(joints=tuple(readings))


def _cross(first: Vec3, second: Vec3) -> Vec3:
    """叉积。

    :param first: 第一个向量
    :param second: 第二个向量
    :returns: 叉积
    """
    return (
        first[1] * second[2] - first[2] * second[1],
        first[2] * second[0] - first[0] * second[2],
        first[0] * second[1] - first[1] * second[0],
    )


def facing_from_shoulders(l_shoulder: Vec3, r_shoulder: Vec3) -> float:
    """由**肩向量**解算朝向（弧度；0 = `+Z`，俯视逆时针为正）。

    **公式**（方案 §5.5.1，审计 **D1**）：

    ```text
    leftVec = l_shoulder - r_shoulder      （解剖学左方向）
    forward = normalize(cross(leftVec, up))  （up = (0,1,0)）
    facing  = atan2(forward.x, forward.z)
    ```

    ⚠️ **必须是 `cross(leftVec, up)`**：右手系里「左 × 上 = 正前方」。
    写成 `cross(rightVec, up)`（上一版的旧坐标系写法）→ **facing 整体差 180°**
    **且不报错**（§9 陷阱清单点名）。

    ⚠️ 本函数**只解几何朝向**：180° 时序消歧与连续性约束属 **T15** 的
    `pipeline/facing.py` —— 那一棒**复用本函数**，**不得另写一份叉积**。

    :param l_shoulder: 解剖学**左**肩坐标（米）
    :param r_shoulder: 解剖学**右**肩坐标（米）
    :returns: 朝向（弧度）
    :raises ValueError: 肩向量退化（左右肩重合 / 与上方向平行）时
    """
    left_vec = (
        l_shoulder[0] - r_shoulder[0],
        l_shoulder[1] - r_shoulder[1],
        l_shoulder[2] - r_shoulder[2],
    )
    forward = _cross(left_vec, _UP)
    norm = math.sqrt(forward[0] ** 2 + forward[1] ** 2 + forward[2] ** 2)
    if norm <= 1e-12:
        raise ValueError(
            f"肩向量退化，无法解算朝向（left = {left_vec!r}）：左右肩重合或与上方向平行"
        )
    return math.atan2(forward[0] / norm, forward[2] / norm)


def hold_missing_frames(
    frames: Sequence[JointFrame],
) -> tuple[tuple[JointFrame, ...], tuple[int, ...]]:
    """**没检出人**的帧 → 沿用**相邻有效帧**的姿态，**置信度写 0**。

    ⚠️ **为什么要有它**（真实素材实测 · 2027-01-02）：真实舞蹈视频**必然**有检测丢帧
      （片头没有人、遮挡、运动模糊、手脚出画）→ 原先的口径是「缺 hips 的帧 → 整份素材作废」
      → **任何真实视频都做不出包**（只在合成夹具上跑通过的典型）。

    ⚠️ **沿用的是「坐标」，标记的是「不可信」**：坐标**照抄**相邻有效帧，
      但**每个关节的置信度写 0.0** → 数据自身就标着「这一帧不是新鲜读数」
      → 渲染端的低置信度降级（`omitLowConfidenceJoints`）照常生效
      → **不许**把它当成「正常帧」。

    ⚠️ **不许拿 0 冒充**：坐标**不是** 0（0 在本项目里表示「缺失」）→ 这里给的是
      **上一帧的真实坐标**，只是**标记**为不可信。

    ⚠️ **首尾的口径**：中间的缺帧沿用**上一**个有效帧；**开头**的缺帧（还没有上一帧）
      沿用**下一个**有效帧；整段都没有有效帧 → **原样返回**（上层据此明确报错，**不编数据**）。

    :param frames: 逐帧的关节读数
    :returns: （沿用后的逐帧 · 被沿用的帧号清单）
    """

    def has_pose(frame: JointFrame) -> bool:
        """本帧**有没有**任何关节的读数。"""
        return any(reading.position is not None for reading in frame.joints)

    def as_held(source: JointFrame) -> JointFrame:
        """把一帧变成「沿用」：坐标照抄，**置信度写 0**。"""
        return JointFrame(
            joints=tuple(
                JointReading(
                    position=reading.position,
                    confidence=0.0 if reading.position is not None else None,
                    visibility=reading.visibility,
                    presence=reading.presence,
                )
                for reading in source.joints
            )
        )

    valid_indices = [index for index, frame in enumerate(frames) if has_pose(frame)]
    if not valid_indices:
        # ⚠️ **整段都没有有效帧** → **不编数据**（原样返回，由上层明确报错）。
        return tuple(frames), ()

    first_valid = valid_indices[0]
    filled: list[JointFrame | None] = []
    held: list[int] = []
    previous: JointFrame | None = None
    for index, frame in enumerate(frames):
        if has_pose(frame):
            filled.append(frame)
            previous = frame
            continue
        held.append(index)
        if previous is not None:
            filled.append(as_held(previous))
        else:
            # ⚠️ **开头缺帧**：还没有「上一帧」→ 留给下面的**向后填**。
            filled.append(None)
    # ⚠️ **向后填**：开头的缺帧沿用**第一个**有效帧。
    for index in range(first_valid):
        filled[index] = as_held(frames[first_valid])
    assert all(frame is not None for frame in filled)
    return tuple(frame for frame in filled if frame is not None), tuple(held)
