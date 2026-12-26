"""`pipeline/audio.py` 的单测（阶段 ② · T12）。

覆盖：**argv 纯函数**（16k / 单声道 / WAV）· **产物只在 `jobs/`、绝不在 `materials/`** ·
**ffmpeg 缺失 / 失败 → 明确抛错** · **产物头登记**（时长 / 采样率 / 声道数）。

⚠️ 本文件**不联网、不依赖真 ffmpeg**：ffmpeg 一律走**注入的执行器**，
「产物」由标准库 `wave` 现写。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pipeline.audio import (
    AUDIO_CHANNELS,
    AUDIO_FILENAME,
    AUDIO_METADATA_FILENAME,
    AUDIO_SAMPLE_RATE,
    AudioFormatError,
    build_audio_extract_argv,
    extract_audio,
    read_audio_metadata,
)
from pipeline.ingest import FfmpegNotFoundError, TranscodeError
from pipeline.store import Workspace
from synthetic_audio import write_tone_wav

#: 音频文件后缀（**判据独立写死**，不从被测代码抄 → 否则恒真）。
AUDIO_SUFFIXES = frozenset({".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma"})


def _fake_ffmpeg(tmp_path: Path) -> Path:
    """造一个「存在」的 ffmpeg 假文件（`resolve_binary` 只看文件是否存在）。

    :param tmp_path: 临时目录
    :returns: 假 ffmpeg 路径
    """
    fake = tmp_path / "ffmpeg.exe"
    fake.write_bytes(b"not a real binary")
    return fake


def _audio_files(root: Path) -> list[Path]:
    """递归找出目录下的**音频文件**（红线 §5 规则 2 / R7 的判据）。

    :param root: 搜索根目录
    :returns: 命中的文件路径（已排序）
    """
    if not root.exists():
        return []
    return sorted(
        path for path in root.rglob("*") if path.is_file() and path.suffix.lower() in AUDIO_SUFFIXES
    )


# ---------------------------------------------------------------- argv 纯函数


def test_argv_requests_16k_mono_wav() -> None:
    """argv **纯函数**：命令里有 16k / 单声道 / WAV / 不要视频轨。"""
    argv = build_audio_extract_argv(
        ffmpeg="ffmpeg", source=Path("proxy.mp4"), target=Path("audio.wav")
    )

    assert argv[0] == "ffmpeg"
    assert "-vn" in argv
    assert argv[argv.index("-ar") + 1] == str(AUDIO_SAMPLE_RATE) == "16000"
    assert argv[argv.index("-ac") + 1] == str(AUDIO_CHANNELS) == "1"
    assert argv[argv.index("-f") + 1] == "wav"
    assert argv[argv.index("-c:a") + 1] == "pcm_s16le"
    assert argv[-1] == "audio.wav"
    assert argv[argv.index("-i") + 1] == "proxy.mp4"


def test_argv_does_not_execute_anything(tmp_path: Path) -> None:
    """argv 构造**不碰磁盘**（纯函数：只返回列表）。"""
    target = tmp_path / "audio.wav"

    build_audio_extract_argv(ffmpeg="ffmpeg", source=Path("proxy.mp4"), target=target)

    assert not target.exists()


def test_argv_is_a_list_of_strings() -> None:
    """argv 是**字符串列表**（可直接交给 subprocess）。"""
    argv = build_audio_extract_argv(
        ffmpeg="ffmpeg", source=Path("proxy.mp4"), target=Path("audio.wav")
    )

    assert isinstance(argv, list)
    assert all(isinstance(item, str) for item in argv)


# ---------------------------------------------------------------- 提取编排


def test_extract_audio_writes_into_jobs_only(tmp_path: Path) -> None:
    """产物落在 **`jobs/<job_id>/`** 下，**`materials/` 里一个音频文件都没有**（R7）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    workspace.ensure_job("job_001")
    source = write_tone_wav(tmp_path / "proxy.wav", seconds=0.5)

    def runner(argv: list[str]) -> str:
        write_tone_wav(Path(argv[-1]), seconds=0.5)
        return ""

    metadata = extract_audio(
        workspace=workspace,
        job_id="job_001",
        source_path=source,
        ffmpeg=_fake_ffmpeg(tmp_path),
        runner=runner,
    )

    produced = workspace.job_file("job_001", AUDIO_FILENAME)
    assert produced.is_file()
    assert produced.parent == workspace.jobs_root / "job_001"
    assert _audio_files(workspace.materials_root) == []
    assert metadata.sample_rate == AUDIO_SAMPLE_RATE
    assert metadata.channels == AUDIO_CHANNELS


