"""音频提取（阶段 ② · T12 · `pipeline/audio.py`）。

对应方案 §5.5 处理管线的 **② 音频提取**：「→ **16k 单声道 wav（临时）**」。

**本模块的四条可测口径**：

1. **命令构造是纯函数**（与 `pipeline/ingest.py` 同形）：`build_audio_extract_argv()`
   只返回 argv 列表、**不执行**；执行与构造**分离**（`run_ffmpeg`）。
   ffmpeg 的**发现 / 缺失 / 失败**一律**沿用** `ingest.resolve_ffmpeg_path` / `ingest.run_ffmpeg`
   （**不另写一套 ffmpeg 解析** —— 两个真相源 = 「我明明指定了却跑的是另一个」且**不报错**）。

2. **中间产物只在 `jobs/`、绝不进 `materials/`**（红线 `AGENTS.md` §5 规则 2 / §6、
   R7「素材包不含音频」）：产物固定落在 `jobs/<job_id>/audio.wav`；
   落盘前**显式断言**它落在 `jobs/` 里，落盘后再查它**不在** `materials/` 里。

3. **产物登记可复现**：时长 / 采样率 / 声道数**从产物的 WAV 头读出**（标准库 `wave`），
   **不读时钟、不猜**；读出的头若与「16k 单声道」不符 → **明确抛错**（不静默降级）。

4. **音频是临时产物**：本模块只往 `jobs/` 写东西；它**不进素材包、不进 CDN**
   （`AGENTS.md` §5 规则 2 + R7）。⚠️ `materials/` 下**任何**音频文件都不该存在
   —— `pipeline/store.py` 的守卫只管**视频**后缀，音频这一侧由**本模块自己**守。

**依赖**：ffmpeg（外部可执行文件，**不随 Python 包分发**）。
"""

from __future__ import annotations

import json
import wave
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from pipeline.ingest import (
    FfmpegNotFoundError,
    TranscodeError,
    resolve_ffmpeg_path,
    run_ffmpeg,
)
from pipeline.store import StoreError, Workspace, assert_source_not_in_materials, validate_job_id

__all__ = [
    "AUDIO_CHANNELS",
    "AUDIO_FILENAME",
    "AUDIO_METADATA_FILENAME",
    "AUDIO_SAMPLE_RATE",
    "AudioFormatError",
    "AudioMetadata",
    "FfmpegNotFoundError",
    "TranscodeError",
    "build_audio_extract_argv",
    "extract_audio",
    "read_audio_metadata",
]

#: 音频采样率（Hz）—— 方案 §5.5 的「16k 单声道 wav」。
AUDIO_SAMPLE_RATE: Final[int] = 16000
#: 音频声道数 —— 方案 §5.5 的「单声道」。
AUDIO_CHANNELS: Final[int] = 1
#: 音频中间产物的文件名（落在 `jobs/<job_id>/` 下）。
AUDIO_FILENAME: Final[str] = "audio.wav"
#: 音频登记文件的名（落在 `jobs/<job_id>/` 下；**不进素材包**）。
AUDIO_METADATA_FILENAME: Final[str] = "audio.json"


class AudioFormatError(RuntimeError):
    """音频产物的**格式不符**（不是 16k 单声道 / 读不出 WAV 头）。"""


@dataclass(frozen=True)
class AudioMetadata:
    """音频中间产物的登记信息（**从 WAV 头读出**，可复现）。

    :param path: 产物路径（`jobs/<job_id>/audio.wav`）
    :param duration: 时长（秒）
    :param sample_rate: 采样率（Hz）
    :param channels: 声道数
    :param frames: 采样帧数
    """

    path: Path
    duration: float
    sample_rate: int
    channels: int
    frames: int

    def to_dict(self) -> dict[str, Any]:
        """转成可 JSON 序列化的字典（**不含**绝对路径以外的机器信息）。

        :returns: 字典
        """
        return {
            "path": str(self.path),
            "duration": self.duration,
            "sample_rate": self.sample_rate,
            "channels": self.channels,
            "frames": self.frames,
        }


def build_audio_extract_argv(
    *,
    ffmpeg: Path | str,
    source: Path,
    target: Path,
) -> list[str]:
    """构造音频提取命令（**纯函数**：只返回 argv，不执行）。

    规格（方案 §5.5 的 ②）：**16k 单声道 WAV**。落到磁盘的编码固定为
    **PCM 16-bit**（`pcm_s16le`）—— 无损、无压缩、可被 librosa / soundfile 直接读。

    ⚠️ `-vn`：**不要视频轨**（只取音频）；⚠️ `-ac 1 -ar 16000`：**重采样**到 16k 单声道
    （**不是**「抽一条声道再降采样」的近似 —— ffmpeg 的重采样带抗混叠）。

    :param ffmpeg: ffmpeg 可执行文件路径
    :param source: 源视频路径（**转码后的代理视频**）
    :param target: 输出路径（`jobs/<job_id>/audio.wav`）
    :returns: argv 列表（可直接交给 `subprocess`）
    """
    return [
        str(ffmpeg),
        "-hide_banner",
        "-nostdin",
        "-y",
        "-i",
        str(source),
        "-vn",
        "-ac",
        str(AUDIO_CHANNELS),
        "-ar",
        str(AUDIO_SAMPLE_RATE),
        "-c:a",
        "pcm_s16le",
        "-f",
        "wav",
        str(target),
    ]


