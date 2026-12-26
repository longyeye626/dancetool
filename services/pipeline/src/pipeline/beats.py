"""节拍检测与 8 拍网格（阶段 ② · T12 · `pipeline/beats.py`）。

对应方案 §5.5 处理管线的 **③ 节拍**：「**librosa beat_track + downbeats → 8 拍网格候选**
（成组规则见 §5.5.2）」。

**本模块把三条不变式写死**（`AGENTS.md` §9 + 方案 §5.5.2）：

1. **拍序号 = `beats[]` 的下标**（0-based，一一对应）——
   人工修正**只改时间**、**不动下标**（§5.5.2 ① / ⑥）。
2. **`downbeats[]` 落包写「吸附到 `beats[]` 后的拍时间」**（§3.2 的落包口径 / 审计 S3）——
   **吸附规则 = 落到时间上最近的那一拍**（**不设容差**；审计 T3）→
   硬校验 ⑫（`downbeats ⊆ beats[]`）恒成立（它是**写入侧**的 sanity check）。
3. **8 拍成组逐条照 §5.5.2**（**不自创规则**）：组锚点 = **首个 downbeat 的拍序号**，
   第 k 组覆盖拍序号 `[anchor + 8k, anchor + 8k + 7]`；`start = beats[beat_start]`、
   `end = beats[beat_end + 1]`（**`end` 可以越过最后一拍** —— 那是网格末端的下一个边界）。

**另外两条本棒明确登记的口径**：

* **「拍点漂移」只在作业上标记**（§5.5.2 ④）：检测值与按 bpm 反推的理论位置偏差 **> 50 ms**
  → 记 `DriftMarker` → **不进包**、**不自动改网格**、**不改变吸附结果**。
  ⚠️ 判的是**检测值**（脉冲位置），**不是**落包值（吸附后的拍时间）。
* **半拍插入只加标注点**（§5.5.2 ⑤）：**不新增 `beats[]` 条目** —— 往 `beats[]` 插一项
  = 后面所有拍序号整体 +1 → 「下标即序号」当场破掉（`AGENTS.md` §9 点名的高危项）。

**依赖**：`librosa`（**ISC**，纯算法库、**不含任何模型权重** —— R1 / R2 无冲突）。
"""

from __future__ import annotations

import json
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Final

from pipeline.audio import AUDIO_SAMPLE_RATE
from pipeline.store import Workspace, validate_job_id

__all__ = [
    "ANALYSIS_HOP_LENGTH",
    "BEATS_PER_BAR",
    "BREAK_GAP_RATIO",
    "DRIFT_THRESHOLD_SECONDS",
    "EIGHT_COUNT_BEATS",
    "BeatCue",
    "BeatDetectionError",
    "BeatGrid",
    "DriftMarker",
    "EightCount",
    "build_beat_grid",
    "detect_beats",
    "detect_drift_markers",
    "group_eight_counts",
    "insert_half_beat_cue",
    "select_downbeat_beats",
    "snap_downbeats",
    "snap_to_nearest_beat",
    "theoretical_beat_time",
    "write_beat_job",
]

