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

**另外五条本棒明确登记的口径**（方案 §5.5.2 ④ / ⑤，审计 **AO1 / AO2 / AO5**）：

* **「拍点漂移」的基准与 `beats[]` 同源**（§5.5.2 ④）：
  漂移量 = **|起音实测位置 − 该拍在 `beats[]` 中的时间|**。
  ⚠️ **基准不是「按全局 bpm 反推的理论位置」**（审计 **AO1 · P2**）：
  那个基准与 `beats[]` **不同源** → 误差**随曲长线性累积** →
  **完美的 120 BPM 网格被判出 11 个「拍点漂移」**（假漂移一堆），
  而**真正偏移的起音反而检不出**（真漂移零检出）→ **规则名不副实**。
  现在的基准 = **实际检出的那一拍** → 网格规则 → 偏差为 0 → **零假漂移**。
* **「音乐真中断」的大间隔判定覆盖整段拍点**（§5.5.2 ⑤，审计 **AO2 · P2**）：
  大间隔 = **2 × 拍间隔中位数**；**跨过大间隔的组一律不编造**，
  **下一组从大间隔之后的第一拍续接** —— **落点在组内与落在组边界，行为一致**。
* **半拍插入只加标注点**（§5.5.2 ⑤）：**不新增 `beats[]` 条目** —— 往 `beats[]` 插一项
  = 后面所有拍序号整体 +1 → 「下标即序号」当场破掉（`AGENTS.md` §9 点名的高危项）。
* **吸附平局取更早的一拍**（§5.5.2 ② 的补充口径，审计 **AO5**）。
* **断点后 8 拍编号跳号**（§5.5.2 ⑦ 的补充口径，审计 **AO5**）：
  因断点被丢弃的组**消耗掉自己的编号** → 后面的组**接着往下数**（R11「不重编号」）。

**依赖**：`librosa`（**ISC**，纯算法库、**不含任何模型权重** —— R1 / R2 无冲突）。
⚠️ **阶段 ② 一律不联网**（审计 **AO9 · P3**）：本模块**不调用任何库的「下载示例数据」接口**
（librosa 的示例音频下载、`pooch` 缓存下载等）→ 管线分析步骤**零网络行为**。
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
    "DRIFT_PULSE_MAX_RADIUS_FRAMES",
    "DRIFT_THRESHOLD_SECONDS",
    "EIGHT_COUNT_BEATS",
    "BeatBreak",
    "BeatCue",
    "BeatDetectionError",
    "BeatGrid",
    "DriftMarker",
    "EightCount",
    "build_beat_grid",
    "detect_beats",
    "detect_drift_markers",
    "find_breaks",
    "group_eight_counts",
    "insert_half_beat_cue",
    "measure_drift",
    "median_beat_interval",
    "read_beat_job",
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
#: ⚠️ **规格已写死这个数**（审计 **AO5 · P3**）：**2 倍中位拍间隔**。
#: 中位数对个别漏检 / 多检稳健。
BREAK_GAP_RATIO: Final[float] = 2.0
#: 强拍脉冲的**窄**搜索窗（以拍帧为中心，左右各取几帧）—— 用于**吸附**与**相位 DP 的显著度**。
PULSE_SEARCH_RADIUS: Final[int] = 1
#: 漂移测量用的**宽**搜索窗上限（帧；16 帧 = 128 ms @ hop 128）。
#:
#: ⚠️ **为什么要比吸附窗宽**（审计 **AO1 · P2**）：窄窗（±8 ms）**看不见**真正偏移的起音
#: （偏移 30 ms 的重音根本进不了窗口）→ 「真漂移零检出」。
#: 宽窗的上限同时受「半拍间隔」约束（见 `_drift_pulse_radius_frames`）——
#: **绝不会把相邻拍点的起音当成这一拍的**。
DRIFT_PULSE_MAX_RADIUS_FRAMES: Final[int] = 16
#: 漂移测量用的**短窗能量帧长**（采样点；16 kHz 下 **256 点 = 16 ms**）。
#:
#: ⚠️ **为什么不用 librosa 的 onset 强度包络**（审计 **AO1 · P2** 的实测结论）：
#: onset 强度（mel 频谱通量）对**孤立瞬态的响应幅度**取决于它在帧内的**子帧相位**
#: → **两个同样响的瞬态，包络响应可以差 3 倍** → 「宽窗里取最强」**不可靠**
#: → 真漂移（起音偏 100 ms）**测不出来**。
#: → 改用**短窗能量**（16 ms 窗的 RMS）：**幅度可比**、**位置误差 ≤ 8 ms** → **可靠**。
#:
#: ⚠️ **为什么不能更短**（实测）：4 ms 窗（64 点）会**漏掉落在两帧之间的瞬态**
#: → 那个瞬态的能量被摊到「只剩衰减尾巴」的帧上 → **偏小一半** → 真漂移又测不出来。
#: ⚠️ **为什么不能更长**：32 ms 窗会把相邻的弱瞬态一起算进来 → 位置误差变大。
ENERGY_FRAME_LENGTH: Final[int] = 256

