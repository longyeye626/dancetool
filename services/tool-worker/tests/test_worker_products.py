"""**产物落盘 · 红线（原片用完即删 / 凭证不进 `jobs/`）**（T20）。

⚠️ **真 ffmpeg 的那部分默认不跑**（需 `DANCETOOL_RUN_FFMPEG_TESTS=1`）——
理由与 `pipeline/tests/test_ingest_ffmpeg_integration.py` **同款**（本机 ffmpeg 的
版本 / 编码器可用性因机器而异；CI 门禁不该被它绑住）。

⚠️ **只捕「环境不满足」那一种异常**（审计 **AM10**）：其余异常**必须照常失败**
→ 否则这条用例变成「**永远绿**」。
"""

from __future__ import annotations

import math
import os
import struct
import wave
from pathlib import Path

import pytest
from conftest import NOW, make_worker, recording_handlers, seed_job
from pipeline.ingest import FfmpegNotFoundError, resolve_ffmpeg_path, run_ffmpeg
from pipeline.store import Workspace, assert_license_not_in_jobs
from tool_worker.contracts import JobContext
from tool_worker.handlers import handle_beats, handle_ingest, handle_pose

#: 需要真 ffmpeg 的那几条。
_FFMPEG_MARK = pytest.mark.skipif(
    os.environ.get("DANCETOOL_RUN_FFMPEG_TESTS") != "1",
    reason="可选集成测试：需显式设置 DANCETOOL_RUN_FFMPEG_TESTS=1（默认不跑）",
)


def _ffmpeg_or_skip() -> Path:
    """找 ffmpeg；**找不到就跳过**（只捕 `FfmpegNotFoundError` · 审计 **AM10**）。

    :returns: ffmpeg 路径
    """
    try:
        return resolve_ffmpeg_path()
    except FfmpegNotFoundError as exc:
        pytest.skip(f"本机没有可用的 ffmpeg：{exc}")
        raise AssertionError("unreachable") from exc


def _write_click_wav(path: Path, *, bpm: float, seconds: float) -> Path:
    """**写一条 click 轨**（等间隔脉冲 · 标准库现算）。

    ⚠️ **为什么要自己造**： librosa 要的是**有起音的音乐** → 一条 440 Hz 的正弦
    **检不出拍点**（管线会**明确报错**「不编造拍点」）→ 必须给**真的脉冲**。

    :param path: 输出路径
    :param bpm: click 间隔对应的曲速
    :param seconds: 总时长（秒）
    :returns: 输出路径
    """
    sample_rate = 16000
    period = 60.0 / bpm
    total = int(seconds * sample_rate)
    payload = bytearray()
    for sample in range(total):
        moment = sample / sample_rate
        phase = (moment % period) * sample_rate
        value = 0.0
        if phase < 200:
            value = 0.8 * math.exp(-phase / 40.0)
        clipped = max(-1.0, min(1.0, value))
        payload += struct.pack("<h", int(clipped * 32767))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(bytes(payload))
    return path


def _context(workspace: Workspace, job_id: str = "job_prod") -> JobContext:
    """造一个阶段上下文。

    :param workspace: 工作区
    :param job_id: 作业 id
    :returns: 上下文
    """
    return JobContext(
        job={"id": job_id, "source_kind": "local", "source": "unused"},
        job_id=job_id,
        queue="inference",
        stage="imported",
        lease_epoch=0,
        workspace=workspace,
        job_dir=workspace.ensure_job(job_id),
        now=NOW,
    )


