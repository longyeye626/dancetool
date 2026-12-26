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
    DRIFT_THRESHOLD_SECONDS,
    BeatGrid,
    detect_beats,
    detect_drift_markers,
    group_eight_counts,
    insert_half_beat_cue,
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

    markers = detect_drift_markers(pulse_times=[1.06], beats=beats, bpm=120.0, offset=0.0)

    assert len(markers) == 1
    assert markers[0].beat_index == 2
    assert markers[0].drift == pytest.approx(0.06)
    assert markers[0].drift > DRIFT_THRESHOLD_SECONDS


def test_drift_within_threshold_is_not_flagged() -> None:
    """偏差 **≤ 50 ms** → **不记漂移**。"""
    beats = (0.0, 0.5, 1.0, 1.5, 2.0)

    markers = detect_drift_markers(pulse_times=[1.04], beats=beats, bpm=120.0, offset=0.0)

    assert markers == ()


def test_drift_uses_the_detected_value_not_the_snapped_one() -> None:
    """漂移判的是**检测值**（脉冲位置），**不是**落包值（吸附后的拍时间）。"""
    beats = (0.0, 0.5, 1.0, 1.5, 2.0)

    markers = detect_drift_markers(pulse_times=[1.2], beats=beats, bpm=120.0, offset=0.0)

    assert len(markers) == 1
    assert markers[0].detected_time == pytest.approx(1.2)
    assert markers[0].theoretical_time == pytest.approx(1.0)


def test_theoretical_time_uses_the_stored_offset() -> None:
    """理论位置 = **`offset + 拍序号 × 一拍时长`**（与包里写的 `offset` 同一个基准）。"""
    assert theoretical_beat_time(4, bpm=120.0, offset=1.0) == pytest.approx(1.0 + 2.0)


def test_drift_markers_do_not_enter_the_package() -> None:
    """**漂移标记不进包**（只在作业上标记；§5.5.2 ④）。"""
    beats = (0.0, 0.5, 1.0, 1.5, 2.0)
    markers = detect_drift_markers(pulse_times=[1.06], beats=beats, bpm=120.0, offset=0.0)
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

    markers = detect_drift_markers(pulse_times=[1.06], beats=beats, bpm=120.0, offset=0.0)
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

    assert len(hits) == 1
    assert hits[0].startswith("ingest.py:")
    assert "resolve_target_fps" in hits[0]
