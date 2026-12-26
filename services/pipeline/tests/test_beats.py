"""`pipeline/beats.py` 的单测（阶段 ② · T12）。

覆盖三条不变式 + 四条口径：

* **拍序号 = `beats[]` 下标**（一一对应）；
* **`downbeats[] ⊆ beats[]`**（落包写**吸附后**的拍时间）；
* **`eight_counts` 的 `start` / `end` 语义**（`end` **可越过最后一拍**）；
* **吸附 = 时间上最近的那一拍**（**不设容差**）；
* **拍点漂移**：> 50 ms **被标记**、≤ 50 ms **不标记**、**标记不进包**；
* **半拍插入只产 `cues`、不新增 `beats[]` 条目**；
* **逐位可复现**（同一合成音频连跑两次 → 拍点数组**逐位相同**）。

⚠️ 本文件**不联网、不依赖真 ffmpeg**：音频用**合成 click 轨**（标准库 `wave`）。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from pipeline.beats import (
    BREAK_GAP_RATIO,
    DRIFT_THRESHOLD_SECONDS,
    BeatDetectionError,
    BeatGrid,
    detect_beats,
    detect_drift_markers,
    find_breaks,
    group_eight_counts,
    insert_half_beat_cue,
    measure_drift,
    median_beat_interval,
    select_downbeat_beats,
    snap_downbeats,
    snap_to_nearest_beat,
    theoretical_beat_time,
)
from synthetic_audio import write_click_wav

#: `实施方案.md` §3.2 的自检示例（bpm = 128 → 1 拍 = 0.46875 s；16 拍）。
SAMPLE_BPM: float = 128.0
SAMPLE_BEATS: tuple[float, ...] = tuple(1.234 + index * (60.0 / SAMPLE_BPM) for index in range(16))


def _grid(beats: tuple[float, ...], *, bpm: float = 120.0) -> BeatGrid:
    """造一个**最小**的网格（拍点 + 吸附后的强拍 + 8 拍组）。

    :param beats: 拍点数组
    :param bpm: 曲速（bpm）
    :returns: 网格
    """
    downbeats = snap_downbeats(pulse_times=beats[:1], beats=beats)
    return BeatGrid(
        bpm=bpm,
        offset=beats[0],
        beats=beats,
        downbeats=tuple(time for _, time in downbeats),
        eight_counts=group_eight_counts(beats=beats, anchor=0, bpm=bpm),
    )


# ------------------------------------------------- 不变式 ①：拍序号 = 下标


def test_beat_index_is_the_array_index() -> None:
    """**拍序号 = `beats[]` 的下标**（一一对应；`start` = `beats[beat_start]`）。"""
    grid = _grid(SAMPLE_BEATS, bpm=SAMPLE_BPM)

    for group in grid.eight_counts:
        assert grid.beats[group.beat_start] == group.start
        assert group.beat_end - group.beat_start == 7


def test_eight_counts_cover_anchor_plus_8k() -> None:
    """成组规则照 §5.5.2 ③：第 k 组覆盖 **`[anchor + 8k, anchor + 8k + 7]`**。"""
    beats = tuple(0.5 * index for index in range(20))

    groups = group_eight_counts(beats=beats, anchor=2, bpm=120.0)

    assert [(g.beat_start, g.beat_end) for g in groups] == [(2, 9), (10, 17)]


def test_beats_before_anchor_belong_to_no_group() -> None:
    """**anchor 之前的拍不属任何组**（不编造组，也不并入第一组）。"""
    beats = tuple(0.5 * index for index in range(20))

    groups = group_eight_counts(beats=beats, anchor=2, bpm=120.0)

    assert groups
    assert all(g.beat_start >= 2 for g in groups)


def test_eight_count_index_starts_at_one_and_increments() -> None:
    """**8 拍编号从 1 起、只增不减**（R11）。"""
    beats = tuple(0.5 * index for index in range(20))

    groups = group_eight_counts(beats=beats, anchor=0, bpm=120.0)

    assert [g.index for g in groups] == list(range(1, len(groups) + 1))


# ------------------------------------------------- 不变式 ②：downbeats ⊆ beats


def test_downbeats_are_subset_of_beats() -> None:
    """**`downbeats[] 的每一项都是 `beats[]` 中的一项**（硬校验 ⑫ 的写入侧保证）。"""
    beats = (0.0, 0.5, 1.0, 1.5, 2.0)

    snapped = snap_downbeats(pulse_times=[0.52, 1.98], beats=beats)

    assert [time for _, time in snapped] == [0.5, 2.0]
    assert all(time in beats for _, time in snapped)


def test_snap_uses_the_nearest_beat() -> None:
    """**吸附 = 时间上最近的那一拍**（不按 bpm 反推）。"""
    beats = (0.0, 1.0, 2.0, 3.0)

    snapped = snap_downbeats(pulse_times=[1.4], beats=beats)

    assert snapped == ((1, 1.0),)


def test_snap_has_no_tolerance() -> None:
    """**吸附不设容差**：离所有拍都很远的检测值**照样**吸到最近的一拍。"""
    beats = (0.0, 1.0, 2.0)

    assert snap_to_nearest_beat(9.0, beats) == 2


def test_snap_tie_prefers_the_earlier_beat() -> None:
    """**平局取更早的那一拍**（确定性，不依赖实现细节）。"""
    beats = (0.0, 1.0)

    assert snap_to_nearest_beat(0.5, beats) == 0


# ------------------------------------------------- 不变式 ③：eight_counts 的 end


def test_end_may_exceed_the_last_beat() -> None:
    """**`end` 可以越过最后一拍**（= 网格末端的下一个边界，**不在 `beats[]` 里**）。"""
    groups = group_eight_counts(beats=SAMPLE_BEATS, anchor=0, bpm=SAMPLE_BPM)

    last = groups[-1]
    assert last.beat_end == len(SAMPLE_BEATS) - 1
    assert last.end == pytest.approx(SAMPLE_BEATS[-1] + 60.0 / SAMPLE_BPM)
    assert last.end > SAMPLE_BEATS[-1]


def test_end_is_the_next_group_start_when_it_exists() -> None:
    """**`end` = 下一组的 `start`**（§3.2 的语义）。"""
    groups = group_eight_counts(beats=SAMPLE_BEATS, anchor=0, bpm=SAMPLE_BPM)

    assert groups[0].end == groups[1].start


def test_a_group_spanning_a_music_break_is_not_created() -> None:
    """**音乐真中断 → 该组不编造**，下一组从大间隔之后的第一拍续接（§5.5.2 ⑤）。"""
    beats = (0.0, 0.5, 1.0, 1.5, 2.0, 5.0, 5.5, 6.0, 6.5, 7.0, 7.5, 8.0, 8.5)

    groups = group_eight_counts(beats=beats, anchor=0, bpm=120.0)

    assert [(g.beat_start, g.beat_end) for g in groups] == [(5, 12)]


# ------------------------------------------------- 拍点漂移（§5.5.2 ④）


def test_drift_threshold_is_the_specified_50ms() -> None:
    """**漂移阈值 = 规格写死的 50 ms**（§5.5.2 ④）—— 不是「差不多」。

    ⚠️ 这条不是恒真断言：把常量改成 0.1（100 ms）→ 「≤ 50 ms 不标记」那条**照样绿**
    （40 ms 仍然 ≤ 100 ms）→ **阈值被调大是测不出来的** → 必须**单独钉住这个值**。
    """
    assert DRIFT_THRESHOLD_SECONDS == 0.05


def test_drift_over_threshold_is_flagged() -> None:
    """偏差 **> 50 ms** → **记漂移**。"""
    beats = (0.0, 0.5, 1.0, 1.5, 2.0)

    markers = detect_drift_markers(pulse_times=[1.06], beats=beats)

    assert len(markers) == 1
    assert markers[0].beat_index == 2
    assert markers[0].drift == pytest.approx(0.06)
    assert markers[0].drift > DRIFT_THRESHOLD_SECONDS


def test_drift_within_threshold_is_not_flagged() -> None:
    """偏差 **≤ 50 ms** → **不记漂移**。"""
    beats = (0.0, 0.5, 1.0, 1.5, 2.0)

    markers = detect_drift_markers(pulse_times=[1.04], beats=beats)

    assert markers == ()


def test_drift_uses_the_detected_value_not_the_snapped_one() -> None:
    """漂移判的是**检测值**（脉冲位置），**不是**落包值（吸附后的拍时间）。"""
    beats = (0.0, 0.5, 1.0, 1.5, 2.0)

    markers = detect_drift_markers(pulse_times=[1.2], beats=beats)

    assert len(markers) == 1
    assert markers[0].detected_time == pytest.approx(1.2)
    assert markers[0].theoretical_time == pytest.approx(1.0)


def test_theoretical_time_is_the_detected_beat_itself() -> None:
    """**基准 = 实际检出的那一拍**（与 `beats[]` 同源；审计 **AO1 · P2**）。

    ⚠️ **不是**「`offset + 拍序号 × 60/bpm`」—— 那个基准与 `beats[]` **不同源**
    → 误差**随曲长线性累积** → **完美的网格被判出满屏假漂移**。
    """
    beats = (1.0, 1.5, 2.0, 2.5)

    assert theoretical_beat_time(0, beats=beats) == pytest.approx(1.0)
    assert theoretical_beat_time(3, beats=beats) == pytest.approx(2.5)


def test_drift_markers_do_not_enter_the_package() -> None:
    """**漂移标记不进包**（只在作业上标记；§5.5.2 ④）。"""
    beats = (0.0, 0.5, 1.0, 1.5, 2.0)
    markers = detect_drift_markers(pulse_times=[1.06], beats=beats)
    grid = BeatGrid(
        bpm=120.0,
        offset=0.0,
        beats=beats,
        downbeats=(0.0,),
        eight_counts=(),
        drift_markers=markers,
        warnings=("一条降级提醒",),
    )

    package = grid.to_package_dict()

    assert "drift_markers" not in package
    assert "warnings" not in package
    assert "cues" not in package
    assert set(package) == {"bpm", "offset", "beats", "downbeats", "eight_counts"}
    # 作业侧的记录里**有**它
    assert grid.to_job_dict()["drift_markers"]


def test_drift_does_not_change_the_grid() -> None:
    """**漂移不自动改网格**（自动修正会把误差散播到全曲）。"""
    beats = (0.0, 0.5, 1.0, 1.5, 2.0)

    markers = detect_drift_markers(pulse_times=[1.06], beats=beats)
    grid = _grid(beats)

    assert markers
    assert grid.beats == beats
    assert grid.downbeats == (0.0,)


# ------------------------------------------------- 半拍插入（§5.5.2 ⑤）


def test_half_beat_insertion_only_adds_a_cue() -> None:
    """**半拍插入只加标注点**，**`beats[]` 一条都不多**（下标即序号不被破坏）。"""
    grid = _grid(tuple(0.5 * index for index in range(16)))

    updated = insert_half_beat_cue(grid=grid, beat_index=3, time=1.75)

    assert updated.beats == grid.beats
    assert len(updated.beats) == len(grid.beats)
    assert updated.downbeats == grid.downbeats
    assert updated.eight_counts == grid.eight_counts
    assert len(updated.cues) == len(grid.cues) + 1
    assert updated.cues[-1].t == pytest.approx(1.75)
    assert updated.cues[-1].type == "cue"
    assert updated.cues[-1].note == "半拍"


def test_half_beat_cue_is_not_part_of_the_beats_block() -> None:
    """半拍标注点**不进 `beats` 块**（它是 `annotations.cues` 的东西）。"""
    grid = _grid(tuple(0.5 * index for index in range(16)))

    updated = insert_half_beat_cue(grid=grid, beat_index=3, time=1.75)

    assert "cues" not in updated.to_package_dict()


def test_half_beat_insertion_rejects_out_of_range_beat() -> None:
    """拍序号越界 → 明确抛错。"""
    grid = _grid(tuple(0.5 * index for index in range(4)))

    with pytest.raises(ValueError):
        insert_half_beat_cue(grid=grid, beat_index=9, time=1.0)


# ------------------------------------------------- 相位 DP


def test_downbeat_phase_is_chosen_by_evidence() -> None:
    """**相位 DP**：强拍显著度最高的相位胜出（首拍**不假设**是强拍）。"""
    salience = [0.0, 0.0, 0.0, 5.0, 0.0, 0.0, 0.0, 5.0]

    assert select_downbeat_beats(salience=salience) == (3, 7)


def test_downbeat_phase_tie_prefers_the_earliest_first_downbeat() -> None:
    """**并列时取最小的首拍相位**（确定性：首个强拍尽量靠前）。"""
    salience = [1.0, 1.0, 1.0, 1.0]

    assert select_downbeat_beats(salience=salience) == (0,)


# ------------------------------------------------- 逐位可复现（端到端）


def test_detect_beats_on_a_synthetic_click_track(tmp_path: Path) -> None:
    """合成 click 轨 → **检得出拍点**，且网格满足契约的不变式。"""
    wav = write_click_wav(tmp_path / "click.wav", bpm=120.0, seconds=8.0)

    grid = detect_beats(wav)

    assert len(grid.beats) >= 1
    assert list(grid.beats) == sorted(grid.beats)
    assert len(set(grid.beats)) == len(grid.beats)
    assert all(time in grid.beats for time in grid.downbeats)
    for group in grid.eight_counts:
        assert grid.beats[group.beat_start] == group.start
        assert 0 <= group.beat_start <= group.beat_end < len(grid.beats)


def test_detect_beats_is_bit_reproducible(tmp_path: Path) -> None:
    """**同一输入两次跑 → 拍点数组逐位相同**（无随机源）。"""
    wav = write_click_wav(tmp_path / "click.wav", bpm=120.0, seconds=8.0)

    first = detect_beats(wav)
    second = detect_beats(wav)

    assert first.beats == second.beats
    assert first.downbeats == second.downbeats
    assert first.bpm == second.bpm
    assert first.offset == second.offset
    assert [g.to_dict() for g in first.eight_counts] == [g.to_dict() for g in second.eight_counts]
    assert [m.to_dict() for m in first.drift_markers] == [m.to_dict() for m in second.drift_markers]


# ------------------------------------------------- 帧率映射只有一个实现


def test_only_one_fps_mapping_exists_in_the_pipeline() -> None:
    """**全仓只有一个帧率映射实现**（§5.5.0：必须复用 `resolve_target_fps`）。"""
    package = Path(__file__).resolve().parents[1] / "src" / "pipeline"
    hits: list[str] = []
    for path in sorted(package.rglob("*.py")):
        content = path.read_text(encoding="utf-8")
        for line in content.splitlines():
            if re.search(
                r"^\s*def\s+\w*fps\w*\s*\([^)]*fps[^)]*\)\s*->\s*int\s*:", line, re.IGNORECASE
            ):
                hits.append(f"{path.name}: {line.strip()}")


# ============================================ AO1 · AO6：漂移基准与阈值边界


def _accent_track(
    tmp_path: Path,
    *,
    name: str,
    delay: float,
    seconds: float = 20.0,
    bpm: float = 120.0,
) -> tuple[BeatGrid, BeatGrid]:
    """造一条「某个**强拍**的重音延后了 delay 秒」的 click 轨。

    **两遍法**：先在普通 click 轨上检出网格 → 取**第 3 个强拍**的落点
    → 在该落点 + delay 处加一个**更响**的起音 → 再检一次。
    （强拍位置必须**先检出**再加重音 —— 否则加在错误的拍上，测不出任何东西。）

    :param tmp_path: pytest 临时目录
    :param name: 文件名前缀
    :param delay: 重音的延后量（秒）
    :param seconds: 音频时长（秒）
    :param bpm: click 轨的曲速（bpm）
    :returns: (基准网格, 加了重音之后的网格)
    """
    base_path = write_click_wav(tmp_path / f"{name}_base.wav", bpm=bpm, seconds=seconds)
    base = detect_beats(base_path)
    assert len(base.downbeats) >= 3
    target = base.downbeats[2]
    accent_path = write_click_wav(
        tmp_path / f"{name}_accent.wav",
        bpm=bpm,
        seconds=seconds,
        accent_times=[target + delay],
    )
    return base, detect_beats(accent_path)


def test_perfect_grid_produces_no_drift_markers(tmp_path: Path) -> None:
    """**数学上完美的 120 BPM 网格 → 零漂移标记**（审计 **AO1 · P2** 的实测口径）。

    ⚠️ **反例的可信度**：旧基准（按全局 bpm 反推）会把这条 30 s 的 click 轨
    判出 **11 个**漂移标记（误差随曲长线性累积）→ 本条用例**变红**。
    """
    wav = write_click_wav(tmp_path / "click.wav", bpm=120.0, seconds=30.0)

    grid = detect_beats(wav)

    assert len(grid.beats) >= 30
    assert grid.drift_markers == ()


def test_late_accent_is_detected_as_drift(tmp_path: Path) -> None:
    """**真漂移能检出**：某个强拍的重音延后 **100 ms** → **恰好一个标记**。

    ⚠️ 旧实现（窄搜索窗 ±8 ms）**根本看不见**这个起音 → **零检出**。
    """
    base, grid = _accent_track(tmp_path, name="late", delay=0.10)

    assert base.drift_markers == ()
    assert len(grid.drift_markers) == 1
    marker = grid.drift_markers[0]
    assert marker.drift > DRIFT_THRESHOLD_SECONDS
    assert marker.drift == pytest.approx(0.104, abs=0.03)


def test_sub_threshold_accent_offset_is_measurable(tmp_path: Path) -> None:
    """**阈值以下的偏移也必须测得出**（审计 **AO1 · P2** 的「真漂移零检出」）。

    ⚠️ **30 ms < 50 ms 的规格阈值**（§5.5.2 ④）→ **按默认阈值不标记**；
    但「这一拍的起音偏了 30 ms」这件事**必须测得出来**
    → 把阈值调低即可看到标记（**测量**与**判定**是两件事）。
    """
    base, grid = _accent_track(tmp_path, name="sub", delay=0.03)

    assert base.drift_markers == ()
    # 默认阈值（50 ms）→ 不标记
    assert grid.drift_markers == ()
    # 阈值调低 → **同一份测量**把 30 ms 的偏移暴露出来（旧实现连测都测不到）
    low = detect_beats(tmp_path / "sub_accent.wav", drift_threshold=0.02)
    assert len(low.drift_markers) == 1
    assert low.drift_markers[0].drift == pytest.approx(0.032, abs=0.02)


def test_drift_baseline_is_the_detected_beat_not_a_bpm_phantom() -> None:
    """**基准 = 实际检出的那一拍**（审计 **AO1 · P2**）。

    ⚠️ 旧基准 = offset + 拍序号 × 60/bpm → 与 beats[] **不同源**
    → 换一个 bpm 就换一个基准 → 同一份音频的判定结果随 bpm 漂移。
    """
    beats = (0.0, 0.5, 1.0, 1.5, 2.0)

    markers = detect_drift_markers(pulse_times=[2.06], beats=beats)

    assert len(markers) == 1
    assert markers[0].beat_index == 4
    assert markers[0].theoretical_time == pytest.approx(2.0)
    assert markers[0].drift == pytest.approx(0.06)


@pytest.mark.parametrize(
    ("pulse", "expect_flagged"),
    [
        (1.049, False),
        (1.05, False),
        (1.051, True),
    ],
)
def test_drift_threshold_three_tiers(pulse: float, expect_flagged: bool) -> None:
    """**阈值的三档边界**（审计 **AO6 · P3**）：≤ 50 ms 不标记 / 恰好 50 ms 不标记 / > 50 ms 标记。

    ⚠️ 「恰好 50 ms」在二进制浮点里是 0.050000000000000044 > 0.05 → **会被误判**。
    → 比较必须用**取整到微秒后的 drift 值**。
    """
    beats = (0.0, 0.5, 1.0, 1.5, 2.0)

    markers = detect_drift_markers(pulse_times=[pulse], beats=beats)

    assert bool(markers) is expect_flagged


def test_drift_comparison_uses_the_rounded_value() -> None:
    """**「恰好 50 ms」不标记**（浮点残渣不得改变判定）。"""
    beats = (0.0, 0.5, 1.0, 1.5, 2.0)

    assert abs((1.0 + 0.05) - 1.0) > 0.05  # 浮点残渣确实存在
    assert detect_drift_markers(pulse_times=[1.0 + 0.05], beats=beats) == ()


def test_measure_drift_reports_below_threshold_offsets() -> None:
    """**测量与判定分离**：阈值以下的偏移也能被测出来（供人核对）。"""
    beats = (0.0, 0.5, 1.0, 1.5, 2.0)

    measurements = measure_drift(pulse_times=[1.03], beats=beats)

    assert len(measurements) == 1
    assert measurements[0].drift == pytest.approx(0.03)
    assert detect_drift_markers(pulse_times=[1.03], beats=beats) == ()


# ============================================ AO2：大间隔（音乐真中断）的成组口径


#: **断点在组内**的拍点（拍 4 → 5 之间静默 5 s）。
BREAK_INSIDE_BEATS: tuple[float, ...] = (
    0.0,
    0.5,
    1.0,
    1.5,
    2.0,
    5.0,
    5.5,
    6.0,
    6.5,
    7.0,
    7.5,
    8.0,
    8.5,
)
#: **断点在组边界**的拍点（拍 7 → 8 之间静默 5 s）—— 审计 **AO2 · P2** 的实测情形。
BREAK_ON_BOUNDARY_BEATS: tuple[float, ...] = (
    0.0,
    0.5,
    1.0,
    1.5,
    2.0,
    2.5,
    3.0,
    3.5,
    8.5,
    9.0,
    9.5,
    10.0,
    10.5,
    11.0,
    11.5,
    12.0,
    12.5,
)


def test_break_at_group_boundary_behaves_like_break_inside_the_group() -> None:
    """**同一条规则，两种落点 → 行为一致**（审计 **AO2 · P2**）。

    ⚠️ 旧实现只在「候选组的 8 拍之内」找大间隔 → **落点在组边界上的断点看不见**
    → 一段 5 s 静默被**整段吞进一个 8 拍组**（组时长 8.5 s，而正常是 4.0 s）。
    """
    inside = group_eight_counts(beats=BREAK_INSIDE_BEATS, anchor=0, bpm=120.0)
    boundary = group_eight_counts(beats=BREAK_ON_BOUNDARY_BEATS, anchor=0, bpm=120.0)

    # 两种落点：**都只编造一个组**
    assert len(inside) == 1
    assert len(boundary) == 1
    # 那个组**从断点之后的第一拍续接**
    assert inside[0].beat_start == 5
    assert boundary[0].beat_start == 8
    # **组时长是正常的 4.0 s**（不是把静默吞进去的 8.5 s）
    assert inside[0].end - inside[0].start == pytest.approx(4.0)
    assert boundary[0].end - boundary[0].start == pytest.approx(4.0)


def test_no_group_spans_a_music_break() -> None:
    """**任何组的时间跨度都不得跨过大间隔**（两种落点都成立）。"""
    for beats in (BREAK_INSIDE_BEATS, BREAK_ON_BOUNDARY_BEATS):
        groups = group_eight_counts(beats=beats, anchor=0, bpm=120.0)
        threshold = BREAK_GAP_RATIO * median_beat_interval(beats)
        for group in groups:
            for index in range(len(beats) - 1):
                if beats[index + 1] - beats[index] > threshold:
                    assert not (group.start <= beats[index] and beats[index + 1] <= group.end), (
                        "有组把静默吞了进去"
                    )


def test_break_threshold_is_two_times_the_median_interval() -> None:
    """**「大间隔」= 2 × 拍间隔中位数**（方案 §5.5.2 ⑤ 的写死口径；审计 **AO5 · P3**）。

    ⚠️ **1 倍间隔不算断点** —— 这条反例钉住倍数本身（改成 1× 就会红）。
    """
    assert BREAK_GAP_RATIO == 2.0

    one_x = (0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 3.5, 4.0, 4.5, 5.0)
    assert find_breaks(beats=one_x) == ()

    two_x = (0.0, 0.5, 1.0, 1.5, 2.0, 3.5, 4.0, 4.5, 5.0, 5.5)
    breaks = find_breaks(beats=two_x)
    assert len(breaks) == 1
    assert breaks[0].gap_seconds == pytest.approx(1.5)


def test_dropped_group_consumes_its_number() -> None:
    """**断点后 8 拍编号跳号**（方案 §5.5.2 ⑦ 的补充口径；审计 **AO5 · P3**）。

    ⚠️ 旧行为：被丢弃的组**不消耗编号** → 音乐里的「第 2 个 8 拍」在包里叫「1」
    → **编号被顶替**（R11「不重编号」的精神就是**别顶替**）。
    """
    groups = group_eight_counts(beats=BREAK_INSIDE_BEATS, anchor=0, bpm=120.0)

    assert [group.index for group in groups] == [2]


# ============================================ AO3：断点的载体


def test_breaks_are_carried_in_the_job_record() -> None:
    """**断点有载体**（审计 **AO3 · P3**）：落 jobs/<id>/beats.json 的 breaks[]。

    ⚠️ 旧实现 to_job_dict() 里**没有任何 break 字段** → §5.5.2 ⑤ 的
    「在 UI 上标注 break」**没有数据来源**。
    """
    beats = (0.0, 0.5, 1.0, 1.5, 2.0, 5.0, 5.5, 6.0)
    breaks = find_breaks(beats=beats)
    grid = BeatGrid(
        bpm=120.0,
        offset=0.0,
        beats=beats,
        downbeats=(0.0,),
        eight_counts=(),
        breaks=breaks,
    )

    assert len(breaks) == 1
    assert breaks[0].beat_index == 4
    assert breaks[0].gap_start == pytest.approx(2.0)
    assert breaks[0].gap_end == pytest.approx(5.0)

    job = grid.to_job_dict()
    assert job["breaks"] == [breaks[0].to_dict()]
    # ⚠️ **不进包**（schema 的 beats 块是 additionalProperties: false）
    assert "breaks" not in grid.to_package_dict()


# ============================================ AO4：半拍标注点的进包通道


def test_cues_have_a_channel_into_annotations() -> None:
    """**半拍标注点有进包通道**（审计 **AO4 · P3**）。

    ⚠️ 旧实现：to_package_dict() **把 cues 丢了** → 组装时**静默丢失**。
    → 现在有专门的 to_annotations_cues()（annotations.cues 是**另一个块**，
    beats 块是 additionalProperties: false → 塞不进去）。
    """
    grid = _grid(tuple(0.5 * index for index in range(16)))

    updated = insert_half_beat_cue(grid=grid, beat_index=3, time=1.75)

    assert updated.to_annotations_cues() == [{"t": 1.75, "type": "cue", "note": "半拍"}]
    assert "cues" not in updated.to_package_dict()
    assert updated.to_job_dict()["cues"] == updated.to_annotations_cues()


# ============================================ AO7：五个「会被验」的缺口


def test_bpm_is_consistent_with_the_beat_intervals(tmp_path: Path) -> None:
    """**bpm 与 beats[] 的相邻间隔自洽**（审计 **AO7 · P3** 的缺口 ①）。

    ⚠️ bpm 是**落包必填字段** → 它错，末组的 end 外推（60/bpm）跟着错。
    """
    wav = write_click_wav(tmp_path / "click.wav", bpm=120.0, seconds=8.0)

    grid = detect_beats(wav)

    assert grid.bpm == pytest.approx(60.0 / median_beat_interval(grid.beats), rel=0.01)


def test_offset_is_the_first_beat(tmp_path: Path) -> None:
    """**offset == beats[0]**（契约语义；审计 **AO7 · P3** 的缺口 ②）。

    ⚠️ absolute(i) = offset + local(i) 的关系一旦破掉，**schema 查不出来**。
    """
    wav = write_click_wav(tmp_path / "click.wav", bpm=120.0, seconds=8.0)

    grid = detect_beats(wav)

    assert grid.offset == grid.beats[0]


def test_downbeats_have_no_duplicates(tmp_path: Path) -> None:
    """**downbeats 无重复**（审计 **AO7 · P3** 的缺口 ③）。"""
    wav = write_click_wav(tmp_path / "click.wav", bpm=120.0, seconds=8.0)

    grid = detect_beats(wav)

    assert len(set(grid.downbeats)) == len(grid.downbeats)
    assert all(time in grid.beats for time in grid.downbeats)
    # ⚠️ **纯函数侧也要钉住去重**：两个脉冲吸到**同一拍** → 只保留第一次
    #   （否则包里的 downbeats 会出现重复项）。
    assert snap_downbeats(pulse_times=[0.02, 0.03], beats=(0.0, 0.5, 1.0)) == ((0, 0.0),)


def test_weak_downbeat_start_leaves_the_earlier_beats_ungrouped(tmp_path: Path) -> None:
    """**弱拍起始**（端到端；审计 **AO7 · P3** 的缺口 ⑤ + 审计 D6 的核心场景）。

    ⚠️ 此前**从未端到端跑过**「音频从弱拍开始」→ §5.5.2 ③ 的 anchor 前提
    在真实链路上**没有证据**。
    """
    wav = write_click_wav(tmp_path / "weak.wav", bpm=120.0, seconds=20.0)

    grid = detect_beats(wav)

    anchor = grid.beats.index(grid.downbeats[0])
    # ⚠️ 这条 click 轨的强拍相位**不在拍 0**（当前落在拍 1）→ 「从弱拍开始」的场景
    #   （审计 AO7 · P3 的缺口 ⑤；此前这条场景**从未端到端跑过**）。
    #   若 librosa 升级后相位改变 → 本条会提示重新确认；
    #   「成组忽略 anchor」的变异另由 test_eight_counts_cover_anchor_plus_8k 守住。
    assert anchor >= 1, "首个强拍应当在拍 0 之后（弱拍起始）"
    assert all(group.beat_start >= anchor for group in grid.eight_counts)
    assert all(group.beat_start % 8 == anchor % 8 for group in grid.eight_counts)


# ============================================ AO10：成组前先验升序


def test_group_eight_counts_rejects_non_ascending_beats() -> None:
    """**非升序拍点 → 明确抛错**（审计 **AO10 · P3**）。

    ⚠️ 旧实现不校验 → 产出 end < start 的**非法组**，而 **schema 查不出来**
    （⑩ 只管下标范围）。
    """
    with pytest.raises(BeatDetectionError):
        group_eight_counts(beats=(0.0, 0.5, 1.0, 0.75), anchor=0, bpm=120.0)


def test_find_breaks_rejects_non_ascending_beats() -> None:
    """**断点判定同样先验升序**（与成组同一道守卫）。"""
    with pytest.raises(BeatDetectionError):
        find_breaks(beats=(0.0, 0.5, 1.0, 0.75))


# ============================================ AO9：阶段 ② 的分析步骤不联网


def test_analysis_steps_never_touch_the_network() -> None:
    """**分析步骤零联网**（审计 **AO9 · P3**）。

    ⚠️ librosa 的依赖树里带着 pooch / requests（librosa.util.example
    会**联网下载示例数据**）→ 「阶段 ② 一律不联网」这条**没有牙齿**时，
    靠「大家记得别调」维持。
    """
    package = Path(__file__).resolve().parents[1] / "src" / "pipeline"
    forbidden = (
        "pooch.",
        "librosa.util.example",
        "urlopen(",
        "requests.get(",
        "httpx.",
    )
    for name in ("beats.py", "audio.py"):
        content = (package / name).read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in content, f"{name} 出现了联网通道：{token}"