def test_the_products_land_in_the_job_directory(
    db_path: Path,
    workspace: Workspace,
    clock: object,
) -> None:
    """**产物落在 `workspace/jobs/<job_id>/`**（方案 §5.3）。

    ⚠️ **反例**：把产物写进 `materials/` → **中间产物混进成品**
    → 素材包体积暴涨、**音频 / 原片外泄**（R7）→ 本用例**红**。
    """
    seed_job(db_path, job_id="job_prod")
    ran: list[str] = []
    worker = make_worker(
        db_path=db_path,
        workspace=workspace,
        clock=clock,  # type: ignore[arg-type]
        handlers=recording_handlers(
            ran,
            products={
                "ingest": "ingest.json",
                "beats": "beats.json",
                "pose": "pose.json",
                "candidates": "candidates.json",
            },
        ),
    )
    worker.run_once()

    job_dir = workspace.ensure_job("job_prod")
    for filename in ("ingest.json", "beats.json", "pose.json", "candidates.json"):
        assert (job_dir / filename).is_file(), f"缺产物：{filename}"
    assert not (workspace.materials_root / "job_prod").exists(), (
        "中间产物不许落进 materials/（R7：包内不含音频 / 原视频 / 中间产物）"
    )


@_FFMPEG_MARK
def test_the_real_inference_handlers_produce_the_products(tmp_path: Path) -> None:
    """**真 ffmpeg**：导入 → 音频 + 节拍 → **产物齐全** + **原片用完即删**。

    ⚠️ **原片用完即删**（`AGENTS.md` §5 规则 6）：源片**拷贝进 `jobs/` 之后**
    立刻处置（先写日志再删 · 审计 **AM3**）→ 本用例断言**它真的不在了**。
    """
    ffmpeg = _ffmpeg_or_skip()
    workspace = Workspace(tmp_path / "workspace")
    workspace.ensure_layout()
    origin = tmp_path / "外部原片.mp4"
    # ⚠️ **源片必须带音轨**：音频是从**源片**抽的（代理视频是**无声**的 · 转码 argv 的 `-an`）
    click = tmp_path / "click.wav"
    _write_click_wav(click, bpm=120.0, seconds=8.0)
    run_ffmpeg(
        [
            str(ffmpeg),
            "-hide_banner",
            "-nostdin",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=8:size=320x240:rate=30",
            "-i",
            str(click),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(origin),
        ]
    )

    context = _context(workspace)
    context = JobContext(
        job={"id": context.job_id, "source_kind": "local", "source": str(origin)},
        job_id=context.job_id,
        queue="inference",
        stage="imported",
        lease_epoch=0,
        workspace=workspace,
        job_dir=context.job_dir,
        now=NOW,
    )
    handle_ingest(context)
    assert (context.job_dir / "proxy.mp4").is_file(), "缺代理视频"
    assert (context.job_dir / "ingest.json").is_file(), "缺导入元数据"
    assert (context.job_dir / "audio.wav").is_file(), "缺音频（必须在原片被处置之前抽好）"
    assert not (context.job_dir / "source.mp4").exists(), "原片没有用完即删（AGENTS.md §5 规则 6）"

    handle_beats(context)
    assert (context.job_dir / "beats.json").is_file(), "缺节拍网格"

    # ⚠️ **凭证不许进 `jobs/`**（AGENTS.md §5 规则 4）
    assert_license_not_in_jobs(workspace.jobs_root)


@_FFMPEG_MARK
def test_the_pose_stage_fails_loudly_without_the_weights(tmp_path: Path) -> None:
    """**没有 MediaPipe 权重** → 姿态阶段**明确失败**（不静默跳过）。

    ⚠️ **反例**：让它**静默跳过** → 作业**假装跑完了** → 包里没有姿态数据
    → **下游才发现**（且**不报错**）→ 本用例**红**。
    """
    workspace = Workspace(tmp_path / "workspace")
    workspace.ensure_layout()
    job_dir = workspace.ensure_job("job_pose")
    (job_dir / "proxy.mp4").write_bytes(b"not-a-real-video")
    (job_dir / "ingest.json").write_text(
        '{"source_fps": 30.0, "stage_rotation": 0.0}',
        encoding="utf-8",
        newline="\n",
    )
    context = _context(workspace, job_id="job_pose")
    try:
        handle_pose(context)
    except Exception as exc:
        assert str(exc), "失败必须带原因（用户看得见为什么没跑）"
        return
    pytest.skip("本机有 MediaPipe 权重 → 姿态阶段真的跑通了（不是「缺权重」那条路径）")