def test_extract_audio_registers_metadata_file_in_jobs(tmp_path: Path) -> None:
    """登记文件 `audio.json` 也落在 `jobs/` 下（**不进素材包**）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    source = write_tone_wav(tmp_path / "proxy.wav", seconds=0.5)

    def runner(argv: list[str]) -> str:
        write_tone_wav(Path(argv[-1]), seconds=0.5)
        return ""

    extract_audio(
        workspace=workspace,
        job_id="job_002",
        source_path=source,
        ffmpeg=_fake_ffmpeg(tmp_path),
        runner=runner,
    )

    registered = workspace.job_file("job_002", AUDIO_METADATA_FILENAME)
    assert registered.is_file()
    assert registered.parent.parent == workspace.jobs_root
    assert _audio_files(workspace.materials_root) == []


def test_extract_audio_reports_duration_and_rate(tmp_path: Path) -> None:
    """登记的**时长 / 采样率 / 声道数**从 WAV 头读出（**不读时钟、不猜**）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    source = write_tone_wav(tmp_path / "proxy.wav", seconds=0.5)

    def runner(argv: list[str]) -> str:
        write_tone_wav(Path(argv[-1]), seconds=0.5)
        return ""

    metadata = extract_audio(
        workspace=workspace,
        job_id="job_003",
        source_path=source,
        ffmpeg=_fake_ffmpeg(tmp_path),
        runner=runner,
    )

    assert metadata.sample_rate == 16000
    assert metadata.channels == 1
    assert metadata.frames == 8000
    assert metadata.duration == pytest.approx(0.5)


def test_extract_audio_raises_when_ffmpeg_missing(tmp_path: Path) -> None:
    """ffmpeg **找不到 → 明确抛错**（**不静默降级**）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    source = write_tone_wav(tmp_path / "proxy.wav", seconds=0.1)

    with pytest.raises(FfmpegNotFoundError):
        extract_audio(
            workspace=workspace,
            job_id="job_004",
            source_path=source,
            ffmpeg=tmp_path / "definitely-missing-ffmpeg",
            runner=lambda argv: "",
        )


def test_extract_audio_propagates_ffmpeg_failure(tmp_path: Path) -> None:
    """ffmpeg **失败 → 明确抛错**（异常**不被吞掉**）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    source = write_tone_wav(tmp_path / "proxy.wav", seconds=0.1)

    def failing(argv: list[str]) -> str:
        raise TranscodeError("假的 ffmpeg 失败")

    with pytest.raises(TranscodeError):
        extract_audio(
            workspace=workspace,
            job_id="job_005",
            source_path=source,
            ffmpeg=_fake_ffmpeg(tmp_path),
            runner=failing,
        )


def test_read_audio_metadata_rejects_wrong_sample_rate(tmp_path: Path) -> None:
    """产物**不是 16k** → 明确抛错（**不静默降级**成别的采样率）。"""
    wrong = write_tone_wav(tmp_path / "wrong.wav", seconds=0.1, sample_rate=44100)

    with pytest.raises(AudioFormatError):
        read_audio_metadata(wrong)


def test_read_audio_metadata_rejects_stereo(tmp_path: Path) -> None:
    """产物**不是单声道** → 明确抛错。"""
    stereo = write_tone_wav(tmp_path / "stereo.wav", seconds=0.1, channels=2)

    with pytest.raises(AudioFormatError):
        read_audio_metadata(stereo)


def test_read_audio_metadata_rejects_non_wav(tmp_path: Path) -> None:
    """**读不出 WAV 头** → 明确抛错。"""
    broken = tmp_path / "broken.wav"
    broken.write_bytes(b"definitely not a RIFF header")

    with pytest.raises(AudioFormatError):
        read_audio_metadata(broken)