#: 每小节的拍数（**4/4 拍** → 每 4 拍一个强拍；方案 §5.5.2 ②）。
BEATS_PER_BAR: Final[int] = 4
#: 一个 8 拍组覆盖的拍数（8 个四分音符 = 2 小节；方案 §5.5.2 ③）。
EIGHT_COUNT_BEATS: Final[int] = 8
#: 「拍点漂移」阈值（秒）—— 方案 §5.5.2 ④ 写死的 **50 ms**（**不另发明**）。
DRIFT_THRESHOLD_SECONDS: Final[float] = 0.05
#: 分析跳长（hop，帧）：16 kHz 下 **128 帧 = 8 ms**。
#:
#: ⚠️ **为什么不用 librosa 的默认 512**：默认跳长在 16 kHz 下 = **32 ms**，
#: 而漂移阈值是 **50 ms** → 一个拍格的量化误差就吃掉阈值的 2/3 → 漂移判定**不可信**。
#: 128 帧（8 ms）让量化误差远小于阈值。
ANALYSIS_HOP_LENGTH: Final[int] = 128
#: 拍点时间的取整位数（**微秒级**）—— 固定精度 → 跨机器**逐位可复现**。
TIME_DECIMALS: Final[int] = 6
#: 「音乐真中断」的判据：相邻拍点间隔 **> 该倍数 × 拍间隔中位数**（方案 §5.5.2 ⑤）。
#:
#: ⚠️ **规格没有给这个阈值**（只说「相邻拍点的时间出现**大间隔**」）→ 本实现**写死**这个口径，
#: 并在此登记：**2 倍中位拍间隔**。中位数对个别漏检 / 多检稳健。
BREAK_GAP_RATIO: Final[float] = 2.0
#: 强拍脉冲的搜索窗（以拍帧为中心，左右各取几帧）。
PULSE_SEARCH_RADIUS: Final[int] = 1

#: DP 的「不可能」值（转移不可达时用）。
_NEG_INF: Final[float] = float("-inf")


class BeatDetectionError(RuntimeError):
    """节拍检测**失败**（检不出拍点 / 音频读不了）—— **不静默降级**。"""


@dataclass(frozen=True)
class EightCount:
    """一个 8 拍组（方案 §3.2 的 `eight_counts[]`）。

    :param index: 8 拍编号（**1 起**；只增不减、不重排 —— R11）
    :param start: 组起始绝对时间（秒）= `beats[beat_start]`
    :param end: 组结束绝对时间（秒）= `beats[beat_end + 1]`（**可越过最后一拍**）
    :param beat_start: 组首拍序号（= `beats[]` 的下标）
    :param beat_end: 组末拍序号（闭区间）
    """

    index: int
    start: float
    end: float
    beat_start: int
    beat_end: int

    def to_dict(self) -> dict[str, Any]:
        """转成素材包 `beats.eight_counts[]` 的一项（**字段名照 schema**）。

        :returns: 字典
        """
        return {
            "index": self.index,
            "start": self.start,
            "end": self.end,
            "beat_start": self.beat_start,
            "beat_end": self.beat_end,
        }


@dataclass(frozen=True)
class DriftMarker:
    """「拍点漂移」标记（**只作作业标记** —— 不进包、不改网格）。

    :param beat_index: 该强拍对应的**拍序号**（= `beats[]` 的下标）
    :param detected_time: **检测值**（脉冲位置，秒）
    :param theoretical_time: 按 bpm 反推的理论位置（秒）
    :param drift: 偏差（秒，**非负**）
    """

    beat_index: int
    detected_time: float
    theoretical_time: float
    drift: float

    def to_dict(self) -> dict[str, Any]:
        """转成可 JSON 序列化的字典。

        :returns: 字典
        """
        return {
            "beat_index": self.beat_index,
            "detected_time": self.detected_time,
            "theoretical_time": self.theoretical_time,
            "drift": self.drift,
        }


@dataclass(frozen=True)
class BeatCue:
    """一个提示点（**半拍插入就靠它** —— `annotations.cues` 的一项）。

    :param t: 提示点时刻（秒，**绝对时间**）
    :param type: `cue` / `count_in`（schema 的 `cue.type` 枚举）
    :param note: 备注（如「半拍」）
    """

    t: float
    type: str
    note: str

    def to_dict(self) -> dict[str, Any]:
        """转成素材包 `annotations.cues[]` 的一项（**字段名照 schema**）。

        :returns: 字典
        """
        return {"t": self.t, "type": self.type, "note": self.note}