#: DP 的「不可能」值（转移不可达时用）。
_NEG_INF: Final[float] = float("-inf")


class BeatDetectionError(RuntimeError):
    """节拍检测**失败**（检不出拍点 / 音频读不了 / 拍点非严格升序）—— **不静默降级**。"""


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
    """「拍点漂移」的**一次测量**（> 阈值时它就是标记）。

    :param beat_index: 该强拍对应的**拍序号**（= `beats[]` 的下标）
    :param detected_time: **起音实测位置**（秒）—— onset 强度包络在该拍邻域内的峰值时刻
    :param theoretical_time: **基准位置**（秒）= **该拍在 `beats[]` 中的时间**
        （**与 `beats[]` 同源**；⚠️ **不是**按全局 bpm 反推的幻影位置 —— 审计 AO1）
    :param drift: 偏差（秒，**非负**；按微秒精度取整后参与阈值比较）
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
class BeatBreak:
    """一个「音乐真中断」的**大间隔**（方案 §5.5.2 ⑤）。

    ⚠️ **载体在作业侧**（`jobs/<job_id>/beats.json` 的 `breaks[]`）——
    §5.5.2 ⑤ 要求「在 UI 上标注 break」，**没有载体就没有数据来源**（审计 **AO3 · P3**）。
    **不进素材包**（schema 的 `beats` 块是 `additionalProperties: false`）。

    :param beat_index: 间隔**左侧**的拍序号（最后一拍）
    :param gap_start: 间隔起点（秒）= `beats[beat_index]`
    :param gap_end: 间隔终点（秒）= `beats[beat_index + 1]`
    :param gap_seconds: 间隔长度（秒）
    """

    beat_index: int
    gap_start: float
    gap_end: float
    gap_seconds: float

    def to_dict(self) -> dict[str, Any]:
        """转成可 JSON 序列化的字典（**作业侧记录**）。

        :returns: 字典
        """
        return {
            "beat_index": self.beat_index,
            "gap_start": self.gap_start,
            "gap_end": self.gap_end,
            "gap_seconds": self.gap_seconds,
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
    :param breaks: 「音乐真中断」的大间隔（**只作作业标记** —— 不进包**）
    :param cues: 提示点（如「半拍」标注点）
    :param warnings: 降级 / 提醒（**只作作业标记** —— 不进包**）
    """

    bpm: float
    offset: float
    beats: tuple[float, ...]
    downbeats: tuple[float, ...]
    eight_counts: tuple[EightCount, ...]
    drift_markers: tuple[DriftMarker, ...] = ()
    breaks: tuple[BeatBreak, ...] = ()
    cues: tuple[BeatCue, ...] = ()
    warnings: tuple[str, ...] = ()

    def to_package_dict(self) -> dict[str, Any]:
        """转成素材包 `beats` 块（**不含**漂移标记 / 断点 / 提示点 / 降级提醒）。

        ⚠️ 漂移标记、断点与降级提醒刻意不在这里（方案 §5.5.2 ④ / ⑤）：
        它们是**检测侧**的结论，**写进包**就会出现「下标对得上、时间对不上」的分裂。
        ⚠️ **`cues` 也不在本块内** —— 半拍标注点属于 `annotations.cues`，
        **由组装器（T18）**用 `to_annotations_cues()` 写进 `annotations.cues`（审计 **AO4 · P3**）。

        :returns: 字典（**字段名照 schema**）
        """
        return {
            "bpm": self.bpm,
            "offset": self.offset,
            "beats": list(self.beats),
            "downbeats": list(self.downbeats),
            "eight_counts": [group.to_dict() for group in self.eight_counts],
        }

    def to_annotations_cues(self) -> list[dict[str, Any]]:
        """转成素材包 `annotations.cues[]` 的内容（**半拍标注点的进包通道**）。

        ⚠️ **为什么单独给一个入口**（审计 **AO4 · P3**）：
        `to_package_dict()` 是 `beats` 块的序列化器，而 schema 的 `beats` 块是
        `additionalProperties: false` → **提示点塞不进那一块**；
        若组装器只调 `to_package_dict()`，半拍信息就**静默丢失**（schema 不会响）。
        → 本函数是提示点**唯一的进包通道**，组装器（T18）必须调用它。

        :returns: 字典列表（**字段名照 schema**）
        """
        return [cue.to_dict() for cue in self.cues]

    def to_job_dict(self) -> dict[str, Any]:
        """转成**作业侧**的完整记录（**含**漂移标记 / 断点 / 提示点 / 降级提醒）。

        ⚠️ 这份记录落在 `jobs/<job_id>/beats.json`，**不进素材包**（R7 + §5.5.2 ④ / ⑤）。

        :returns: 字典
        """
        payload = self.to_package_dict()
        payload["drift_markers"] = [marker.to_dict() for marker in self.drift_markers]
        payload["breaks"] = [item.to_dict() for item in self.breaks]
        payload["cues"] = [cue.to_dict() for cue in self.cues]
        payload["warnings"] = list(self.warnings)
        return payload


