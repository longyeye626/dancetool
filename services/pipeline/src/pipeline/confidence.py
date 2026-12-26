"""自洽性检查（阶段 ② · T16 · `pipeline/confidence.py`）。

对应方案 §5.5.5 的**第二信号**（自洽性检查）：**髋高帧间突变** + **腿部伸展率异常**。

**职责边界（别抢别人的活）**：

* **本模块负责**：这两项**自洽性**检查 → 给出**告警 / 错误**的分级；
* **本模块不负责**：**模型质量判定**、**自动重跑决策**（那是作业调度的事，
  不在阶段 ② 的处理管线里）· 置信度阈值的判定（**T13 的 `pipeline.joints`**）·
  归一化 / 接地 / 世界化（**T14**）· 朝向（**T15**）· 走位（**T16 的 `pipeline.formation.py`**）·
  节拍（**不读 `beats.py` 的任何产物**）。

**两条硬约束**（方案 §5.5.5 · 判据与阈值已写死）：

1. **髋高帧间突变**：`垂直速度(t) = |hip_height(t) − hip_height(t−1)| × fps`，
   **> 3.0 m/s** 即突变（> 2 倍升为 `error`）—— 触发原因是**脚点幻觉**。
2. **腿部伸展率异常**：`伸展率 = |hip − ankle| / h`，**∉ [0.30, 0.60]** 即异常
   （两条腿同时越界升为 `error`）—— 触发原因同样是**脚点幻觉**。

⚠️ **不许恒不触发**（`AGENTS.md` §9）：这两项在**正常素材上都不触发**，
在**脚点被幻觉**的素材上**必触发** → 各自都有**真能触发它的反例**（见 `tests/test_confidence.py`）。

**依赖**：**无**（只 import `pipeline.joints` 的类型）→ 全部逻辑**可离线单测**。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

from pipeline.joints import JointFrame

__all__ = [
    "HIP_HEIGHT_SPEED_LIMIT_MPS",
    "LEG_EXTENSION_RATIO_RANGE",
    "ConfidenceError",
    "ConfidenceIssue",
    "ConfidenceReport",
    "Severity",
    "check_hip_height_stability",
    "check_leg_extension",
    "run_self_consistency_checks",
]

#: **髋高帧间突变**的阈值（**垂直速度**，米/秒）。
#:
#: ⚠️ **为什么是 3.0 m/s**（= 10.8 km/h 的垂直速度）：舞蹈里的髋高变化远低于此
#: （快速下蹲约 1 ~ 2 m/s）→ **正常素材不会触发**；而**脚点幻觉**会让该帧的
#: `hip_height` 跳变几十厘米 → **必触发**。
HIP_HEIGHT_SPEED_LIMIT_MPS: Final[float] = 3.0

#: **腿部伸展率**的正常区间（髋 → 踝的长度 ÷ 身高）。
#:
#: ⚠️ **为什么是 [0.30, 0.60]**：人腿（髋 → 踝）约占身高的 0.40 ~ 0.50，给足余量；
#: 脚点被**幻觉**到很远 → 腿被「拉长」→ 越界。
LEG_EXTENSION_RATIO_RANGE: Final[tuple[float, float]] = (0.30, 0.60)

#: 发现的严重级别。
#:
#: * `warning` —— **允许人工忽略**（`AGENTS.md` §9：「低置信度段有明确的视觉标记，
#   且**允许人工忽略**」）；
#: * `error` —— 数据**大概率损坏**（不是「可疑」）。
Severity = Literal["warning", "error"]

#: 两条腿的关节名（髋 → 踝）。
_LEG_JOINTS: Final[tuple[tuple[str, str], ...]] = (("l_hip", "l_ankle"), ("r_hip", "r_ankle"))


class ConfidenceError(RuntimeError):
    """自洽性检查的输入**不满足硬约束**（**明确报错**，不静默降级）。"""


@dataclass(frozen=True, slots=True)
class ConfidenceIssue:
    """一条**自洽性检查**的发现。

    :param code: 机器可读的代号（`hip_height_jump` / `leg_extension_out_of_range`）
    :param severity: 严重级别（`warning` / `error`）
    :param message: 人读的中文说明
    :param frame_indices: 涉及的帧号（可空）
    """

    code: str
    severity: Severity
    message: str
    frame_indices: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class ConfidenceReport:
    """一项（或一组）自洽性检查的**结果**。

    :param issues: 全部发现（**空元组** = 全过）
    """

    issues: tuple[ConfidenceIssue, ...] = ()

    @property
    def has_issue(self) -> bool:
        """有没有任何发现（含 `warning`）。"""
        return bool(self.issues)

    @property
    def has_error(self) -> bool:
        """有没有 `error` 级别的发现。"""
        return any(issue.severity == "error" for issue in self.issues)

    @property
    def low_confidence_frames(self) -> frozenset[int]:
        """被标为低置信度的**帧号集合**（供 UI 打遮罩用）。"""
        frames: set[int] = set()
        for issue in self.issues:
            frames.update(issue.frame_indices)
        return frozenset(frames)


def check_hip_height_stability(
    hip_heights: Sequence[float],
    *,
    fps: int,
    speed_limit: float = HIP_HEIGHT_SPEED_LIMIT_MPS,
) -> tuple[ConfidenceIssue, ...]:
    """**髋高帧间突变**检查。

    ```text
    垂直速度(t) = |hip_height(t) − hip_height(t−1)| × fps
    突变 ⇔ 垂直速度 > speed_limit（默认 3.0 m/s）
    ```

    ⚠️ **阈值是「速度」不是「位移」** —— 位移阈值会随帧率漂移（60 fps 时同一段动作的
    逐帧位移只有 30 fps 的一半）→ 速度阈值**与帧率无关**。

    :param hip_heights: 逐帧的 `hip_height(t)`（米，**世界单位**）
    :param fps: 帧率（`choreo.fps`）
    :param speed_limit: 垂直速度阈值（米/秒）
    :returns: 发现列表（**空元组** = 全过）
    :raises ConfidenceError: 帧率非正 / 阈值非正时
    """
    if fps <= 0:
        raise ConfidenceError(f"帧率必须是正整数：{fps!r}")
    if speed_limit <= 0:
        raise ConfidenceError(f"垂直速度阈值必须是正数：{speed_limit!r}")

    issues: list[ConfidenceIssue] = []
    for index in range(1, len(hip_heights)):
        speed = abs(hip_heights[index] - hip_heights[index - 1]) * fps
        if speed <= speed_limit:
            continue
        severity: Severity = "error" if speed > 2 * speed_limit else "warning"
        issues.append(
            ConfidenceIssue(
                code="hip_height_jump",
                severity=severity,
                message=(
                    f"第 {index} 帧的髋高比上一帧跳了 {speed:.3f} m/s"
                    f"（阈值 {speed_limit:.1f} m/s）→ 多半是**脚点被幻觉**"
                    "（接地被污染，且**不报错**）"
                ),
                frame_indices=(index - 1, index),
            )
        )
    return tuple(issues)


def check_leg_extension(
    frames: Sequence[JointFrame],
    *,
    height: float,
    ratio_range: tuple[float, float] = LEG_EXTENSION_RATIO_RANGE,
) -> tuple[ConfidenceIssue, ...]:
    """**腿部伸展率异常**检查。

    ```text
    伸展率(t, 腿) = |hip_joint(t) − ankle_joint(t)| / h
    异常 ⇔ 伸展率 ∉ ratio_range（默认 [0.30, 0.60]）
    ```

    ⚠️ **比值与 `scale` 无关**：分子分母都取**局部坐标**（`scale` 是**整段常量**）
    → 归一化前后比值相同 → 判据**不随个体的身高比例漂移**。
    ⚠️ **两条腿同时越界 → 升为 `error`**（单条腿越界多半是**那只脚**被幻觉）。

    :param frames: 逐帧的关节读数（**局部坐标**，`pipeline.joints` 的产物）
    :param height: **整段**的身高估计（米，**局部单位**；`scale` 是整段常量 → 比值与它无关）
    :param ratio_range: 正常区间（下界, 上界）
    :returns: 发现列表（**空元组** = 全过）
    :raises ConfidenceError: 身高估计非正 / 区间非法时
    """
    if height <= 0:
        raise ConfidenceError(f"身高估计必须是正数：{height!r}")
    low, high = ratio_range
    if not 0 < low < high:
        raise ConfidenceError(f"伸展率的正常区间非法：{ratio_range!r}")

    issues: list[ConfidenceIssue] = []
    for index, frame in enumerate(frames):
        out_of_range: list[str] = []
        ratios: list[float] = []
        for hip_name, ankle_name in _LEG_JOINTS:
            hip = frame.position_of(hip_name)
            ankle = frame.position_of(ankle_name)
            if hip is None or ankle is None:
                continue
            ratio = _distance(hip, ankle) / height
            ratios.append(ratio)
            if ratio < low or ratio > high:
                out_of_range.append(f"{hip_name[0]}_leg={ratio:.3f}")
        if not out_of_range:
            continue
        severity: Severity = "error" if len(out_of_range) >= 2 else "warning"
        issues.append(
            ConfidenceIssue(
                code="leg_extension_out_of_range",
                severity=severity,
                message=(
                    f"第 {index} 帧的腿部伸展率越界（{'、'.join(out_of_range)}；"
                    f"正常区间 [{low:.2f}, {high:.2f}]）→ 多半是**脚点被幻觉**"
                ),
                frame_indices=(index,),
            )
        )
    return tuple(issues)


def run_self_consistency_checks(
    frames: Sequence[JointFrame],
    hip_heights: Sequence[float],
    *,
    fps: int,
    height: float,
) -> ConfidenceReport:
    """把两项**自洽性检查**一起跑（髋高突变 + 腿部伸展率）。

    ⚠️ **只做检查，不做判定**：本函数**不**产出「模型好不好」的总评，
    **不**触发任何「重跑」决策（那是作业调度的事）。

    :param frames: 逐帧的关节读数（**局部坐标**）
    :param hip_heights: 逐帧的 `hip_height(t)`（米，**世界单位**）
    :param fps: 帧率（`choreo.fps`）
    :param height: **整段**的身高估计（米，**局部单位**）
    :returns: 检查报告
    :raises ConfidenceError: 帧数不一致 / 参数非法时
    """
    if len(frames) != len(hip_heights):
        raise ConfidenceError(f"帧数不一致：{len(frames)} 帧 vs {len(hip_heights)} 个髋高")
    issues = check_hip_height_stability(hip_heights, fps=fps)
    issues = issues + check_leg_extension(frames, height=height)
    return ConfidenceReport(issues=issues)


def _distance(first: tuple[float, float, float], second: tuple[float, float, float]) -> float:
    """两点之间的直线距离（米）。

    :param first: 第一个点
    :param second: 第二个点
    :returns: 距离（米）
    """
    return math.sqrt(
        (first[0] - second[0]) ** 2 + (first[1] - second[1]) ** 2 + (first[2] - second[2]) ** 2
    )