@dataclass(frozen=True)
class BeatGrid:
    """节拍网格（**整段的产出**）。

    :param bpm: 曲速（bpm；1 拍 = 60 / bpm 秒）
    :param offset: 音频第 0 拍落在时间轴上的时刻（秒）= `beats[0]`
    :param beats: 每一拍的绝对时间（秒，**严格升序**，**至少 1 项**）
    :param downbeats: 强拍的绝对时间（秒）= **吸附后**的拍时间（**每项都在 `beats[]` 里**）
    :param eight_counts: 8 拍组
    :param drift_markers: 「拍点漂移」标记（**只作作业标记** —— 不进包**）
    :param cues: 提示点（如「半拍」标注点）
    :param warnings: 降级 / 提醒（**只作作业标记** —— 不进包**）
    """

    bpm: float
    offset: float
    beats: tuple[float, ...]
    downbeats: tuple[float, ...]
    eight_counts: tuple[EightCount, ...]
    drift_markers: tuple[DriftMarker, ...] = ()
    cues: tuple[BeatCue, ...] = ()
    warnings: tuple[str, ...] = ()

    def to_package_dict(self) -> dict[str, Any]:
        """转成素材包 `beats` 块（**不含**漂移标记 / 提示点 / 降级提醒）。

        ⚠️ **漂移标记与降级提醒刻意不在这里**（方案 §5.5.2 ④）：
        它们是**检测侧**的结论，**写进包**就会出现「下标对得上、时间对不上」的分裂。

        :returns: 字典（**字段名照 schema**）
        """
        return {
            "bpm": self.bpm,
            "offset": self.offset,
            "beats": list(self.beats),
            "downbeats": list(self.downbeats),
            "eight_counts": [group.to_dict() for group in self.eight_counts],
        }

    def to_job_dict(self) -> dict[str, Any]:
        """转成**作业侧**的完整记录（**含**漂移标记 / 提示点 / 降级提醒）。

        ⚠️ 这份记录落在 `jobs/<job_id>/beats.json`，**不进素材包**（R7 + §5.5.2 ④）。

        :returns: 字典
        """
        payload = self.to_package_dict()
        payload["drift_markers"] = [marker.to_dict() for marker in self.drift_markers]
        payload["cues"] = [cue.to_dict() for cue in self.cues]
        payload["warnings"] = list(self.warnings)
        return payload


def _round_time(value: float) -> float:
    """把时间**取整到微秒**（固定精度 → 跨机器**逐位可复现**）。

    :param value: 时间（秒）
    :returns: 取整后的时间（秒）
    """
    return float(round(float(value), TIME_DECIMALS))


def snap_to_nearest_beat(time: float, beats: Sequence[float]) -> int:
    """把一个时刻**吸附到时间上最近的那一拍**（**不设容差** —— 审计 T3 写死）。

    ⚠️ **平局取更早的那一拍**（严格小于才替换）→ **确定性**，不依赖实现细节。
    ⚠️ **不是**按 bpm 理论位置反推、**不是**「容差内才吸附」。

    :param time: 待吸附的时刻（秒）
    :param beats: 拍点数组（**严格升序**）
    :returns: 拍序号（= `beats[]` 的下标）
    :raises ValueError: `beats` 为空时
    """
    if not beats:
        raise ValueError("拍点数组为空，无法吸附")
    best_index = 0
    best_delta = abs(float(time) - float(beats[0]))
    for index in range(1, len(beats)):
        delta = abs(float(time) - float(beats[index]))
        if delta < best_delta:
            best_delta = delta
            best_index = index
    return best_index


def snap_downbeats(
    *,
    pulse_times: Sequence[float],
    beats: Sequence[float],
) -> tuple[tuple[int, float], ...]:
    """把**检测到的**强拍脉冲**吸附**到 `beats[]`（§3.2 的落包口径）。

    :param pulse_times: 检测到的强拍脉冲时刻（秒）
    :param beats: 拍点数组（**严格升序**）
    :returns: `((拍序号, 吸附后的拍时间), ...)`；**同一拍只保留第一次**（去重）
    :raises ValueError: `beats` 为空时
    """
    snapped: list[tuple[int, float]] = []
    seen: set[int] = set()
    for pulse in pulse_times:
        index = snap_to_nearest_beat(pulse, beats)
        if index in seen:
            continue
        seen.add(index)
        snapped.append((index, float(beats[index])))
    return tuple(snapped)