def _round_time(value: float) -> float:
    """把时间**取整到微秒**（固定精度 → 跨机器**逐位可复现**）。

    :param value: 时间（秒）
    :returns: 取整后的时间（秒）
    """
    return float(round(float(value), TIME_DECIMALS))


def median_beat_interval(beats: Sequence[float]) -> float:
    """拍间隔的**中位数**（秒）—— 「一拍有多长」的稳健估计。

    ⚠️ **为什么用中位数而不是均值**：个别漏检 / 多检会拉走均值，
    中位数对它们稳健（方案 §5.5.2 ⑤ 的「大间隔」阈值就建立在它上面）。

    :param beats: 拍点数组（**严格升序**）
    :returns: 拍间隔中位数（秒）；**不足两拍**时返回 `0.0`
    """
    intervals = [float(beats[index + 1]) - float(beats[index]) for index in range(len(beats) - 1)]
    if not intervals:
        return 0.0
    return float(statistics.median(intervals))


def snap_to_nearest_beat(time: float, beats: Sequence[float]) -> int:
    """把一个时刻**吸附到时间上最近的那一拍**（**不设容差** —— 审计 T3 写死）。

    ⚠️ **平局取更早的那一拍**（严格小于才替换）→ **确定性**，不依赖实现细节
    （方案 §5.5.2 ② 的补充口径；审计 **AO5 · P3**）。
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


def theoretical_beat_time(beat_index: int, *, beats: Sequence[float]) -> float:
    """某一拍的**基准位置**（= 漂移基准；方案 §5.5.2 ④）。

    ⚠️ **基准 = 实际检出的那一拍**（`beats[]` 的下标对应项）—— **与 `beats[]` 同源**。
    ⚠️ **不是**「按全局 bpm 反推的理论位置」（审计 **AO1 · P2**）：
    那个基准与 `beats[]` **不同源** → 误差**随曲长线性累积**
    → **数学上完美的网格被判出满屏假漂移**，而**真正偏移的起音反而检不出**。
    → 现在漂移量 = **|起音实测位置 − 本函数返回的位置|**：
    网格规则 → 偏差为 0 → **零假漂移**；起音不在拍上 → 偏差显现 → **真漂移能检出**。

    :param beat_index: 拍序号（= `beats[]` 的下标）
    :param beats: 拍点数组（**严格升序**）
    :returns: 基准位置（秒）
    :raises ValueError: `beats` 为空 / 拍序号越界时
    """
    if not beats:
        raise ValueError("拍点数组为空，无法取基准位置")
    if not 0 <= beat_index < len(beats):
        raise ValueError(f"拍序号越界：{beat_index}（拍点共 {len(beats)} 项）")
    return float(beats[beat_index])


def measure_drift(
    *,
    pulse_times: Sequence[float],
    beats: Sequence[float],
) -> tuple[DriftMarker, ...]:
    """测量每个起音脉冲相对**同源基准**的偏差（**不按阈值过滤**）。

    ⚠️ **为什么把「测量」与「判定」分开**：阈值以下的偏差也是**信息**
    （例如「这一拍的起音偏了 30 ms」—— 虽然不构成漂移，但人看得见）；
    而**只有**超过阈值的才叫「漂移标记」。
    → `measure_drift()` 是**测量**，`detect_drift_markers()` 是**判定**。

    :param pulse_times: 检测到的起音脉冲时刻（秒）
    :param beats: 拍点数组（**严格升序**）
    :returns: 每个脉冲一条测量（按输入顺序）
    :raises ValueError: `beats` 为空时
    """
    if not beats:
        raise ValueError("拍点数组为空，无法测量漂移")
    measurements: list[DriftMarker] = []
    for pulse in pulse_times:
        index = snap_to_nearest_beat(pulse, beats)
        baseline = theoretical_beat_time(index, beats=beats)
        drift = _round_time(abs(float(pulse) - baseline))
        measurements.append(
            DriftMarker(
                beat_index=index,
                detected_time=_round_time(float(pulse)),
                theoretical_time=_round_time(baseline),
                drift=drift,
            )
        )
    return tuple(measurements)


def detect_drift_markers(
    *,
    pulse_times: Sequence[float],
    beats: Sequence[float],
    threshold: float = DRIFT_THRESHOLD_SECONDS,
) -> tuple[DriftMarker, ...]:
    """判定「拍点漂移」（§5.5.2 ④：偏差 **> 50 ms** → 记漂移）。

    ⚠️ **判的是起音实测位置**（onset 峰值），**不是**落包值（吸附后的拍时间）；
    ⚠️ **不改变吸附结果**、**不自动改网格**（自动修正会把误差散播到全曲）；
    ⚠️ **漂移标记不进包** —— 只在作业上标记。

    ⚠️ **边界比较用「取整到微秒后的 drift 值」**（审计 **AO6 · P3**）：
    二进制浮点会让「恰好 50 ms」变成 `0.050000000000000044 > 0.05` → **被误判为漂移**。
    → 先取整再比较：**恰好 50 ms 不标记**，**> 50 ms 才标记**。

    :param pulse_times: 检测到的起音脉冲时刻（秒）
    :param beats: 拍点数组（**严格升序**）
    :param threshold: 漂移阈值（秒，默认 50 ms）
    :returns: 漂移标记（按检测顺序）
    :raises ValueError: `beats` 为空时
    """
    return tuple(
        marker
        for marker in measure_drift(pulse_times=pulse_times, beats=beats)
        if marker.drift > threshold
    )


def find_breaks(
    *,
    beats: Sequence[float],
    break_gap_ratio: float = BREAK_GAP_RATIO,
) -> tuple[BeatBreak, ...]:
    """找出整段拍点里的「音乐真中断」大间隔（方案 §5.5.2 ⑤）。

    **判据**：相邻拍点间隔 **> `break_gap_ratio` × 拍间隔中位数**（默认 **2 倍**）。

    ⚠️ **必须覆盖整段拍点**（审计 **AO2 · P2**）：
    只在「候选组的 8 拍之内」找间隔 → **落点在组边界上的大间隔永远看不见**
    → 一段静默被**整段吞进一个 8 拍组**（实测组时长 8.5 s，而正常是 4.0 s）
    → **同一条规则在两种落点下行为不一致**，且**不报错**。
    → 现在**先在整段上判定**，再据此决定「哪些组不编造」。

    :param beats: 拍点数组（**严格升序**）
    :param break_gap_ratio: 「大间隔」= 该倍数 × 拍间隔中位数
    :returns: 断点列表（按时间升序）
    :raises ValueError: 拍点非严格升序时
    """
    _assert_strictly_ascending(beats)
    median_interval = median_beat_interval(beats)
    if median_interval <= 0:
        return ()
    threshold = float(break_gap_ratio) * median_interval
    breaks: list[BeatBreak] = []
    for index in range(len(beats) - 1):
        gap_start = float(beats[index])
        gap_end = float(beats[index + 1])
        if gap_end - gap_start > threshold:
            breaks.append(
                BeatBreak(
                    beat_index=index,
                    gap_start=_round_time(gap_start),
                    gap_end=_round_time(gap_end),
                    gap_seconds=_round_time(gap_end - gap_start),
                )
            )
    return tuple(breaks)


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
    * ⑤ **音乐真中断**：**跨过大间隔的组一律不编造**（`eight_counts` 里不出现该组），
      **下一组从大间隔之后的第一拍续接**（= 大间隔右侧的第一拍）。
      ⚠️ **落点在组内与落在组边界，行为一致**（审计 **AO2 · P2**）：
      判据是「**这一组的时间跨度里有没有大间隔**」，
      而不是「大间隔有没有落在这一组的 8 拍之内」。
    * ⑦ **8 拍编号只增不减、不重排**（R11）→ 这里按**出现的顺序**从 1 递增；
      ⚠️ **因断点被丢弃的组消耗掉自己的编号**（**跳号**，审计 **AO5 · P3**）：
      音乐里的「第 2 个 8 拍」在包里仍然是 **2**。

    :param beats: 拍点数组（**严格升序**）
    :param anchor: 组锚点 = 首个 downbeat 的拍序号
    :param bpm: 曲速（bpm；用于外推网格末端的下一个边界）
    :param break_gap_ratio: 「大间隔」= 该倍数 × 拍间隔中位数
    :returns: 8 拍组（**至少 8 拍才成组** —— 硬校验 ⑩ 要求 `beat_end < len(beats)`）
    :raises ValueError: `beats` 为空 / `anchor` 越界时
    :raises BeatDetectionError: 拍点非严格升序时（审计 **AO10 · P3**）
    """
    if not beats:
        raise ValueError("拍点数组为空，无法成组")
    if not 0 <= anchor < len(beats):
        raise ValueError(f"组锚点越界：{anchor}（拍点共 {len(beats)} 项）")
    # ⚠️ **成组前先验升序**（审计 AO10）：否则会产出 `end < start` 的非法组
    #   （schema 表达不了「end > start」→ 非法组进包也不会被拒）。
    _assert_strictly_ascending(beats)
    period = 60.0 / float(bpm)
    breaks = find_breaks(beats=beats, break_gap_ratio=break_gap_ratio)
    break_positions = {item.beat_index for item in breaks}

    groups: list[EightCount] = []
    count = len(beats)
    start = anchor
    index = 1
    while start + EIGHT_COUNT_BEATS - 1 < count:
        # ⚠️ **这一组的时间跨度里有没有大间隔**（组内落点与组边界落点**同一判据**）：
        #   跨度 = [beats[start], beats[start + 8]]（末拍 + 下一拍的边界）。
        #   落在 [start, start + 7] 的间隔都在跨度之内（含「最后一拍与下一拍之间」那一条
        #   —— 它正是**组边界落点**的情形，审计 AO2 的实测漏检就发生在这里）。
        crossed = [
            position for position in sorted(break_positions) if start <= position <= start + 7
        ]
        if crossed:
            # ⚠️ 音乐真中断 → **该组不编造**；下一组从**最后一个断点之后的第一拍**续接。
            start = crossed[-1] + 1
            # ⚠️ **被丢弃的组消耗掉自己的编号**（跳号；R11「不重编号」）。
            index += 1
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
                start=float(beats[start]),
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


