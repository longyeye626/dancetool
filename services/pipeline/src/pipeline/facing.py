"""朝向解算 + 180° 时序消歧 + 消歧帧登记（阶段 ② · T15 · `pipeline/facing.py`）。

对应方案 §5.5 处理管线的 **⑧ 朝向** 与 §5.5.1 的**不变式 ⑧**。

**职责边界（不与 T14 / T16 / T17 重叠）**：

* **本模块负责**：逐帧**肩向量**几何朝向（**复用** `pipeline.joints.facing_from_shoulders()`）、
  **180° 时序消歧**（确定性 DP）、**消歧帧登记**（`annotations.facing_overrides` 的四字段口径）、
  **8 点方位**（**度域**算）、**不变式 ⑧ 自检**；
* **本模块不负责**：舞台整帧旋转（**T17** —— `stage_rotation`）· 走位 / root 轨迹（**T16**）·
  归一化 / 接地 / 世界化（**T14**）· 节拍（**不读 `beats.py` 的任何产物**）。

**五条硬口径**：

1. **必须复用** `pipeline.joints.facing_from_shoulders()` —— **不许另写一份叉积**
   （写成 `cross(rightVec, up)` → `facing` **整体差 180°**，**不报错**；`AGENTS.md` §9 点名）。
2. **8 点方位在度域算**（deg → tcw → floor）—— 弧度域的 naive `round` 在扇区边界
   **差一整个扇区**且**不报错**（`AGENTS.md` §9 / 方案 §4.2 的「计算域必须写死」）。
3. **180° 时序消歧必做**：肩向量解出来的 `facing` **天然有 180° 二义性**
   （模型把左右**标签**认反 → 肩向量取反 → `facing` 差 π）→ **不许**只靠单帧几何。
4. **消歧帧必须登记**（`reason = temporal_disambig`、**带 `member_id`**）——
   这些帧的 `facing` **故意** ≠ `cross(l−r, up)` → **不登记则不变式 ⑧ 必然假红**。
5. **登记用【全局帧号】**（第四十六轮 AS1）—— 包内登记的语义是**绝对秒**，
   而这个「秒」**必须**由**全局帧号**换算（`秒 = 全局帧号 / fps`，
   `全局帧号 = tracks[].start_index + 段内局部下标`）→ `start_index > 0` 的成员
   **必须**先加偏移，否则登记落在**错误的时间窗** → 不变式 ⑧ 跳过**错误的帧**。

**依赖**：**无**（只 import `pipeline.joints`）→ 全部逻辑**可离线单测**。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from pipeline.joints import JointFrame, facing_from_shoulders

__all__ = [
    "DISAMBIGUATION_REASON",
    "FACING_8_LABELS",
    "FACING_OVERRIDE_REASONS",
    "FacingError",
    "FacingOverride",
    "FacingTrack",
    "FacingWarning",
    "angular_distance",
    "assert_facing_invariant",
    "check_facing_invariant",
    "covered_frames",
    "facing_index",
    "facing_to_points",
    "geometric_facing",
    "normalize_facing",
    "resolve_facing",
]

#: 8 点方位文案（**舞者口径**：1 正前 / 2 前右 / 3 右 / 4 后右 / 5 后 / 6 后左 / 7 左 / 8 前左）。
#:
#: ⚠️ **下标 0 → 1 点**；**不得**改成「观众视角」（那与舞者口径正好相反 → 8 点方位整体差 180°
#: 且**不报错**）。⚠️ 与 core 的 `FACING_8_LABELS` **逐字一致**（跨端一致性由单测守着）。
FACING_8_LABELS: Final[tuple[str, ...]] = (
    "1点",
    "2点",
    "3点",
    "4点",
    "5点",
    "6点",
    "7点",
    "8点",
)

#: 包内 `annotations.facing_overrides[].reason` 的**三个合法取值**（与 schema 的枚举一致）。
FACING_OVERRIDE_REASONS: Final[tuple[str, ...]] = (
    "manual_flip",
    "manual_point",
    "temporal_disambig",
)

#: 管线第 ⑧ 步产出的**消歧帧**登记原因（`reason`）。
DISAMBIGUATION_REASON: Final[str] = "temporal_disambig"

#: 夹角比较的**默认容差**（弧度）—— 浮点误差量级（1e-12 ~ 1e-15）。
_DEFAULT_TOLERANCE: Final[float] = 1e-9

#: **过度登记**校验的容差（弧度）—— 「消歧帧的 facing 与几何值之差 ≈ π」的判定带。
#:
#: ⚠️ 比 `_DEFAULT_TOLERANCE` 宽一档：消歧后的 facing 是 `normalize(几何值 + π)`，
#: 与几何值之间的夹角**恒为 π**（模浮点误差）→ 这里只需要判「是不是 π」，
#: 不需要判「是不是逐位相等」。
_DISAMBIGUATION_PI_TOLERANCE: Final[float] = 1e-6

#: **人工覆盖**的原因（与 `temporal_disambig` 分开处理）。
#:
#: ⚠️ 这两条**不适用**「差 ≈ π」的校验：8 点离散覆盖（`manual_point`）的差值本就不该是 π。
_MANUAL_REASONS: Final[frozenset[str]] = frozenset({"manual_flip", "manual_point"})


class FacingError(RuntimeError):
    """朝向解算的输入**不满足硬约束**（**明确报错**，不静默降级）。"""


@dataclass(frozen=True, slots=True)
class FacingWarning:
    """一条**降级 / 告警**记录（**不许**静默通过）。

    :param code: 机器可读的代号（如 `shoulders_unavailable`）
    :param message: 人读的中文说明
    :param frame_indices: 涉及的帧号（可空）
    """

    code: str
    message: str
    frame_indices: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class FacingOverride:
    """一条**朝向覆盖记录**（包内 `annotations.facing_overrides` 的一项）。

    ⚠️ **正好四个字段**（schema 的 `facing_override` 是 `additionalProperties: false`）
    → **不许**加第五个字段（那是**数据契约变更**，要走 `AGENTS.md` §11）。

    :param member_id: 成员 id（**按成员**登记 —— `facing` 是逐成员逐帧的量）
    :param start: 区间起始（**秒**，**闭**）
    :param end: 区间结束（**秒**，**开** —— 与 core 的半开区间语义一致）
    :param reason: 覆盖原因（`FACING_OVERRIDE_REASONS` 之一）
    """

    member_id: str
    start: float
    end: float
    reason: str

    def __post_init__(self) -> None:
        """校验字段（原因枚举 / 区间非空非倒置）。

        :raises FacingError: 原因不在枚举里 / 区间为空或倒置时
        """
        if self.reason not in FACING_OVERRIDE_REASONS:
            raise FacingError(
                f"未知的覆盖原因：{self.reason!r}（合法值：{FACING_OVERRIDE_REASONS}）"
            )
        if not self.start < self.end:
            raise FacingError(f"覆盖区间为空或倒置：[{self.start}, {self.end})")

    def to_dict(self) -> dict[str, object]:
        """转成**包内**的记录字典（**正好四个字段**）。

        :returns: 记录字典
        """
        return {
            "member_id": self.member_id,
            "start": self.start,
            "end": self.end,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class FacingTrack:
    """一段素材（**一个成员**）的朝向解算结果。

    :param member_id: 成员 id
    :param fps: 帧率（`choreo.fps`）—— **帧 → 秒**的换算依据
    :param facings: 逐帧朝向（**弧度**；`None` = 该帧**无法解算**）
    :param overrides: 消歧帧登记（`annotations.facing_overrides` 的口径）
    :param start_index: 该轨在**全局帧序列**中的起始帧（`tracks[].start_index`）——
        登记的秒值由**全局帧号**换算（见 `resolve_facing`）
    :param warnings: 降级 / 告警记录
    """

    member_id: str
    fps: int
    facings: tuple[float | None, ...]
    overrides: tuple[FacingOverride, ...] = ()
    start_index: int = 0
    warnings: tuple[FacingWarning, ...] = ()

    @property
    def frame_count(self) -> int:
        """帧数。"""
        return len(self.facings)

    def to_overrides(self) -> list[dict[str, object]]:
        """把登记转成**包内**的记录列表（给 T18 组装用）。

        :returns: 记录字典列表
        """
        return [item.to_dict() for item in self.overrides]


def normalize_facing(radians: float) -> float:
    """把角度归一化到 **(-π, π]**（与 core 的 `normalizeFacing` **同口径**）。

    ⚠️ **半开区间的方向别搞反**：目标是 `(-π, π]` → **-π 要归到 +π**，+π 保持 +π。

    :param radians: 角度（**弧度**）
    :returns: 归一化后的角度（**弧度**，落在 `(-π, π]`)
    """
    two_pi = math.pi * 2.0
    result = radians - two_pi * math.floor((radians + math.pi) / two_pi)
    if result <= -math.pi:
        result += two_pi
    if result > math.pi:
        result -= two_pi
    return result


def angular_distance(first: float, second: float) -> float:
    """两个朝向角之间的**最小夹角**（**弧度**，落在 [0, π]）。

    :param first: 第一个角（**弧度**）
    :param second: 第二个角（**弧度**）
    :returns: 夹角（**弧度**）
    """
    return abs(normalize_facing(first - second))


def facing_index(facing: float) -> int:
    """朝向角（**弧度**）→ 8 点方位序号（**下标 0 → 1 点**）。

    ⚠️ **唯一允许的实现 = 度域 + floor**（`AGENTS.md` §9 / 方案 §4.2 的「计算域必须写死」）：

    ```text
    deg = facing × 180 / π
    tcw = ((−deg mod 360) + 360) mod 360
    idx = floor((tcw + 22.5) / 45) mod 8
    ```

    ⚠️ **不得**在弧度域算：`π/8` / `π/4` **不是二进制精确值** → naive `round`
    在扇区边界会**差一整个扇区**，且**不报错**。
    ⚠️ **舞者口径**（R12）：**3 点 = 角色右手** / **7 点 = 角色左手**。

    :param facing: 朝向角（**弧度**，绕 Y 轴；0 = +Z，正值 = 俯视逆时针）
    :returns: 方位序号 0 ~ 7（0 → 1 点）
    """
    degrees = facing * 180.0 / math.pi
    clockwise = ((-degrees % 360.0) + 360.0) % 360.0
    return math.floor((clockwise + 22.5) / 45.0) % 8


def facing_to_points(facing: float) -> str:
    """朝向角（**弧度**）→ 8 点方位文案（`FACING_8_LABELS` 之一）。

    ⚠️ **唯一实现路径** = `FACING_8_LABELS[facing_index(...)]` —— 不许有第二条路径
    （两条路径会分叉 → 同一个角度给出不同点位，且**不报错**）。

    :param facing: 朝向角（**弧度**）
    :returns: 8 点方位文案（如 `1点`）
    """
    return FACING_8_LABELS[facing_index(facing)]


def _solve_geometric(frame: JointFrame) -> tuple[float | None, str]:
    """单帧的**几何朝向** + **肩的状态**（内部实现）。

    **肩的状态**有三种：

    * `"ok"` —— 肩齐全且肩向量不退化 → 解算出朝向；
    * `"missing"` —— 肩**缺失**（低置信 / 不在画面里）→ 该帧**无法解算**；
    * `"degenerate"` —— 肩**存在但退化**（左右肩重合 / 与上方向平行）
      → 该帧**无法解算**。

    ⚠️ **退化 ≠ 缺失，但两者都「不许拿 0 冒充」**（`AGENTS.md` §9）——
    拿 0 冒充 = 渲染端画出一个**朝 +Z 的假人偶**，**且不报错**（审计 AS7）。

    :param frame: 一帧的关节读数（**已转换坐标**）
    :returns: （朝向或 `None`，肩的状态）
    """
    left = frame.position_of("l_shoulder")
    right = frame.position_of("r_shoulder")
    if left is None or right is None:
        return None, "missing"
    try:
        return facing_from_shoulders(left, right), "ok"
    except ValueError:
        # 肩向量退化（左右肩重合 / 与上方向平行）→ **该帧无法解算**（不拿 0 冒充）。
        # ⚠️ **不是静默吞异常**：`resolve_facing` 会把这类帧记成一条 **warning**。
        return None, "degenerate"


def geometric_facing(frame: JointFrame) -> float | None:
    """单帧的**几何朝向**（**弧度**）—— **复用** `joints.facing_from_shoulders()`。

    ⚠️ **不许另写一份叉积**（`AGENTS.md` §9 点名）：写成 `cross(rightVec, up)`
    → `facing` **整体差 180°**，且**不报错**。
    ⚠️ 肩**缺失**或**退化**时返回 `None`（**不拿 0 冒充** —— 审计 AS7）。

    :param frame: 一帧的关节读数（**已转换坐标**）
    :returns: 朝向（**弧度**）；肩**缺失**或**退化**时 `None`（该帧**无法解算**）
    """
    return _solve_geometric(frame)[0]


def resolve_facing(
    frames: Sequence[JointFrame],
    *,
    member_id: str,
    fps: int,
    start_index: int = 0,
    anchor_facing: float | None = None,
) -> FacingTrack:
    """逐帧解算朝向 + **180° 时序消歧** + **消歧帧登记**。

    **消歧的做法（确定性）**：肩向量解出来的 `facing` 有 **180° 二义性**
    （模型把左右**标签**认反 → 肩向量取反 → `facing` 差 π）。每一帧因此有**两个候选**：
    `g` 与 `g + π`。本函数用**时序连续性约束**（Viterbi：最小化相邻帧的夹角之和）
    在整段上选一条**连续**的分支：

    * **锚点**：第一个可解算的帧**默认取几何值**（不翻转）；调用方可以传
      `anchor_facing`（**弧度**）指定锚点（例如人工给的首帧朝向）；
    * **平局**：代价相同时**优先「不翻转」**（确定性，不依赖遍历序 / 随机 / 时钟）；
    * **不连续**（缺肩）的帧**跨过去**（前后两帧仍然相邻比较）。

    ⚠️ **消歧帧 = 解出来的 `facing` 与几何值差 π 的帧** → 它们**必须**登记
    （`reason = temporal_disambig`、**带 `member_id`**）——
    不登记则不变式 ⑧ 在这些帧上**必然假红**（审计 F3）。

    📌 **T17 的落点（本模块只留位置，不实现）**：舞台对齐时
    `facing_舞台 = facing_材料 + stage_rotation`（`stage_rotation` 属 **T17**；
    **本模块不许**把它折进 `facing` —— 审计 §7X.2 第 6 条）。

    📌 **登记的帧号基准（第四十六轮 AS1 写死）**：包内 `facing_overrides[].start / .end`
    的语义是**绝对秒**，而这个「秒」**必须**由**全局帧号**换算：

    ```text
    秒       = 全局帧号 / fps
    全局帧号 = start_index + 段内局部下标
    ```

    ⚠️ **`start_index > 0` 的成员（中途入场）必须先加偏移** —— 拿**段内局部下标**
    当帧号 → 登记落在**错误的时间窗** → core 读侧 `Math.round(秒 × fps)` 还原出的
    **全局**帧区间**不是**被消歧的那几帧 → 不变式 ⑧「按记录跳过」跳过**错误的帧**
    → **假红 / 假绿，且不报错**。
    ⚠️ **走位（root 轨）与朝向登记用同一套全局帧基准**（`tracks[].start_index`）。

    :param frames: 逐帧的关节读数（**已转换坐标**，顺序 = 帧序）
    :param member_id: 成员 id（**按成员**登记）
    :param fps: 帧率（`choreo.fps`）—— **帧 → 秒**的换算依据
    :param start_index: 该轨在**全局帧序列**中的起始帧（`tracks[].start_index`；缺省 0）——
        登记的秒值由**全局帧号**换算（见上文）
    :param anchor_facing: 锚点朝向（**弧度**）；`None` = 用第一个可解算帧的几何值
    :returns: 逐帧朝向 + 消歧帧登记 + warnings
    :raises FacingError: 帧率非正 / `start_index` 为负 / 整段没有一帧能解算朝向时
    """
    if fps <= 0:
        raise FacingError(f"帧率必须是正整数：{fps!r}")
    if start_index < 0:
        raise FacingError(f"start_index 必须是**非负**的全局帧偏移：{start_index!r}")

    geometric: list[float | None] = []
    missing: list[int] = []
    degenerate: list[int] = []
    for index, frame in enumerate(frames):
        value, state = _solve_geometric(frame)
        geometric.append(value)
        if state == "missing":
            missing.append(index)
        elif state == "degenerate":
            degenerate.append(index)

    valid = [index for index, value in enumerate(geometric) if value is not None]
    if not valid:
        raise FacingError("整段没有一个可解算朝向的帧（肩全部缺失 / 退化）—— 明确报错，不静默降级")

    states = _disambiguate(geometric, valid, anchor_facing)

    facings: list[float | None] = []
    for index, value in enumerate(geometric):
        if value is None:
            facings.append(None)
            continue
        resolved = normalize_facing(value)
        if states[index] == 1:
            resolved = normalize_facing(value + math.pi)
        facings.append(resolved)

    overrides = _build_overrides(
        states, valid, member_id=member_id, fps=fps, start_index=start_index
    )

    warnings: list[FacingWarning] = []
    if missing:
        warnings.append(
            FacingWarning(
                code="shoulders_unavailable",
                message=(
                    f"{len(missing)} 帧缺肩 → 该帧**无法解算朝向**（facing = None，不拿 0 冒充）"
                ),
                frame_indices=tuple(missing),
            )
        )
    if degenerate:
        warnings.append(
            FacingWarning(
                code="shoulders_degenerate",
                message=(
                    f"{len(degenerate)} 帧**肩向量退化**（左右肩重合 / 与上方向平行）"
                    " → 该帧**无法解算朝向**（facing = None，**不拿 0 冒充**）"
                ),
                frame_indices=tuple(degenerate),
            )
        )

    return FacingTrack(
        member_id=member_id,
        fps=fps,
        facings=tuple(facings),
        overrides=overrides,
        start_index=start_index,
        warnings=tuple(warnings),
    )


def _disambiguate(
    geometric: Sequence[float | None],
    valid: Sequence[int],
    anchor_facing: float | None,
) -> dict[int, int]:
    """Viterbi：整段上选一条**连续**的 180° 分支（**确定性**）。

    :param geometric: 逐帧几何朝向（`None` = 无法解算）
    :param valid: 可解算的帧号（升序）
    :param anchor_facing: 锚点朝向（**弧度**）；`None` = 用第一个可解算帧的几何值
    :returns: 帧号 → 状态（`0` = 不翻转 / `1` = 翻转）
    """
    first = valid[0]
    first_value = geometric[first]
    assert first_value is not None
    if anchor_facing is None:
        costs = [0.0, math.inf]
    else:
        anchor = normalize_facing(anchor_facing)
        costs = [
            angular_distance(anchor, normalize_facing(first_value)),
            angular_distance(anchor, normalize_facing(first_value + math.pi)),
        ]

    back: list[tuple[int, int]] = [(-1, -1)]
    for position in range(1, len(valid)):
        previous = valid[position - 1]
        current = valid[position]
        previous_value = geometric[previous]
        current_value = geometric[current]
        assert previous_value is not None and current_value is not None
        straight = normalize_facing(current_value)
        flipped = normalize_facing(current_value + math.pi)
        best = [math.inf, math.inf]
        pointer = [0, 0]
        for state in (0, 1):
            base_cost = costs[state]
            if math.isinf(base_cost):
                continue
            previous_resolved = normalize_facing(previous_value)
            if state == 1:
                previous_resolved = normalize_facing(previous_value + math.pi)
            straight_cost = base_cost + angular_distance(previous_resolved, straight)
            flipped_cost = base_cost + angular_distance(previous_resolved, flipped)
            if straight_cost < best[0]:
                best[0] = straight_cost
                pointer[0] = state
            if flipped_cost < best[1]:
                best[1] = flipped_cost
                pointer[1] = state
        costs = best
        back.append((pointer[0], pointer[1]))

    # 回溯（**平局 → 优先「不翻转」**，确定性）
    states: dict[int, int] = {}
    state = 0 if costs[0] <= costs[1] else 1
    for position in range(len(valid) - 1, -1, -1):
        frame_index = valid[position]
        states[frame_index] = state
        state = back[position][state]
    return states


def _build_overrides(
    states: dict[int, int],
    valid: Sequence[int],
    *,
    member_id: str,
    fps: int,
    start_index: int = 0,
) -> tuple[FacingOverride, ...]:
    """把**消歧帧**（状态 = 1）登记成区间（**秒**，**半开**）。

    ⚠️ **帧 → 秒的换算只在这一处发生**（与 core 的 `appendFacingOverride` 同口径）
    → 同一区间在两处算出**差一帧**的秒数 → 按秒还原帧区间时会**多跳 / 少跳一帧**。
    ⚠️ **登记用的是【全局帧号】**（第四十六轮 AS1）：`start_index > 0` 的成员
    **必须**先加偏移 —— 拿段内局部下标当帧号 → 登记落在**错误的时间窗**。

    :param states: 段内局部帧号 → 状态
    :param valid: 可解算的段内局部帧号（升序）
    :param member_id: 成员 id
    :param fps: 帧率
    :param start_index: 该轨在**全局帧序列**中的起始帧（缺省 0）
    :returns: 登记列表
    """
    overrides: list[FacingOverride] = []
    run_start: int | None = None
    last_disambiguated: int | None = None
    for frame_index in valid:
        if states.get(frame_index) == 1:
            if run_start is None:
                run_start = frame_index
            last_disambiguated = frame_index
            continue
        if run_start is not None and last_disambiguated is not None:
            overrides.append(
                _override(
                    start_index + run_start,
                    start_index + last_disambiguated + 1,
                    member_id=member_id,
                    fps=fps,
                )
            )
            run_start = None
            last_disambiguated = None
    if run_start is not None and last_disambiguated is not None:
        overrides.append(
            _override(
                start_index + run_start,
                start_index + last_disambiguated + 1,
                member_id=member_id,
                fps=fps,
            )
        )
    return tuple(overrides)


def _override(start_frame: int, end_frame: int, *, member_id: str, fps: int) -> FacingOverride:
    """造一条**消歧帧**登记（**帧 → 秒**的换算**只在这里发生**）。

    ⚠️ **本函数是 `facing.py` 里唯一一处「除以 `fps`」的地方**（第四十六轮 AS2）——
    帧 → 秒散落到多处 → 同一区间在两处算出**差一帧**的秒数 → 按秒还原帧区间时
    **多跳 / 少跳一帧** → 不变式 ⑧ 的覆盖率悄悄变低，**且不报错**。

    :param start_frame: 区间起始的**全局帧号**（**闭**）
    :param end_frame: 区间结束的**全局帧号**（**开**）
    :param member_id: 成员 id
    :param fps: 帧率
    :returns: 登记
    """
    return FacingOverride(
        member_id=member_id,
        start=start_frame / fps,
        end=end_frame / fps,
        reason=DISAMBIGUATION_REASON,
    )


def _covered_reasons(
    overrides: Sequence[FacingOverride],
    *,
    member_id: str,
    fps: int,
    frame_count: int,
    start_index: int = 0,
) -> dict[int, set[str]]:
    """被登记覆盖的**全局帧号** → **覆盖原因集合**（**按成员**；秒 → 帧）。

    ⚠️ **半开区间**：覆盖的帧区间 = `[start, end)`。
    ⚠️ **四舍五入用「半值进位」**（`floor(x + 0.5)`，与 JS 的 `Math.round` 同口径）——
    Python 内置 `round()` 是**银行家舍入**（`round(0.5) == 0`）→ 与 core **对不上**。
    ⚠️ **按成员过滤**：别的成员的登记**不得**盖住本成员的帧（多成员素材里 → **假绿**）。
    ⚠️ 还原出的帧号是**全局帧号**（`start_index` 基准）—— 与包内登记的语义一致。

    :param overrides: 登记列表
    :param member_id: 成员 id（**按成员**登记）
    :param fps: 帧率
    :param frame_count: **段内**帧数（用来裁掉越界帧）
    :param start_index: 该轨在**全局帧序列**中的起始帧（缺省 0）
    :returns: 全局帧号 → 覆盖原因集合
    """
    covered: dict[int, set[str]] = {}
    first = start_index
    last = start_index + frame_count
    for item in overrides:
        if item.member_id != member_id:
            continue
        start = math.floor(item.start * fps + 0.5)
        end = math.floor(item.end * fps + 0.5)
        for frame_index in range(max(start, first), min(end, last)):
            covered.setdefault(frame_index, set()).add(item.reason)
    return covered


def covered_frames(
    overrides: Sequence[FacingOverride],
    *,
    member_id: str,
    fps: int,
    frame_count: int,
    start_index: int = 0,
) -> frozenset[int]:
    """被登记覆盖的**全局帧号**集合（读侧口径 = core 的 `coveredFrameRanges`）。

    ⚠️ **读侧的唯一实现**（与 core 对称）：core 的写侧是 `appendFacingOverride`（帧 → 秒），
    读侧是 `coveredFrameRanges`（秒 → 帧）—— **区间语义（半开）只在这里定义一次**。
    → 下游要「这一帧被覆盖了吗」时**必须**调它，否则会**再实现一遍**
    （按闭区间实现 → 多跳一帧 → 不变式 ⑧ 的覆盖率悄悄变低，**且不报错**）。

    :param overrides: 登记列表
    :param member_id: 成员 id（**按成员**过滤）
    :param fps: 帧率
    :param frame_count: **段内**帧数（用来裁掉越界帧）
    :param start_index: 该轨在**全局帧序列**中的起始帧（缺省 0）
    :returns: 被覆盖的**全局帧号**集合
    """
    return frozenset(
        _covered_reasons(
            overrides,
            member_id=member_id,
            fps=fps,
            frame_count=frame_count,
            start_index=start_index,
        )
    )


def check_facing_invariant(
    frames: Sequence[JointFrame],
    track: FacingTrack,
    *,
    tolerance: float = _DEFAULT_TOLERANCE,
) -> tuple[str, ...]:
    """**不变式 ⑧ 自检**（方案 §5.5.1 单测 ⑧）。

    ```text
    normalize(cross(l_shoulder − r_shoulder, up)) == (sin(facing), 0, cos(facing))
    ```

    对每一帧：

    * **未被登记覆盖** → `facing` 必须等于 `joints.facing_from_shoulders()` 的结果；
    * **被登记覆盖**（`reason` ∈ 三值枚举）→ **跳过**（这些帧的 `facing`
      **故意** ≠ 几何值 —— 消歧帧就是这一类）；
    * `facing` **与几何值不同**却**没被登记** → **违规**
      （这正是「消歧帧不登记 → 不变式 ⑧ 必然假红」那条坑）；
    * ⚠️ **过度登记不得顶掉守门**（第四十六轮 AS8）：被 `reason = temporal_disambig`
      覆盖的帧，`facing` 与几何值之差**必须 ≈ π**（消歧的定义就是差 π）
      → 一条覆盖整段的**过度登记**会让所有帧被跳过 → 守门被顶掉**且不报错**。
      `manual_flip` / `manual_point` **不适用**这条校验（8 点离散覆盖的差值本就不该是 π）。

    :param frames: 逐帧的关节读数
    :param track: 朝向解算结果
    :param tolerance: 夹角容差（**弧度**）
    :returns: 违规描述（**空元组** = 全过）
    """
    if len(frames) != len(track.facings):
        return (f"帧数不一致：{len(frames)} 帧 vs {len(track.facings)} 个朝向",)

    covered = _covered_reasons(
        track.overrides,
        member_id=track.member_id,
        fps=track.fps,
        frame_count=len(frames),
        start_index=track.start_index,
    )
    violations: list[str] = []
    for index, frame in enumerate(frames):
        facing = track.facings[index]
        if facing is None:
            continue
        geometric = geometric_facing(frame)
        if geometric is None:
            violations.append(f"第 {index} 帧的朝向已解算，但几何值**无法解算**（肩缺失 / 退化）")
            continue
        global_index = track.start_index + index
        reasons = covered.get(global_index)
        difference = angular_distance(facing, normalize_facing(geometric))
        if reasons:
            # 过度登记校验：**只有** temporal_disambig 适用「差 ≈ π」这条（AS8）。
            if (
                DISAMBIGUATION_REASON in reasons
                and not reasons & _MANUAL_REASONS
                and abs(difference - math.pi) > _DISAMBIGUATION_PI_TOLERANCE
            ):
                violations.append(
                    f"第 {index} 帧被 temporal_disambig 登记覆盖，"
                    f"但 facing 与 cross(l−r, up) 只差 {difference:.6f} rad（应 ≈ π）"
                    " → **过度登记顶掉了守门**"
                )
            continue
        if difference > tolerance:
            violations.append(
                f"第 {index} 帧的 facing 与 cross(l−r, up) 差 {difference:.6f} rad，"
                "但**没有登记**覆盖记录 → 不变式 ⑧ 会**假红**"
            )
    return tuple(violations)


def assert_facing_invariant(
    frames: Sequence[JointFrame],
    track: FacingTrack,
    *,
    tolerance: float = _DEFAULT_TOLERANCE,
) -> None:
    """不变式 ⑧ 自检的**断言版**（有违规 → **明确抛错**）。

    :param frames: 逐帧的关节读数
    :param track: 朝向解算结果
    :param tolerance: 夹角容差（**弧度**）
    :raises FacingError: 不变式 ⑧ 不成立时
    """
    violations = check_facing_invariant(frames, track, tolerance=tolerance)
    if violations:
        raise FacingError("不变式 ⑧ 不成立：" + "；".join(violations))