def theoretical_beat_time(beat_index: int, *, bpm: float, offset: float) -> float:
    """按 bpm 反推某一拍的**理论位置**（§5.5.2 ④ 的漂移基准）。

    ⚠️ **基准 = `offset`**（=`beats[0]`，契约的字面义「音频第 0 拍落在时间轴上的时刻」）
    —— **单一真相源**：包里写的 `offset` 与漂移判定用的基准**必须是同一个**，否则
    「包里说一套、标记按另一套算」= 又一个几层各说各话的地方。

    :param beat_index: 拍序号（= `beats[]` 的下标）
    :param bpm: 曲速（bpm）
    :param offset: 网格相位（秒）
    :returns: 理论位置（秒）
    """
    return float(offset) + float(beat_index) * (60.0 / float(bpm))


def detect_drift_markers(
    *,
    pulse_times: Sequence[float],
    beats: Sequence[float],
    bpm: float,
    offset: float,
    threshold: float = DRIFT_THRESHOLD_SECONDS,
) -> tuple[DriftMarker, ...]:
    """判定「拍点漂移」（§5.5.2 ④：偏差 **> 50 ms** → 记漂移）。

    ⚠️ **判的是检测值**（脉冲位置），**不是**落包值（吸附后的拍时间）；
    ⚠️ **不改变吸附结果**、**不自动改网格**（自动修正会把误差散播到全曲）；
    ⚠️ **漂移标记不进包** —— 只在作业上标记。

    :param pulse_times: 检测到的强拍脉冲时刻（秒）
    :param beats: 拍点数组（**严格升序**）
    :param bpm: 曲速（bpm）
    :param offset: 网格相位（秒）
    :param threshold: 漂移阈值（秒，默认 50 ms）
    :returns: 漂移标记（按检测顺序）
    :raises ValueError: `beats` 为空时
    """
    markers: list[DriftMarker] = []
    for pulse in pulse_times:
        index = snap_to_nearest_beat(pulse, beats)
        theoretical = theoretical_beat_time(index, bpm=bpm, offset=offset)
        drift = abs(float(pulse) - theoretical)
        if drift > threshold:
            markers.append(
                DriftMarker(
                    beat_index=index,
                    detected_time=_round_time(float(pulse)),
                    theoretical_time=_round_time(theoretical),
                    drift=_round_time(drift),
                )
            )
    return tuple(markers)


def select_downbeat_beats(
    *,
    salience: Sequence[float],
    beats_per_bar: int = BEATS_PER_BAR,
) -> tuple[int, ...]:
    """**相位 DP**：从拍点的强拍显著度里选出**哪些拍是强拍**。

    **DP 形状**：状态 = 「某一拍在拍内所处的相位」（`beats_per_bar` 个状态，0 = 强拍）；
    转移 = 相位**逐拍前进一位**（4/4 拍 → 每 4 拍一个强拍）；
    增益 = 该拍**是强拍**时累加它的显著度。
    ⚠️ **初值全部写死为 0.0**（四个相位同分）→ **首个强拍落在哪一拍由证据决定**，
    而不是假设它一定在拍 0（音频常常**从弱拍开始** —— §5.5.2 ③ 的 `anchor` 前提）。
    ⚠️ **平局取最小相位下标**（严格大于才替换）→ **确定性**（无随机、无并列歧义）。

    :param salience: 每个拍的强拍显著度（**越大越像强拍**）
    :param beats_per_bar: 每小节拍数（默认 4）
    :returns: 强拍的**拍序号**（= `beats[]` 的下标，升序）
    """
    count = len(salience)
    if count == 0:
        return ()
    scores = [0.0] * beats_per_bar
    for index in range(count):
        next_scores = [_NEG_INF] * beats_per_bar
        for phase in range(beats_per_bar):
            previous = scores[(phase + 1) % beats_per_bar]
            if previous == _NEG_INF:
                continue
            gain = float(salience[index]) if phase == 0 else 0.0
            next_scores[phase] = previous + gain
        scores = next_scores
    best_score = max(scores)
    candidates = [phase for phase in range(beats_per_bar) if scores[phase] == best_score]
    # 末拍相位 → 首拍相位 = (末拍相位 + 拍数 - 1) % 每小节拍数；
    # ⚠️ **并列时取最小的首拍相位** → 「首个强拍尽量靠前」（确定性）。
    first_phase = min((phase + count - 1) % beats_per_bar for phase in candidates)
    return tuple(index for index in range(count) if (index - first_phase) % beats_per_bar == 0)


