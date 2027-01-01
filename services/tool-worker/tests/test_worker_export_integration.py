"""**导出那一格的真跑**（Playwright + 共享渲染器 + ffmpeg）—— **可选集成测试**。

⚠️ **默认跳过并打印原因**（与仓里既有的 `DANCETOOL_RUN_FFMPEG_TESTS=1` 同款门法）
→ 设 `DANCETOOL_RUN_EXPORT_TESTS=1` 才跑。

⚠️ **它考的是「真的能导出」**（**端到端**）：

* 四件产物**齐备**（`landscape.mp4` + `portrait.mp4` + `formation.png` + `cover.jpg`）；
* 视频**无音轨**（R7）· **帧数 == `choreo.frame_count`** · **帧率 == `choreo.fps`**；
* **双版本尺寸**（R14：1920×1080 / 1080×1920）；
* 产物落 **`staging/<material_id>/`**（**不碰** `materials/`）。

⚠️ **用什么素材**：仓里的 **`v1-full` fixture**（**真包 + 真二进制**）
→ 不需要真视频、不需要 MediaPipe 权重、不联网。
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import av
import pytest
from pipeline.export import EXPORT_ARTIFACTS, export_staging_dir
from pipeline.store import Workspace
from tool_worker.export_runner import ExportRunnerError, run_export

#: **跑不跑的开关**（**默认不跑** · 跑要显式设环境变量）。
RUN_ENV: str = "DANCETOOL_RUN_EXPORT_TESTS"

#: **仓根**（找 fixture 用）。
REPO_ROOT: Path = Path(__file__).resolve().parents[3]

#: **fixture 名**（**真包 + 真二进制**）。
FIXTURE: str = "v1-full"

#: **素材 id**（**格式**由 schema 的 `id` 约束）。
MATERIAL_ID: str = "export_fixture__music_show__edit01"


def _skip_reason() -> str | None:
    """**为什么不能跑**（`None` = 能跑）。

    :returns: 跳过原因
    """
    if os.environ.get(RUN_ENV) != "1":
        return f"可选集成测试：需显式设置 {RUN_ENV}=1（默认不跑）"
    if shutil.which("node") is None:
        return "可选集成测试：本机没有 node（导出驱动要用它跑 Playwright）"
    if shutil.which("ffmpeg") is None:
        return "可选集成测试：本机没有 ffmpeg（导出要合成视频）"
    return None


@pytest.mark.skipif(_skip_reason() is not None, reason=_skip_reason() or "")
def test_the_real_export_produces_the_four_products(tmp_path: Path) -> None:
    """**真跑一次导出** → 四件产物齐备 + 视频**无音轨** + 帧数 / 帧率 / 尺寸对得上。

    :param tmp_path: pytest 的临时目录
    """
    workspace = Workspace(root=tmp_path / "workspace")
    workspace.ensure_layout()
    fixture_dir = REPO_ROOT / "packages" / "material" / "fixtures" / FIXTURE
    material_dir = workspace.ensure_material(MATERIAL_ID)
    for item in fixture_dir.rglob("*"):
        if not item.is_file():
            continue
        target = material_dir / item.relative_to(fixture_dir)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)
    package = json.loads((material_dir / "package.json").read_text(encoding="utf-8"))
    expected_frames = int(package["choreo"]["frame_count"])
    expected_fps = int(package["choreo"]["fps"])

    try:
        run_export(workspace=workspace, material_id=MATERIAL_ID)
    except ExportRunnerError as exc:
        pytest.fail(f"导出跑不起来：{exc}")

    staging = export_staging_dir(workspace, MATERIAL_ID)
    for _kind, filename in EXPORT_ARTIFACTS:
        assert (staging / filename).is_file(), f"导出产物缺了：{filename}"
        assert not (material_dir / filename).exists(), f"导出产物**不许**进素材目录：{filename}"

    for filename, expected_size in (
        ("landscape.mp4", (1920, 1080)),
        ("portrait.mp4", (1080, 1920)),
    ):
        with av.open(str(staging / filename)) as container:
            kinds = [stream.type for stream in container.streams]
            assert "audio" not in kinds, f"{filename} **不许**有音轨（R7）"
            video = container.streams.video[0]
            size = (video.codec_context.width, video.codec_context.height)
            assert size == expected_size, f"{filename} 的尺寸不对：{size} ≠ {expected_size}"
            rate = video.average_rate
            frames = sum(1 for _ in container.decode(video))
        assert frames == expected_frames, (
            f"{filename} 的帧数不对：{frames} ≠ {expected_frames}（= choreo.frame_count）"
        )
        assert rate is not None and float(rate) == float(expected_fps), (
            f"{filename} 的帧率不对：{rate} ≠ {expected_fps}（= choreo.fps）"
        )


@pytest.mark.skipif(_skip_reason() is not None, reason=_skip_reason() or "")
def test_a_second_real_export_succeeds_and_rewrites_the_products(tmp_path: Path) -> None:
    """**对同一素材第二次导出** → **成功** · 产物**被重写** · **不挂死**（审计 **CC1 · P1**）。

    ⚠️ **为什么必须真跑**：ffmpeg **拒覆盖已存在的输出文件**时
    **stderr 打印 `already exists. Exiting.` 却报告退出码 0** → 驱动里的
    「`code !== 0` 才算失败」**抓不到** → 旧产物冒充新产物（**不报错**）
    → 写 stdin 时 `drain` **永不到来** → **驱动挂死**、占住导出队列。
    → 这三件事**只有真跑才验得到**（单测够不着）。

    ⚠️ **判据**：第二次导出**必须**返回（不挂死）· 四件产物的 mtime **必须**变
    （= **真的被重写了** · 不是拿上一轮的旧文件充数）。

    ⚠️ **假设**：两次真导出之间**隔着几秒** → 文件系统的时间戳粒度**不会**把两次
    写成同一个值（真实导出要起浏览器 + 跑 ffmpeg）。
    """
    workspace = Workspace(root=tmp_path / "workspace")
    workspace.ensure_layout()
    fixture_dir = REPO_ROOT / "packages" / "material" / "fixtures" / FIXTURE
    material_dir = workspace.ensure_material(MATERIAL_ID)
    for item in fixture_dir.rglob("*"):
        if not item.is_file():
            continue
        target = material_dir / item.relative_to(fixture_dir)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)

    staging = export_staging_dir(workspace, MATERIAL_ID)
    stamps: list[dict[str, int]] = []
    for round_index in (1, 2):
        try:
            run_export(workspace=workspace, material_id=MATERIAL_ID, timeout_seconds=900.0)
        except ExportRunnerError as exc:
            pytest.fail(f"第 {round_index} 次导出跑不起来：{exc}")
        stamps.append(
            {
                filename: (staging / filename).stat().st_mtime_ns
                for _kind, filename in EXPORT_ARTIFACTS
            }
        )

    first, second = stamps
    for filename, before in first.items():
        after = second[filename]
        assert after > before, (
            f"{filename} 的 mtime 没有变 → 第二次导出**没有重写**它（旧产物冒充新产物 · 审计 CC1）"
        )
