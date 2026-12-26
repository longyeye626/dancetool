"""**可选**的真 ffmpeg 集成测试（阶段 ② · T11）。

⚠️ **默认不跑**：只有显式设置环境变量 `DANCETOOL_RUN_FFMPEG_TESTS=1` 才会执行
（理由：本机 ffmpeg 的**版本 / 编码器可用性**因机器而异；CI 门禁不该被它绑住）。

它证明的是「**真实转码链路**能跑通」（合成一段测试视频 → 转码 → 原片用完即删），
而**不是**任何门禁判据 —— 门禁判据在 `test_ingest.py`（全部注入，**不依赖真 ffmpeg**）。
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from pipeline.ingest import (
    FfmpegNotFoundError,
    SourceSpec,
    ingest,
    resolve_ffmpeg_path,
    run_ffmpeg,
)
from pipeline.store import Workspace

pytestmark = [
    pytest.mark.skipif(
        os.environ.get("DANCETOOL_RUN_FFMPEG_TESTS") != "1",
        reason="可选集成测试：需显式设置 DANCETOOL_RUN_FFMPEG_TESTS=1（默认不跑）",
    ),
]


def _ffmpeg_or_skip() -> Path:
    """找 ffmpeg；**找不到就跳过**。

    ⚠️ **只捕 `FfmpegNotFoundError`**（审计 **AM10 · P3**）：此前用 `except Exception`
    → **任何**异常（代码 bug / 权限错误 / 路径异常）都变成 skip →
    这条用例变成「**永远绿**」（把「环境不满足」与「代码坏了」混成一类）。
    → 其余异常**必须照常失败**。
    """
    try:
        return resolve_ffmpeg_path()
    except FfmpegNotFoundError as exc:
        pytest.skip(f"本机没有可用的 ffmpeg：{exc}")
        raise AssertionError("unreachable") from exc


def test_real_ffmpeg_transcode_flow(tmp_path: Path) -> None:
    """合成一段 30 fps 的测试视频 → 真转码 → 原片用完即删。"""
    ffmpeg = _ffmpeg_or_skip()
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    workspace.ensure_job("job_001")
    origin = tmp_path / "外部原片.mp4"

    run_ffmpeg(
        [
            str(ffmpeg),
            "-hide_banner",
            "-nostdin",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=1:size=320x240:rate=30",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(origin),
        ]
    )

    result = ingest(
        workspace=workspace,
        job_id="job_001",
        source=SourceSpec.local(origin),
        source_fps=30.0,
        stage_rotation=0.0,
        ffmpeg=ffmpeg,
    )

    assert result.proxy_path.is_file()
    assert result.proxy_path.stat().st_size > 0
    assert not workspace.job_file("job_001", "source.mp4").exists()