def _beat_salience_and_pulses(
    *,
    onset_envelope: Any,
    beat_frames: Sequence[int],
    hop_length: int,
    sample_rate: int,
) -> tuple[list[float], list[float]]:
    """每个拍的**强拍显著度**与**脉冲时刻**（拍帧邻域内的 onset 峰值，**窄窗**）。

    ⚠️ **脉冲时刻 ≠ 拍点时刻**：拍点是 librosa 的节拍跟踪结果，脉冲是**音频上的能量峰**
    —— 两者可以差几十毫秒。**落包用的是拍点**（吸附后）；
    **漂移判定用的是「宽窗」的起音实测位置**（见 `_drift_pulse_times`）。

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


def _drift_pulse_radius_frames(
    *,
    beats: Sequence[float],
    hop_length: int,
    sample_rate: int,
) -> int:
    """漂移测量的**宽窗半径**（帧）。

    **上限** = `DRIFT_PULSE_MAX_RADIUS_FRAMES`（128 ms）；
    **同时**不超过**半拍间隔**（帧）—— 否则宽窗会**吃到相邻拍点的起音**
    → 把邻居的强音当成这一拍的 → 假漂移。

    :param beats: 拍点数组（**严格升序**）
    :param hop_length: 跳长（帧）
    :param sample_rate: 采样率（Hz）
    :returns: 半径（帧，≥ 1）
    """
    interval = median_beat_interval(beats)
    hop_seconds = float(hop_length) / float(sample_rate)
    if interval <= 0:
        return DRIFT_PULSE_MAX_RADIUS_FRAMES
    half_interval_frames = int(interval / 2.0 / hop_seconds)
    return max(1, min(DRIFT_PULSE_MAX_RADIUS_FRAMES, half_interval_frames))


def _energy_pulse_times(
    *,
    energy: Any,
    beat_frames: Sequence[int],
    hop_length: int,
    sample_rate: int,
    radius_frames: int,
) -> list[float]:
    """每个拍的**起音实测位置**（**宽窗**内的**短窗能量**峰值）。

    ⚠️ **为什么用短窗能量而不是 onset 强度**（审计 **AO1 · P2** 的实测结论）：
    onset 强度（mel 频谱通量）对**孤立瞬态的响应幅度**取决于瞬态在帧内的**子帧相位**
    → **同样响的两个瞬态，包络响应可以差 3 倍** → 「窗内取最强」不可靠
    → 真漂移（起音偏 100 ms）**测不出来**。
    → 短窗能量（4 ms 窗的 RMS）：**位置精度 ±4 ms、幅度可比**。

    ⚠️ **为什么必须用宽窗**：窄窗（±8 ms）**看不见**真正偏移的起音 → 「真漂移零检出」。

    :param energy: 短窗能量包络（逐帧）
    :param beat_frames: 拍点的帧号
    :param hop_length: 跳长（帧）
    :param sample_rate: 采样率（Hz）
    :param radius_frames: 搜索半径（帧）
    :returns: 起音实测位置列表（秒；与 `beat_frames` 一一对应）
    """
    total = len(energy)
    pulses: list[float] = []
    for frame in beat_frames:
        low = max(int(frame) - int(radius_frames), 0)
        high = min(int(frame) + int(radius_frames) + 1, total)
        if high <= low:
            pulses.append(_round_number(int(frame) * hop_length / sample_rate))
            continue
        peak = max(range(low, high), key=lambda index: float(energy[index]))
        pulses.append(_round_number(peak * hop_length / sample_rate))
    return pulses


def detect_beats(
    audio_path: Path,
    *,
    sample_rate: int = AUDIO_SAMPLE_RATE,
    hop_length: int = ANALYSIS_HOP_LENGTH,
    drift_threshold: float = DRIFT_THRESHOLD_SECONDS,
) -> BeatGrid:
    """**节拍网格的检测入口**：librosa beat_track + 强拍相位 DP → 8 拍网格候选。

    **流程**（方案 §5.5 的 ③）：

    1. 读音频（16 kHz 单声道）→ `librosa.beat.beat_track` 得到**拍点**与**曲速**；
    2. onset 强度包络 → 每个拍的**强拍显著度**与**脉冲时刻**（窄窗）；
    3. **相位 DP** 选出**哪些拍是强拍**（见 `select_downbeat_beats`）；
    4. **吸附**：强拍脉冲 → **时间上最近的那一拍**（不设容差）→ **落包写吸附后的拍时间**；
    5. **成组**：按 §5.5.2 ③ 把拍点分成 8 拍组（组锚点 = 首个 downbeat 的拍序号）；
    6. **断点**：整段拍点上的**大间隔**（§5.5.2 ⑤）→ 落 `jobs/<id>/beats.json`；
    7. **漂移**：按 §5.5.2 ④ 记「拍点漂移」标记（**只作作业标记**）。

    ⚠️ **逐位可复现**：librosa 的 beat_track 是**确定性 DP**（无随机），
    本模块**不引入任何随机源**；拍点时间固定取整到**微秒** → 同一输入两次跑**逐位相同**。

    :param audio_path: 音频路径（`jobs/<job_id>/audio.wav`)
    :param sample_rate: 采样率（Hz）
    :param hop_length: 分析跳长（帧）
    :param drift_threshold: 漂移阈值（秒；默认 **50 ms** = 方案 §5.5.2 ④ 的写死值）
    :returns: 节拍网格
    :raises BeatDetectionError: 音频读不了 / 检不出拍点 / 拍点非严格升序时
    """
    # ⚠️ **局部导入 librosa**：它首次导入要拉起 numba 的 JIT（数秒）——
    #   本模块的**纯函数部分**（吸附 / 成组 / 漂移）**不该**被它拖住。
    # ⚠️ **只调算法接口**：**不碰** librosa 的示例数据下载接口（会联网 —— 审计 AO9）。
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
    energy = librosa.feature.rms(
        y=signal, frame_length=ENERGY_FRAME_LENGTH, hop_length=hop_length, center=True
    )[0]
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
    breaks = find_breaks(beats=beats)
    # ⚠️ **漂移用「宽窗」的起音实测位置**（审计 AO1）：窄窗看不见真正偏移的起音。
    radius = _drift_pulse_radius_frames(beats=beats, hop_length=hop_length, sample_rate=actual_rate)
    wide_pulses = _energy_pulse_times(
        energy=energy,
        beat_frames=frames,
        hop_length=hop_length,
        sample_rate=actual_rate,
        radius_frames=radius,
    )
    drift_pulses = [wide_pulses[index] for index in downbeat_indices]
    drift_markers = detect_drift_markers(
        pulse_times=drift_pulses, beats=beats, threshold=drift_threshold
    )
    return BeatGrid(
        bpm=bpm,
        offset=offset,
        beats=beats,
        downbeats=downbeat_times,
        eight_counts=eight_counts,
        drift_markers=drift_markers,
        breaks=breaks,
        warnings=tuple(warnings),
    )


def build_beat_grid(
    audio_path: Path,
    *,
    sample_rate: int = AUDIO_SAMPLE_RATE,
    hop_length: int = ANALYSIS_HOP_LENGTH,
    drift_threshold: float = DRIFT_THRESHOLD_SECONDS,
) -> BeatGrid:
    """节拍网格的**公开入口**（= `detect_beats`，给下游一个稳定的名字）。

    :param audio_path: 音频路径
    :param sample_rate: 采样率（Hz）
    :param hop_length: 分析跳长（帧）
    :param drift_threshold: 漂移阈值（秒；默认 **50 ms**）
    :returns: 节拍网格
    :raises BeatDetectionError: 音频读不了 / 检不出拍点时
    """
    return detect_beats(
        audio_path,
        sample_rate=sample_rate,
        hop_length=hop_length,
        drift_threshold=drift_threshold,
    )


def read_beat_job(*, workspace: Workspace, job_id: str) -> BeatGrid:
    """读回 `jobs/<job_id>/beats.json` 里的节拍网格（**节拍那一格的产物**）。

    ⚠️ **为什么要有读口**（组包接线 · **T21-B1**）：节拍网格**已经算好了**、
    躺在作业目录里 → **重算一遍**既慢、又可能与节拍那一格的结论**不一致**
    （两处各说各话 → 素材包里的拍点与候选标注里的拍点对不上，**且不报错**）
    → 这里**读盘上的那一份**。

    ⚠️ **漂移标记 / 断点 / 降级提醒**也一并读回（它们是**作业侧**信息，
    **不进素材包** · `to_package_dict` 那条路不碰它们）。

    :param workspace: 工作区
    :param job_id: 作业 id
    :returns: 节拍网格
    :raises BeatDetectionError: 产物不在 / 读不出 / 形状不对时
    """
    validate_job_id(job_id)
    path = workspace.job_file(job_id, "beats.json")
    if not path.is_file():
        raise BeatDetectionError(f"缺少节拍产物：{path}（节拍阶段没跑过？）")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BeatDetectionError(f"节拍产物读不出来：{path}（{exc}）") from exc
    if not isinstance(payload, dict):
        raise BeatDetectionError(f"节拍产物格式不对（要对象）：{path}")
    try:
        grid = BeatGrid(
            bpm=float(payload["bpm"]),
            offset=float(payload["offset"]),
            beats=tuple(float(item) for item in payload["beats"]),
            downbeats=tuple(float(item) for item in payload["downbeats"]),
            eight_counts=tuple(
                EightCount(
                    index=int(item["index"]),
                    start=float(item["start"]),
                    end=float(item["end"]),
                    beat_start=int(item["beat_start"]),
                    beat_end=int(item["beat_end"]),
                )
                for item in payload["eight_counts"]
            ),
            drift_markers=tuple(
                DriftMarker(
                    beat_index=int(item["beat_index"]),
                    detected_time=float(item["detected_time"]),
                    theoretical_time=float(item["theoretical_time"]),
                    drift=float(item["drift"]),
                )
                for item in payload.get("drift_markers") or ()
            ),
            breaks=tuple(
                BeatBreak(
                    beat_index=int(item["beat_index"]),
                    gap_start=float(item["gap_start"]),
                    gap_end=float(item["gap_end"]),
                    gap_seconds=float(item["gap_seconds"]),
                )
                for item in payload.get("breaks") or ()
            ),
            cues=tuple(
                BeatCue(t=float(item["t"]), type=str(item["type"]), note=str(item["note"]))
                for item in payload.get("cues") or ()
            ),
            warnings=tuple(str(item) for item in payload.get("warnings") or ()),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise BeatDetectionError(f"节拍产物的形状不对：{path}（{exc}）") from exc
    return grid


def write_beat_job(*, workspace: Workspace, job_id: str, grid: BeatGrid) -> Path:
    """把网格写进 `jobs/<job_id>/beats.json`（**作业侧**记录）。

    ⚠️ **这份记录含漂移标记 / 断点 / 提示点 / 降级提醒** —— 它**不进素材包**
    （R7 + §5.5.2 ④ / ⑤）：素材包里只有 `grid.to_package_dict()` 那一份。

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