def _find_break_index(beats: Sequence[float], threshold: float) -> int | None:
    """在一组拍点里找「音乐真中断」的位置（方案 §5.5.2 ⑤）。

    :param beats: 该组的拍点（升序）
    :param threshold: 判为大间隔的阈值（秒）
    :returns: 间隔左侧的**组内下标**；没有大间隔时为 `None`
    """
    for index in range(len(beats) - 1):
        if beats[index + 1] - beats[index] > threshold:
            return index
    return None


def group_eight_counts(
    *,
    beats: Sequence[float],
    anchor: int,
    bpm: float,
    break_gap_ratio: float = BREAK_GAP_RATIO,
) -> tuple[EightCount, ...]:
    """按 §5.5.2 ③ 把拍点**成组**成 8 拍组（**规则不自创**）。

    **逐条对照 §5.5.2**：

    * ③ **组锚点 = downbeat**：`anchor` = **首个 downbeat 的拍序号**（= 它在 `beats[]` 里的下标）；
      第 k 组覆盖拍序号 **`[anchor + 8k, anchor + 8k + 7]`**；
      ⚠️ **anchor 之前的拍不属任何组**（不编造组，也不并入第一组）。
    * §3.2 **`start = beats[beat_start]`、`end = beats[beat_end + 1]`** →
      `end` **可以越过最后一拍**（网格末端的下一个边界 = 末拍 + 一拍时长）。
    * ⑤ **音乐真中断**：跨过大间隔的组**不编造**（`eight_counts` 里不出现该组），
      **下一组用其实际 `beat_start` 续接**（= 大间隔之后的第一拍）。
    * ⑦ **8 拍编号只增不减、不重排**（R11）→ 这里按**出现的顺序**从 1 递增。

    :param beats: 拍点数组（**严格升序**）
    :param anchor: 组锚点 = 首个 downbeat 的拍序号
    :param bpm: 曲速（bpm；用于外推网格末端的下一个边界）
    :param break_gap_ratio: 「大间隔」= 该倍数 × 拍间隔中位数
    :returns: 8 拍组（**至少 8 拍才成组** —— 硬校验 ⑩ 要求 `beat_end < len(beats)`）
    :raises ValueError: `beats` 为空 / `anchor` 越界时
    """
    if not beats:
        raise ValueError("拍点数组为空，无法成组")
    if not 0 <= anchor < len(beats):
        raise ValueError(f"组锚点越界：{anchor}（拍点共 {len(beats)} 项）")
    period = 60.0 / float(bpm)
    intervals = [beats[i + 1] - beats[i] for i in range(len(beats) - 1)]
    median_interval = statistics.median(intervals) if intervals else period
    break_threshold = break_gap_ratio * median_interval

    groups: list[EightCount] = []
    count = len(beats)
    start = anchor
    index = 1
    while start + EIGHT_COUNT_BEATS - 1 < count:
        group_beats = [float(beats[i]) for i in range(start, start + EIGHT_COUNT_BEATS)]
        break_at = _find_break_index(group_beats, break_threshold)
        if break_at is not None:
            # ⚠️ 音乐真中断 → **该组不编造**；下一组从大间隔之后的第一拍续接（§5.5.2 ⑤）。
            start = start + break_at + 1
            continue
        beat_end = start + EIGHT_COUNT_BEATS - 1
        if beat_end + 1 < count:
            end = float(beats[beat_end + 1])
        else:
            # ⚠️ 网格末端的下一个边界（**不在 `beats[]` 里**）—— §3.2 的「end 可越过最后一拍」。
            end = float(beats[beat_end]) + period
        groups.append(
            EightCount(
                index=index,
                start=group_beats[0],
                end=end,
                beat_start=start,
                beat_end=beat_end,
            )
        )
        index += 1
        start += EIGHT_COUNT_BEATS
    return tuple(groups)


