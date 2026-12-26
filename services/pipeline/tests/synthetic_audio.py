"""合成音频（**测试用**）。

⚠️ **不联网、不依赖真 ffmpeg、不依赖任何 fixture 文件** —— 全部用**标准库**现算
（标准库 `wave` 写 WAV；数学全用 `math`，**不引 numpy**）。

用途：
* `test_audio.py` —— 造一个「ffmpeg 真的产出了 16k 单声道 WAV」的**产物**，
  让被测代码读它的头、登记时长 / 采样率 / 声道数；
* `test_beats.py` —— 造一条 **click 轨**（等间隔脉冲）当音乐，让 librosa 能检出拍点。
"""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

#: 合成音频的采样率（Hz）—— 与 `pipeline.audio.AUDIO_SAMPLE_RATE` 一致。
SAMPLE_RATE: int = 16000
#: click 的宽度（采样点）。
CLICK_WIDTH: int = 200
#: click 的衰减常数（采样点）。
CLICK_DECAY: int = 40


def _pcm(value: float) -> bytes:
    """把 [-1, 1] 的浮点采样值编码成 **16-bit PCM**（小端）。

    :param value: 采样值
    :returns: 两字节
    """
    clipped = max(-1.0, min(1.0, float(value)))
    return struct.pack("<h", int(clipped * 32767))


def write_click_wav(
    path: Path,
    *,
    bpm: float = 120.0,
    seconds: float = 8.0,
    sample_rate: int = SAMPLE_RATE,
    offset: float = 0.0,
) -> Path:
    """写一条 **click 轨**（等间隔脉冲）—— 合成音乐的最小可用形态。

    :param path: 输出路径
    :param bpm: click 间隔对应的曲速（bpm）
    :param seconds: 总时长（秒）
    :param sample_rate: 采样率（Hz）
    :param offset: 第一个 click 的时刻（秒）
    :returns: 输出路径
    """
    period = 60.0 / float(bpm)
    total = int(seconds * sample_rate)
    payload = bytearray()
    next_click = float(offset)
    for index in range(total):
        moment = index / sample_rate
        while next_click <= moment:
            next_click += period
        phase = (moment - (next_click - period)) * sample_rate
        value = 0.8 * math.exp(-phase / CLICK_DECAY) if phase < CLICK_WIDTH else 0.0
        payload += _pcm(value)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(bytes(payload))
    return path


def write_tone_wav(
    path: Path,
    *,
    frequency: float = 440.0,
    seconds: float = 0.5,
    sample_rate: int = SAMPLE_RATE,
    channels: int = 1,
) -> Path:
    """写一段**单音**（默认 16k 单声道）—— 用来测「产物格式不符」的守卫。

    :param path: 输出路径
    :param frequency: 频率（Hz）
    :param seconds: 时长（秒）
    :param sample_rate: 采样率（Hz）
    :param channels: 声道数
    :returns: 输出路径
    """
    total = int(seconds * sample_rate)
    frame = bytearray()
    for index in range(total):
        value = 0.5 * math.sin(2.0 * math.pi * frequency * index / sample_rate)
        sample = _pcm(value)
        for _ in range(channels):
            frame += sample
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(bytes(frame))
    return path