def read_audio_metadata(path: Path) -> AudioMetadata:
    """从 **WAV 头**读出音频登记信息（**纯读**，不依赖时钟）。

    ⚠️ **为什么读头而不是信 ffmpeg 的输出**：ffmpeg 的 stderr 是**自由文本**，
    解析它 = 又一个「几层各说各话」的地方；而 WAV 头是**结构化的**。
    ⚠️ 读出的头若不是「16k 单声道」→ **明确抛错**（产物与规格不符 = 数据损坏，
    **不静默降级**成别的采样率继续往下走）。

    :param path: WAV 文件路径
    :returns: 音频登记信息
    :raises AudioFormatError: 读不出 WAV 头 / 不是 16k 单声道时
    """
    try:
        with wave.open(str(path), "rb") as handle:
            channels = handle.getnchannels()
            sample_rate = handle.getframerate()
            frames = handle.getnframes()
            width = handle.getsampwidth()
    except (wave.Error, OSError) as exc:
        raise AudioFormatError(f"读不出 WAV 头：{path}（{exc}）") from exc
    if channels != AUDIO_CHANNELS or sample_rate != AUDIO_SAMPLE_RATE or width != 2:
        raise AudioFormatError(
            f"音频产物格式不符：{path}（声道 {channels} / 采样率 {sample_rate} / 采样位宽 {width}）"
            f"—— 规格要求 {AUDIO_CHANNELS} 声道 / {AUDIO_SAMPLE_RATE} Hz / 16-bit PCM"
        )
    duration = frames / sample_rate if sample_rate else 0.0
    return AudioMetadata(
        path=Path(path),
        duration=duration,
        sample_rate=sample_rate,
        channels=channels,
        frames=frames,
    )


def _assert_audio_in_jobs(path: Path, jobs_root: Path) -> None:
    """守卫：音频中间产物**必须**落在 `jobs/` 里（红线 §6 / R7）。

    :param path: 产物路径
    :param jobs_root: `jobs/` 根目录
    :raises StoreError: 落在 `jobs/` 之外时
    """
    resolved = path.resolve()
    root = jobs_root.resolve()
    if root not in resolved.parents:
        raise StoreError(f"音频中间产物必须落在 jobs/ 下：{resolved}")


def extract_audio(
    *,
    workspace: Workspace,
    job_id: str,
    source_path: Path,
    ffmpeg: Path | str | None = None,
    timeout: float | None = None,
    runner: Callable[[list[str]], str] | None = None,
) -> AudioMetadata:
    """从**代理视频**提取 **16k 单声道 WAV** → `jobs/<job_id>/audio.wav`。

    ⚠️ **红线守卫**：落盘前断言「在 `jobs/` 里」，落盘后断言「**不在** `materials/` 里」
    （R7：素材包**不含音频**；音频中间产物**不进 CDN**）。

    ⚠️ **音频是临时产物**：它随作业存在（`jobs/` 用完即删），
    **不复制**到 `materials/`、**不写进**素材包。

    :param workspace: 工作区
    :param job_id: 作业 id
    :param source_path: 源视频路径（**转码后的代理视频**）
    :param ffmpeg: ffmpeg 路径（**可配置 / 可发现**；`None` → 自动发现）
    :param timeout: ffmpeg 超时秒数（可选）
    :param runner: ffmpeg 执行器（**可注入**；`None` → `run_ffmpeg`）—— 单测据此**不依赖真 ffmpeg**
    :returns: 音频登记信息
    :raises FfmpegNotFoundError: ffmpeg 找不到时
    :raises TranscodeError: 提取失败时
    :raises AudioFormatError: 产物格式不符（不是 16k 单声道）时
    :raises StoreError: 产物落到了 `jobs/` 之外时
    """
    validate_job_id(job_id)
    workspace.ensure_layout()
    workspace.ensure_job(job_id)
    target = workspace.job_file(job_id, AUDIO_FILENAME)
    _assert_audio_in_jobs(target, workspace.jobs_root)

    ffmpeg_path = resolve_ffmpeg_path(ffmpeg)
    argv = build_audio_extract_argv(ffmpeg=ffmpeg_path, source=source_path, target=target)
    execute = run_ffmpeg if runner is None else runner
    execute(argv)

    # ⚠️ 落盘后复查：产物**不得**出现在 `materials/` 里（R7）。
    assert_source_not_in_materials(target, workspace.materials_root)
    metadata = read_audio_metadata(target)
    metadata_path = workspace.job_file(job_id, AUDIO_METADATA_FILENAME)
    metadata_path.write_text(
        json.dumps(metadata.to_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return metadata