def insert_half_beat_cue(
    *,
    grid: BeatGrid,
    beat_index: int,
    time: float,
    note: str = "半拍",
) -> BeatGrid:
    """人工修正：**半拍插入** —— **只加标注点，不新增 `beats[]` 条目**。

    ⚠️ **为什么不能往 `beats[]` 插一项**（方案 §5.5.2 ⑤ + AGENTS.md` §9）：
    往 `beats[]` 里插一项 = **后面所有拍序号整体 +1** → 「拍序号 = `beats[]` 下标」
    与「该组仍覆盖原区间」**不能同时成立** —— 而这条不变量正是本项目的**第一优先级**
    （`AGENTS.md` §7.3.1「节拍网格精度 > 3D 精度 > 脚步精度」）。
    → 半拍只作为 `annotations.cues` 的一个**标注点**（type = `cue`，note 写「半拍」），
    该组仍覆盖 `[beat_start, beat_end]`，拍序号与下标的一一对应**不被破坏**。

    :param grid: 原网格
    :param beat_index: 半拍落在哪两拍之间（**拍序号**，= `beats[]` 的下标）
    :param time: 标注点的绝对时间（秒）
    :param note: 备注（默认「半拍」）
    :returns: **新的**网格（`beats` / `downbeats` / `eight_counts` **逐位不变**，只多一个 cue）
    :raises ValueError: `beat_index` 越界 / `time` 为负时
    """
    if not 0 <= beat_index < len(grid.beats):
        raise ValueError(f"拍序号越界：{beat_index}（拍点共 {len(grid.beats)} 项）")
    if float(time) < 0:
        raise ValueError(f"标注点时刻不能为负：{time!r}")
    cue = BeatCue(t=_round_time(time), type="cue", note=note)
    return replace(grid, cues=(*grid.cues, cue))


def _as_float(value: Any) -> float:
    """把标量 / numpy 标量 / 长度 1 的数组统一成 **float**。

    ⚠️ librosa 的 `beat_track` 返回的曲速在不同版本里可能是 **float**、**numpy 标量**
    或**长度 1 的数组** → 一律归一，避免「某个版本上 float() 报警」的漂移。

    :param value: 原始值
    :returns: 归一后的浮点数
    """
    if hasattr(value, "reshape"):
        flat = [float(item) for item in value.reshape(-1)]
        if not flat:
            raise BeatDetectionError("曲速为空")
        return sum(flat) / len(flat)
    return float(value)


def _round_number(value: float) -> float:
    """把一个数**取整到固定精度**（跨机器**逐位可复现**）。

    :param value: 数值
    :returns: 取整后的数值
    """
    return float(round(float(value), TIME_DECIMALS))


