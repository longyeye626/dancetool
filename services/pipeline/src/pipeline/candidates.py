"""**候选标注**（阶段 ② · 管线第 ⑪ 步 · `pipeline/candidates.py`）。

对应方案 `实施方案.md` §5.5 处理管线的 **⑪ 候选标注**：
「**8 拍边界 / 朝向分段 / 队形变化点 / 低置信度段**」
（**歌曲段落**候选 **v1 不产出** —— 见下方 ⚠️）。

**这个模块产出的是什么（先说清楚，避免被当成权威值）**

⚠️ **候选 ≠ 权威值**：本模块的每一条产出都是「**机器给候选，人只确认**」
（方案 §10 风险表：「人工标注成本」→ 候选标注自动化）→ 每条候选都带
`status = "candidate"` 与 `confirmed = False` → **不许**把它们当成
「已经确认过的**朝向分段** / 队形点 / 低置信度段」。

⚠️ **候选**不进素材包**（**契约零变化**）：

* 素材包的 `annotations` 块里**没有**「候选」这个位置（schema 是
  `additionalProperties: false` → 塞不进去）→ 要加就得**改契约 + 递增
  `schema_version`**（`AGENTS.md` §3.4 规则 1）→ **本棒不做**；
* 更根本的是：**候选是「待确认」的**，把它写进包里 = **把候选冒充成权威值**
  → 读侧分不出「这是机器猜的、还没人确认」；
* → 候选落在**作业侧**（`jobs/<job_id>/candidates.json`），
  与「拍点漂移 / 音乐真中断」**同一路数**（`beats.BeatGrid.to_job_dict()`）。

**四类候选的判据（全部写死、确定、可复现）**

| 类别 | 来源 | 判据 |
|---|---|---|
| `eight_count` | 节拍网格 | 每个 8 拍组的**起点** |
| `facing_block` | 逐帧朝向 | **8 点扇区**变了 → 那一帧是候选（**朝向分段**） |
| `formation_change` | 走位（root 轨 / hips 投影） | 与**上一个锚点**的距离 **≥ 阈值** |
| `low_confidence` | 自洽性检查 + 关节可信度 | 异常帧 ∪ 低可信帧 → **合并成区间** |

⚠️ **「朝向分段」≠「歌曲段落」**（`实施方案.md` §5.5 第 ⑪ 步 · 第五十一轮 **AX1** 裁决）：

- **朝向分段** = **8 点方位扇区**变化的那一帧（本模块的 `facing_block`）；
- **歌曲段落** = `annotations.sections[]` 的**段落边界**（Verse / Chorus / Dance Break / …）。

⚠️ **v1 本模块不产出「歌曲段落」候选**（**缺数据源**：管线里**没有**动作能量 / 段落信号，
`beats.py` 的能量包络未对外暴露）→ 留待 **T18-B3**。
⚠️ **不许**把 `facing_block` 当作歌曲段落边界用 —— 读侧**不校验** `sections`
（`packages/material/src/core/read.ts`）→ 错的段落边界**静默**进包。

**三条硬口径**

1. **确定性**：无时钟、无随机、无字典遍历序依赖 → 同一输入 → **逐字节**相同的候选集
   （输出按 `(start, end, kind, reason)` **稳定排序**）。
2. **走位数据不来自节拍产物**：`beats` **只**用于「8 拍边界候选」的时间点；
   队形变化点只认**走位**（像素代理 / 人工标注）—— 与 `formation.py` 的
   「不读节拍产物」红线**同口径**（本模块**例外**地读节拍，但**只**读时间点）。
3. **时间基准 = 全局帧号**：候选的秒值 = **全局帧号 ÷ fps**
   （`全局帧号 = start_index + 段内局部下标`，`AGENTS.md` §3.3）→
   与包内登记用**同一套**基准（中途入场的成员不许拿段内下标当帧号）。

**依赖**：`pipeline.beats`（**只**取 8 拍组的时间点 · 已在「不读节拍产物」的
**允许名单**里登记理由）、`pipeline.facing`（8 点扇区的**唯一实现**）、
`pipeline.confidence`（自洽性检查的结果）、`pipeline.joints`（关节读数）。
**不读时钟、不联网、不写文件。**
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Final

from pipeline.beats import BeatGrid
from pipeline.confidence import ConfidenceReport
from pipeline.facing import FACING_8_LABELS, facing_index
from pipeline.joints import JointFrame

__all__ = [
    "CANDIDATE_EIGHT_COUNT",
    "CANDIDATE_FACING_BLOCK",
    "CANDIDATE_FORMATION_CHANGE",
    "CANDIDATE_KINDS",
    "CANDIDATE_KIND_LABELS",
    "CANDIDATE_LOW_CONFIDENCE",
    "CANDIDATE_STATUS",
    "FORMATION_SHIFT_THRESHOLD_M",
    "JOINT_CONFIDENCE_THRESHOLD",
    "Candidate",
    "CandidateError",
    "CandidateSet",
    "build_candidates",
    "detect_eight_count_candidates",
    "detect_facing_block_candidates",
    "detect_formation_change_candidates",
    "detect_low_confidence_candidates",
]


#: 候选的**类别**（**写死**的四个 —— 方案 §5.5 第 ⑪ 步）。
CANDIDATE_EIGHT_COUNT: Final[str] = "eight_count"
#: **朝向分段**（8 点方位扇区变化的那一帧）—— **≠ 歌曲段落**（AX1 · 见模块 docstring）。
CANDIDATE_FACING_BLOCK: Final[str] = "facing_block"
CANDIDATE_FORMATION_CHANGE: Final[str] = "formation_change"
CANDIDATE_LOW_CONFIDENCE: Final[str] = "low_confidence"

#: 候选的**状态**（**恒为**这个值 —— 候选**不是**权威值）。
CANDIDATE_STATUS: Final[str] = "candidate"

#: 候选类别的**取值机**（**唯一真相源 = 本模块**）。
#:
#: ⚠️ **为什么要有它**（实施计划 **T26**）：工具端要显示候选、也要按类别**分别**写回
#:   → 类别清单**不许**在前端自带一份（两处各说各话 → 界面能选、后端不认 · **不报错**）
#:   → 后端端点 `GET /api/candidates/kinds` **从本模块派生**。
#:
#: ⚠️ **四类**（方案 §5.5 第 ⑪ 步）—— `point_part` 与「歌曲段落」**v1 不产出**
#:   （**缺数据源** → 由人直接标注）。
CANDIDATE_KINDS: Final[tuple[str, ...]] = (
    CANDIDATE_EIGHT_COUNT,
    CANDIDATE_FACING_BLOCK,
    CANDIDATE_FORMATION_CHANGE,
    CANDIDATE_LOW_CONFIDENCE,
)

#: 候选类别的**显示名**（工具端界面用 · **唯一一份**）。
#:
#: ⚠️ **为什么在前端之前定**：界面文案**不许**由前端自己编（改文案要在**一处**改）。
CANDIDATE_KIND_LABELS: Final[Mapping[str, str]] = MappingProxyType(
    {
        CANDIDATE_EIGHT_COUNT: "8 拍边界",
        CANDIDATE_FACING_BLOCK: "朝向分段（8 点方位）",
        CANDIDATE_FORMATION_CHANGE: "队形变化点",
        CANDIDATE_LOW_CONFIDENCE: "低置信度段",
    }
)

#: **队形变化点**的位移阈值（米）—— 走位与「上一个锚点」的水平距离达到它就算一次变化。
#:
#: ⚠️ **为什么是 0.5 m**：舞台范围 x ∈ [-3, 3] / z ∈ [-4, 4]（米）→
#: 0.5 m ≈ 舞台宽度 / 12 → **小于它**的抖动是「站姿微动」，
#: **大于它**的位移才是「走到了别的地方」（队形真的变了）。
#: ⚠️ **写死**（不随素材自适应）→ 同一段素材**任何机器上**给出**同一批候选**。
FORMATION_SHIFT_THRESHOLD_M: Final[float] = 0.5

#: **关节可信度**阈值（0 ~ 1）—— 低于它 → 该帧进「低置信度段」候选。
#:
#: ⚠️ 与 `pipeline.joints` 的 `_MIN_TRUSTED_CONFIDENCE`（**0.5**，MediaPipe 惯例）
#: **同一个口径**：关节在 `presence < 0.5` 或 `visibility < 0.5` 时已被判成**缺失**
#: → 这里判的是「**缺失**」与「可信度偏低」两种情况。
JOINT_CONFIDENCE_THRESHOLD: Final[float] = 0.5

#: 一帧的时长（秒）—— 点状候选的区间宽度（**一帧**）。
#:
#: ⚠️ 点状候选（8 拍边界 / 朝向分段边界 / 队形变化点）也用**区间**表达，
#: 且区间**非零长度**（[t, t + 1/fps)）→ 不会与「零长度区间不合法」的硬校验撞上。
_FRAME_SECONDS: Final[float] = 1.0


class CandidateError(RuntimeError):
    """候选标注的输入**不满足硬约束**（**明确报错**，不静默降级）。"""


@dataclass(frozen=True, slots=True)
class Candidate:
    """**一条候选标注**（**待人工确认**）。

    ⚠️ **它不是权威值**：`status` 恒为 `"candidate"`、`confirmed` 恒为 `False`
    → 消费方（标注台的候选抽屉 · T26）**必须**把「确认」当成一个**独立动作**
    （人工点「接受 / 改后接受 / 拒绝」）。

    :param kind: 类别（`eight_count` / `facing_block` / `formation_change` / `low_confidence`）
    :param start: 区间起始（**秒**，绝对时间；**闭**）
    :param end: 区间结束（**秒**，绝对时间；**开** —— 与 core 的半开区间语义一致）
    :param reason: 机器可读的判据代号（如 `facing_block_change`）
    :param confirmed: **恒为 `False`** —— 候选**待人工确认**
    :param detail: 判据的补充信息（**只读**；不含任何权威语义）
    """

    kind: str
    start: float
    end: float
    reason: str
    confirmed: bool = False
    detail: Mapping[str, object] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self) -> None:
        """校验字段（区间非空非倒置 / 数值有限）。

        :raises CandidateError: 区间为空或倒置 / 数值非有限时
        """
        if not math.isfinite(self.start) or not math.isfinite(self.end):
            raise CandidateError(f"候选的时间必须是有限数：[{self.start}, {self.end}]")
        if not self.start < self.end:
            raise CandidateError(f"候选的区间为空或倒置：[{self.start}, {self.end})")

    def to_dict(self) -> dict[str, object]:
        """转成**作业侧**的记录字典（**候选** → 明确带 `status` 与 `confirmed`）。

        :returns: 记录字典
        """
        return {
            "kind": self.kind,
            "start": self.start,
            "end": self.end,
            "reason": self.reason,
            "status": CANDIDATE_STATUS,
            "confirmed": self.confirmed,
            "detail": dict(self.detail),
        }


@dataclass(frozen=True, slots=True)
class CandidateSet:
    """**一批候选标注**（四类合在一起）。

    :param candidates: 全部候选（**已稳定排序**）
    """

    candidates: tuple[Candidate, ...] = ()

    def by_kind(self, kind: str) -> tuple[Candidate, ...]:
        """取某一类别的候选（**保持排序**）。

        :param kind: 类别
        :returns: 该类别的候选
        """
        return tuple(item for item in self.candidates if item.kind == kind)

    def to_job_dict(self) -> dict[str, object]:
        """转成**作业侧**的记录（`jobs/<job_id>/candidates.json` 的内容）。

        ⚠️ **不进素材包**（**契约零变化**）—— 理由见模块 docstring。

        :returns: 记录字典
        """
        return {
            "status": CANDIDATE_STATUS,
            "count": len(self.candidates),
            "candidates": [item.to_dict() for item in self.candidates],
        }


def _frame_seconds(fps: int) -> float:
    """一帧的时长（秒）。

    :param fps: 帧率（**正整数**）
    :returns: 帧时长（秒）
    :raises CandidateError: 帧率非正时
    """
    if fps <= 0:
        raise CandidateError(f"帧率必须是正整数：{fps!r}")
    return _FRAME_SECONDS / fps


def _global_seconds(frame_index: int, *, fps: int, start_index: int) -> float:
    """**全局帧号** → 绝对秒。

    ⚠️ **全局帧基准**（`AGENTS.md` §3.3）：`全局帧号 = start_index + 段内局部下标`
    → 秒 = 全局帧号 ÷ fps → 与包内登记**同一套**基准。

    :param frame_index: **全局**帧号
    :param fps: 帧率
    :param start_index: 段内起始偏移（用于校验，不参与换算）
    :returns: 绝对秒
    :raises CandidateError: 帧率非正 / 偏移为负时
    """
    if fps <= 0:
        raise CandidateError(f"帧率必须是正整数：{fps!r}")
    if start_index < 0:
        raise CandidateError(f"start_index 必须是非负的全局帧偏移：{start_index!r}")
    return frame_index / fps


def _point_candidate(
    kind: str,
    frame_index: int,
    *,
    fps: int,
    reason: str,
    detail: Mapping[str, object] | None = None,
) -> Candidate:
    """造一个**点状候选**（区间 = 一帧）。

    :param kind: 类别
    :param frame_index: **全局**帧号
    :param fps: 帧率
    :param reason: 判据代号
    :param detail: 补充信息
    :returns: 候选
    """
    start = _global_seconds(frame_index, fps=fps, start_index=0)
    return Candidate(
        kind=kind,
        start=start,
        end=start + _frame_seconds(fps),
        reason=reason,
        detail=MappingProxyType(dict(detail or {})),
    )


def detect_eight_count_candidates(beat_grid: BeatGrid, *, fps: int) -> tuple[Candidate, ...]:
    """**8 拍边界候选**（管线第 ⑪ 步的第一类）。

    **判据**：节拍网格里**每个 8 拍组的起点** → 一条候选（组号 / 首末拍序号随候选带出）。

    ⚠️ **节拍产物只在这里被读**（且**只**取时间点）—— 走位数据**不**来自节拍。
    ⚠️ **8 拍组本身已经在包里**（`beats.eight_counts`）→ 这里的候选是
    「**这个边界值得人看一眼**」的提示，**不是**第二份权威数据。

    :param beat_grid: 节拍网格
    :param fps: 帧率
    :returns: 候选（按起点排序）
    :raises CandidateError: 帧率非正时
    """
    frame_seconds = _frame_seconds(fps)
    candidates: list[Candidate] = []
    for group in beat_grid.eight_counts:
        start = float(group.start)
        candidates.append(
            Candidate(
                kind=CANDIDATE_EIGHT_COUNT,
                start=start,
                end=start + frame_seconds,
                reason="eight_count_boundary",
                detail=MappingProxyType(
                    {
                        "index": group.index,
                        "beat_start": group.beat_start,
                        "beat_end": group.beat_end,
                        "group_end": float(group.end),
                    }
                ),
            )
        )
    return tuple(candidates)


def detect_facing_block_candidates(
    facings: Sequence[float | None],
    *,
    fps: int,
    start_index: int = 0,
) -> tuple[Candidate, ...]:
    """**朝向分段候选**（管线第 ⑪ 步的第二类 · 候选类别 `facing_block`）。

    **判据**：把逐帧朝向按「**8 点扇区**」切成**连续同扇区**的区间 →
    **扇区变了**的那一帧 = 一个**朝向分段候选**。

    ⚠️ **「朝向分段」≠「歌曲段落」**（`实施方案.md` §5.5 第 ⑪ 步 · 第五十一轮 **AX1** 裁决）：
    本函数给的是「**朝向了哪个 8 点方位**」的变化 → **不是** `annotations.sections[]`
    的段落边界（Verse / Chorus / …）→ **不许**把它当歌曲段落用。

    ⚠️ **为什么用「扇区」而不是「角度」**：教学要的是**离散方位**（R12）→
    30° 的朝向抖动**不该**切出一个分段 → 用扇区（45°）判定 → 只有**跨了扇区**
    才算「编舞换了个朝向块」。
    ⚠️ **扇区归属用 `facing.facing_index`**（**唯一实现** —— 度域 + floor）→
    本模块**不另写**一份方位判定（两份会分叉，且**不报错**）。
    ⚠️ **朝向缺失（`None`）的帧不算变化**：它只是「这一帧解算不出来」。

    :param facings: 逐帧朝向（**弧度**；`None` = 该帧无法解算）
    :param fps: 帧率
    :param start_index: 该轨在**全局帧序列**中的起始帧（缺省 0）
    :returns: 候选（按起点排序）
    :raises CandidateError: 帧率非正 / 偏移为负时
    """
    frame_seconds = _frame_seconds(fps)
    candidates: list[Candidate] = []
    previous_sector: int | None = None
    for local_index, facing in enumerate(facings):
        if facing is None:
            continue
        sector = facing_index(facing)
        if previous_sector is not None and sector != previous_sector:
            global_index = start_index + local_index
            start = _global_seconds(global_index, fps=fps, start_index=start_index)
            candidates.append(
                Candidate(
                    kind=CANDIDATE_FACING_BLOCK,
                    start=start,
                    end=start + frame_seconds,
                    reason="facing_block_change",
                    detail=MappingProxyType(
                        {
                            "from_sector": previous_sector,
                            "to_sector": sector,
                            "from_label": FACING_8_LABELS[previous_sector],
                            "to_label": FACING_8_LABELS[sector],
                            "global_frame": global_index,
                        }
                    ),
                )
            )
        previous_sector = sector
    return tuple(candidates)


def detect_formation_change_candidates(
    roots: Sequence[tuple[float, float]],
    *,
    fps: int,
    start_index: int = 0,
    threshold_m: float = FORMATION_SHIFT_THRESHOLD_M,
) -> tuple[Candidate, ...]:
    """**队形变化点候选**（管线第 ⑪ 步的第三类）。

    **判据（贪心 · 锚点法 · 确定）**：从第一帧的走位开始当**锚点**；
    某一帧的走位与锚点的**水平距离 ≥ `threshold_m`** → 该帧是**队形变化候选**，
    并把**锚点挪到该帧**（继续以新位置为基准）。

    ⚠️ **走位来自哪里**：root 轨（像素代理 / 人工标注）或 full 轨的
    **hips 水平投影** → **不来自节拍产物**。
    ⚠️ **锚点法而不是「逐帧速度」**：逐帧速度阈值会**随帧率漂移**
    （60 fps 时同一段位移的逐帧速度只有 30 fps 的一半）→ **位移阈值与帧率无关**。
    ⚠️ **阈值写死**（默认 `FORMATION_SHIFT_THRESHOLD_M`）→ 可复现。

    :param roots: 逐帧走位 `(x, z)`（**世界坐标**，米）
    :param fps: 帧率
    :param start_index: 该轨在**全局帧序列**中的起始帧（缺省 0）
    :param threshold_m: 位移阈值（米）
    :returns: 候选（按起点排序）
    :raises CandidateError: 帧率非正 / 偏移为负 / 阈值非正时
    """
    frame_seconds = _frame_seconds(fps)
    if threshold_m <= 0:
        raise CandidateError(f"队形变化的位移阈值必须是正数：{threshold_m!r}")
    candidates: list[Candidate] = []
    if not roots:
        return ()
    anchor_x, anchor_z = float(roots[0][0]), float(roots[0][1])
    for local_index, root in enumerate(roots):
        x, z = float(root[0]), float(root[1])
        distance = math.hypot(x - anchor_x, z - anchor_z)
        if distance < threshold_m:
            continue
        global_index = start_index + local_index
        start = _global_seconds(global_index, fps=fps, start_index=start_index)
        candidates.append(
            Candidate(
                kind=CANDIDATE_FORMATION_CHANGE,
                start=start,
                end=start + frame_seconds,
                reason="formation_shift",
                detail=MappingProxyType(
                    {
                        "shift_m": round(distance, 6),
                        "from": (round(anchor_x, 6), round(anchor_z, 6)),
                        "to": (round(x, 6), round(z, 6)),
                        "global_frame": global_index,
                    }
                ),
            )
        )
        anchor_x, anchor_z = x, z
    return tuple(candidates)


def _merge_frame_runs(frames: Sequence[int]) -> tuple[tuple[int, int], ...]:
    """把**帧号集合**合并成**连续区间**（闭区间，元组 `(首, 末)`）。

    :param frames: 帧号（**可无序**；重复会被去掉）
    :returns: 连续区间列表（按起点排序）
    """
    ordered = sorted(set(frames))
    if not ordered:
        return ()
    runs: list[tuple[int, int]] = []
    first = ordered[0]
    last = ordered[0]
    for value in ordered[1:]:
        if value == last + 1:
            last = value
            continue
        runs.append((first, last))
        first = value
        last = value
    runs.append((first, last))
    return tuple(runs)


def detect_low_confidence_candidates(
    report: ConfidenceReport,
    frames: Sequence[JointFrame],
    *,
    fps: int,
    start_index: int = 0,
) -> tuple[Candidate, ...]:
    """**低置信度段候选**（管线第 ⑪ 步的第四类）。

    **判据（两路取并集 → 合并成连续区间）**：

    ① **自洽性检查**的结果（`confidence.ConfidenceReport`）：
       髋高突变（`hip_height_jump`）/ 腿部伸展率异常（`leg_extension_out_of_range`）
       → 这些帧的 `frame_indices`；
    ② **关节可信度**：该帧**有**关节缺失（`position is None`）或可信度
       **< `JOINT_CONFIDENCE_THRESHOLD`**。

    ⚠️ **产出的是「待人工复核的区间」**，不是「这段数据是坏的」的结论
    （方案 §9：「低置信度段有明确的视觉标记，且**允许人工忽略**」）。

    :param report: 自洽性检查的结果
    :param frames: 逐帧的关节读数（**局部坐标**）
    :param fps: 帧率
    :param start_index: 该轨在**全局帧序列**中的起始帧（缺省 0）
    :returns: 候选（按起点排序）
    :raises CandidateError: 帧率非正 / 偏移为负时
    """
    _frame_seconds(fps)
    issue_frames: list[int] = []
    for issue in report.issues:
        issue_frames.extend(issue.frame_indices)
    low_joint_frames: list[int] = []
    for local_index, frame in enumerate(frames):
        for reading in frame.joints:
            confidence = reading.confidence
            if reading.position is None or confidence is None:
                low_joint_frames.append(local_index)
                break
            if confidence < JOINT_CONFIDENCE_THRESHOLD:
                low_joint_frames.append(local_index)
                break

    candidates: list[Candidate] = []
    for reason, source in (
        ("confidence_issue", issue_frames),
        ("low_joint_confidence", low_joint_frames),
    ):
        for first, last in _merge_frame_runs(source):
            start = _global_seconds(start_index + first, fps=fps, start_index=start_index)
            end = _global_seconds(start_index + last + 1, fps=fps, start_index=start_index)
            candidates.append(
                Candidate(
                    kind=CANDIDATE_LOW_CONFIDENCE,
                    start=start,
                    end=end,
                    reason=reason,
                    detail=MappingProxyType(
                        {
                            "first_global_frame": start_index + first,
                            "last_global_frame": start_index + last,
                        }
                    ),
                )
            )
    return tuple(candidates)


def _sort_key(candidate: Candidate) -> tuple[float, float, str, str]:
    """候选的**稳定排序键**。

    :param candidate: 候选
    :returns: 排序键
    """
    return (candidate.start, candidate.end, candidate.kind, candidate.reason)


def build_candidates(
    *,
    beat_grid: BeatGrid,
    facings: Sequence[float | None],
    roots: Sequence[tuple[float, float]],
    confidence_report: ConfidenceReport,
    frames: Sequence[JointFrame],
    fps: int,
    start_index: int = 0,
    formation_threshold_m: float = FORMATION_SHIFT_THRESHOLD_M,
) -> CandidateSet:
    """把**四类候选**装配成一批（**稳定排序** → 同一输入必得同一批）。

    ⚠️ **确定性**：输出按 `(start, end, kind, reason)` 排序 →
    同一输入 → **逐字节**相同（没有时钟、没有随机、没有遍历序依赖）。

    :param beat_grid: 节拍网格（**只**用于 8 拍边界候选的时间点）
    :param facings: 逐帧朝向（**弧度**；`None` = 无法解算）
    :param roots: 逐帧走位 `(x, z)`（**世界坐标**，米）
    :param confidence_report: 自洽性检查的结果
    :param frames: 逐帧的关节读数（**局部坐标**）
    :param fps: 帧率
    :param start_index: 该轨在**全局帧序列**中的起始帧（缺省 0）
    :param formation_threshold_m: 队形变化的位移阈值（米）
    :returns: 候选集
    :raises CandidateError: 帧率非正 / 偏移为负 / 阈值非正时
    """
    candidates: list[Candidate] = []
    candidates.extend(detect_eight_count_candidates(beat_grid, fps=fps))
    candidates.extend(detect_facing_block_candidates(facings, fps=fps, start_index=start_index))
    candidates.extend(
        detect_formation_change_candidates(
            roots,
            fps=fps,
            start_index=start_index,
            threshold_m=formation_threshold_m,
        )
    )
    candidates.extend(
        detect_low_confidence_candidates(
            confidence_report,
            frames,
            fps=fps,
            start_index=start_index,
        )
    )
    return CandidateSet(candidates=tuple(sorted(candidates, key=_sort_key)))