def _assert_strictly_ascending(beats: Sequence[float]) -> None:
    """守卫：拍点**严格升序**（硬校验 ⑤ —— 重复拍时间也算非升序）。

    :param beats: 拍点数组
    :raises BeatDetectionError: 非严格升序时
    """
    for index in range(len(beats) - 1):
        if beats[index + 1] <= beats[index]:
            raise BeatDetectionError(
                f"拍点非严格升序：第 {index} 项 {beats[index]}"
                f" → 第 {index + 1} 项 {beats[index + 1]}"
                "（硬校验 ⑤：重复拍时间也算非升序 → 两个拍序号映射到同一时间）"
            )


def _beat_salience_and_pulses(
    *,
    onset_envelope: Any,
    beat_frames: Sequence[int],
    hop_length: int,
    sample_rate: int,
) -> tuple[list[float], list[float]]:
    """每个拍的**强拍显著度**与**脉冲时刻**（拍帧邻域内的 onset 峰值）。

    ⚠️ **脉冲时刻 ≠ 拍点时刻**：拍点是 librosa 的节拍跟踪结果，脉冲是**音频上的能量峰**
    —— 两者可以差几十毫秒。**漂移判定用的是脉冲**（§5.5.2 ④：「判的是检测值」），
    **落包用的是拍点**（吸附后）。

    :param onset_envelope: onset 强度包络（逐帧）
    :param beat_frames: 拍点的帧号
    :param hop_length: 跳长（帧）
    :param sample_rate: 采样率（Hz）
    :returns: `(显著度列表, 脉冲时刻列表)`（与 `beat_frames` 一一对应）
    """
    salience: list[float] = []
    pulses: list[float] = []
    total = len(onset_envelope)
    for frame in beat_frames:
        low = max(int(frame) - PULSE_SEARCH_RADIUS, 0)
        high = min(int(frame) + PULSE_SEARCH_RADIUS + 1, total)
        if high <= low:
            salience.append(0.0)
            pulses.append(_round_number(int(frame) * hop_length / sample_rate))
            continue
        peak = max(range(low, high), key=lambda index: float(onset_envelope[index]))
        salience.append(float(onset_envelope[peak]))
        pulses.append(_round_number(peak * hop_length / sample_rate))
    return salience, pulses


def detect_beats(
    audio_path: Path,
    *,
    sample_rate: int = AUDIO_SAMPLE_RATE,
    hop_length: int = ANALYSIS_HOP_LENGTH,
) -> BeatGrid:
    """**节拍网格的检测入口**：librosa beat_track + 强拍相位 DP → 8 拍网格候选。

    **流程**（方案 §5.5 的 ③）：

    1. 读音频（16 kHz 单声道）→ `librosa.beat.beat_track` 得到**拍点**与**曲速**；
    2. onset 强度包络 → 每个拍的**强拍显著度**与**脉冲时刻**；
    3. **相位 DP** 选出**哪些拍是强拍**（见 `select_downbeat_beats`）；
    4. **吸附**：强拍脉冲 → **时间上最近的那一拍**（不设容差）→ **落包写吸附后的拍时间**；
    5. **成组**：按 §5.5.2 ③ 把拍点分成 8 拍组（组锚点 = 首个 downbeat 的拍序号）；
    6. **漂移**：按 §5.5.2 ④ 记「拍点漂移」标记（**只作作业标记**）。

    ⚠️ **逐位可复现**：librosa 的 beat_track 是**确定性 DP**（无随机），
    本模块**不引入任何随机源**；拍点时间固定取整到**微秒** → 同一输入两次跑**逐位相同**。

    :param audio_path: 音频路径（`jobs/<job_id>/audio.wav`）
    :param sample_rate: 采样率（Hz）
    :param hop_length: 分析跳长（帧）
    :returns: 节拍网格
    :raises BeatDetectionError: 音频读不了 / 检不出拍点 / 拍点非严格升序时
    """
    # ⚠️ **局部导入 librosa**：它首次导入要拉起 numba 的 JIT（数秒）——
    #   本模块的**纯函数部分**（吸附 / 成组 / 漂移）**不该**被它拖住。
    import librosa

    try:
        signal, actual_rate = librosa.load(str(audio_path), sr=sample_rate, mono=True)
    except Exception as exc:  # 统一转成领域错误（**不静默降级**；原异常挂在 __cause__ 上）
        raise BeatDetectionError(f"音频读取失败：{audio_path}（{exc}）") from exc

    tempo, beat_frames = librosa.beat.beat_track(y=signal, sr=actual_rate, hop_length=hop_length)
    bpm = _round_number(_as_float(tempo))
    frames = [int(frame) for frame in beat_frames]
    beats = tuple(_round_number(frame * hop_length / actual_rate) for frame in frames)
    if not beats:
        raise BeatDetectionError(
            f"检不出拍点：{audio_path}（音频可能没有音乐 / 太短）—— **不编造**拍点"
        )
    _assert_strictly_ascending(beats)

    onset_envelope = librosa.onset.onset_strength(y=signal, sr=actual_rate, hop_length=hop_length)
    salience, pulse_times = _beat_salience_and_pulses(
        onset_envelope=onset_envelope,
        beat_frames=frames,
        hop_length=hop_length,
        sample_rate=actual_rate,
    )
    downbeat_indices = select_downbeat_beats(salience=salience)
    downbeat_pulses = [pulse_times[index] for index in downbeat_indices]

    snapped = snap_downbeats(pulse_times=downbeat_pulses, beats=beats)
    warnings: list[str] = []
    if not snapped:
        # ⚠️ 降级（方案 §5.5.2 ⑧）：没有 downbeats → 以 beats[0] 为组首 + 下标 % 4 == 0 推定强拍。
        snapped = tuple((index, beats[index]) for index in range(0, len(beats), BEATS_PER_BAR))
        warnings.append(
            "downbeats 缺失 → 按「beats[] 下标 % 4 == 0」推定强拍（方案 §5.5.2 ⑧ 的降级）"
        )

    downbeat_times = tuple(time for _, time in snapped)
    anchor = snapped[0][0]
    offset = beats[0]
    eight_counts = group_eight_counts(beats=beats, anchor=anchor, bpm=bpm)
    drift_markers = detect_drift_markers(
        pulse_times=downbeat_pulses, beats=beats, bpm=bpm, offset=offset
    )
    return BeatGrid(
        bpm=bpm,
        offset=offset,
        beats=beats,
        downbeats=downbeat_times,
        eight_counts=eight_counts,
        drift_markers=drift_markers,
        warnings=tuple(warnings),
    )


def build_beat_grid(
    audio_path: Path,
    *,
    sample_rate: int = AUDIO_SAMPLE_RATE,
    hop_length: int = ANALYSIS_HOP_LENGTH,
) -> BeatGrid:
    """节拍网格的**公开入口**（= `detect_beats`，给下游一个稳定的名字）。

    :param audio_path: 音频路径
    :param sample_rate: 采样率（Hz）
    :param hop_length: 分析跳长（帧）
    :returns: 节拍网格
    :raises BeatDetectionError: 音频读不了 / 检不出拍点时
    """
    return detect_beats(audio_path, sample_rate=sample_rate, hop_length=hop_length)


def write_beat_job(*, workspace: Workspace, job_id: str, grid: BeatGrid) -> Path:
    """把网格写进 `jobs/<job_id>/beats.json`（**作业侧**记录）。

    ⚠️ **这份记录含漂移标记 / 提示点 / 降级提醒** —— 它**不进素材包**（R7 + §5.5.2 ④）：
    素材包里只有 `grid.to_package_dict()` 那一份。

    :param workspace: 工作区
    :param job_id: 作业 id
    :param grid: 节拍网格
    :returns: 记录文件路径
    """
    validate_job_id(job_id)
    workspace.ensure_layout()
    workspace.ensure_job(job_id)
    path = workspace.job_file(job_id, "beats.json")
    path.write_text(
        json.dumps(grid.to_job_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return path
