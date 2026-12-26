"""`pipeline/ingest.py` 的单测（阶段 ② · T11）。

覆盖：**§5.5.0 帧率映射表** / **`stage_rotation` 档位 → 弧度（含方向）** /
**ffmpeg 命令构造（纯函数）** / **ffmpeg 缺失 → 抛错** / **下载与拷贝的来源登记**。

⚠️ **本文件不联网**：下载一律走**注入的假下载器**；转码一律走**注入的执行器**
（或显式的假 ffmpeg 路径）→ **不依赖真 ffmpeg**。
真 ffmpeg 的端到端用例在 `test_ingest_ffmpeg_integration.py` 里，**默认跳过**。
"""

from __future__ import annotations

import json
import math
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pipeline.ingest import (
    STAGE_ROTATION_PRESETS,
    FfmpegNotFoundError,
    SourceFetchError,
    SourceSpec,
    TranscodeError,
    build_transcode_argv,
    ingest,
    normalize_angle,
    resolve_stage_rotation,
    resolve_target_fps,
    run_ffmpeg,
    stage_rotation_preset,
)
from pipeline.store import OriginalRetentionPolicy, Workspace, find_video_files

FIXED_NOW = datetime(2026, 12, 27, 8, 0, 0, tzinfo=UTC)


# ------------------------------------------------------------ §5.5.0 帧率表


@pytest.mark.parametrize(
    ("source_fps", "expected"),
    [
        (49.9, 49.9),  # < 50 → 原样
        (49.99, 49.99),
        (50.0, 60.0),  # ≥ 50 → 60
        (50.0001, 60.0),
        (59.94, 60.0),
        (60.0, 60.0),
        (120.0, 60.0),
        (25.0, 25.0),  # 25 → 原样
        (30.0, 30.0),  # 30 → 原样
        (29.97, 29.97),  # 25 ~ 50 的空档 → 原样
        (24.0, 24.0),  # < 25 → 原样（不插帧）
        (24.9, 24.9),
        (23.976, 23.976),
        (15.0, 15.0),
    ],
)
def test_target_fps_table(source_fps: float, expected: float) -> None:
    """**§5.5.0 的帧率映射表**（边界逐条打表）。"""
    assert resolve_target_fps(source_fps) == expected


@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf")])
def test_target_fps_rejects_invalid(bad: float) -> None:
    """非法帧率 → **报错**（不是静默取 0）。"""
    with pytest.raises(ValueError):
        resolve_target_fps(bad)


# ------------------------------------------------------- stage_rotation 档位


def test_stage_rotation_preset_directions() -> None:
    """**方向**：舞者左侧 = `+π/2`；舞者右侧 = `−π/2`；正面 = 0；背面 = π。"""
    assert stage_rotation_preset("front").radians == 0.0
    assert stage_rotation_preset("dancer_left").radians == math.pi / 2
    assert stage_rotation_preset("back").radians == math.pi
    assert stage_rotation_preset("dancer_right").radians == -math.pi / 2


def test_stage_rotation_preset_lookup_is_consistent() -> None:
    """`resolve_stage_rotation` 与档位表**一致**（唯一真相源）。"""
    for preset in STAGE_ROTATION_PRESETS:
        assert resolve_stage_rotation(preset.key) == preset.radians


def test_stage_rotation_preset_labels_never_say_stage_left_right() -> None:
    """**档位名的措辞是红线**：不得出现「舞台左侧 / 舞台右侧」（会被读成观众视角）。"""
    for preset in STAGE_ROTATION_PRESETS:
        assert "舞台左侧" not in preset.label
        assert "舞台右侧" not in preset.label
    labels = "、".join(preset.label for preset in STAGE_ROTATION_PRESETS)
    assert "舞者左侧" in labels
    assert "舞者右侧" in labels
    assert stage_rotation_preset("dancer_left").label.startswith("舞者左侧")
    assert stage_rotation_preset("dancer_right").label.startswith("舞者右侧")


def test_stage_rotation_unknown_preset_raises() -> None:
    """未知档位 → **报错**（不静默落到 0 = 悄悄把机位搞错）。"""
    with pytest.raises(KeyError):
        resolve_stage_rotation("stage_left")


def test_stage_rotation_custom_angle() -> None:
    """自定义弧度（斜侧机位）→ 原样返回。"""
    assert resolve_stage_rotation(custom_radians=0.3) == pytest.approx(0.3)


def test_stage_rotation_custom_angle_is_normalized() -> None:
    """自定义角度按 2π 规约（旋转等价）。"""
    assert normalize_angle(math.pi * 3) == pytest.approx(math.pi)
    assert normalize_angle(-math.pi) == pytest.approx(math.pi)
    assert resolve_stage_rotation(custom_radians=math.pi * 2 + 0.5) == pytest.approx(0.5)


def test_stage_rotation_custom_angle_rejects_non_finite() -> None:
    """非有限角度 → **报错**。"""
    with pytest.raises(ValueError):
        resolve_stage_rotation(custom_radians=float("nan"))


def test_stage_rotation_requires_exactly_one_source() -> None:
    """档位与自定义角度**二选一**（不给 = 悄悄用默认；都给 = 两个真相源）。"""
    with pytest.raises(ValueError):
        resolve_stage_rotation()
    with pytest.raises(ValueError):
        resolve_stage_rotation(preset="front", custom_radians=0.2)


# --------------------------------------------------------- ffmpeg 命令构造


def test_transcode_argv_contains_h264_720p_and_target_fps(tmp_path: Path) -> None:
    """argv 里必须同时出现：**H.264** / **720p** / **目标帧率** / **无声**。"""
    argv = build_transcode_argv(
        ffmpeg="ffmpeg",
        source=tmp_path / "source.mp4",
        target=tmp_path / "proxy.mp4",
        target_fps=60.0,
    )

    assert argv[0] == "ffmpeg"
    assert "libx264" in argv
    assert "scale=-2:720,fps=60" in argv
    assert "-an" in argv
    assert argv[-1] == str(tmp_path / "proxy.mp4")
    assert "-i" in argv and str(tmp_path / "source.mp4") in argv


def test_transcode_argv_keeps_original_fps(tmp_path: Path) -> None:
    """源 30 fps → argv 里写 `fps=30`（原样，不插帧）。"""
    argv = build_transcode_argv(
        ffmpeg="ffmpeg",
        source=tmp_path / "source.mp4",
        target=tmp_path / "proxy.mp4",
        target_fps=resolve_target_fps(30.0),
    )

    assert "scale=-2:720,fps=30" in argv


def test_transcode_argv_formats_fractional_fps_without_losing_digits(tmp_path: Path) -> None:
    """29.97 这类帧率**不能**被四舍五入成 30（会把时间轴整体拉偏）。"""
    argv = build_transcode_argv(
        ffmpeg="ffmpeg",
        source=tmp_path / "source.mp4",
        target=tmp_path / "proxy.mp4",
        target_fps=29.97,
    )

    assert "scale=-2:720,fps=29.97" in argv


# ------------------------------------------------------- ffmpeg 缺失 → 抛错


def test_ffmpeg_missing_explicit_path_raises(tmp_path: Path) -> None:
    """显式指定的 ffmpeg **不存在** → **明确抛错**（不静默回退、不降级）。"""
    with pytest.raises(FfmpegNotFoundError):
        from pipeline.ingest import resolve_ffmpeg_path

        resolve_ffmpeg_path(tmp_path / "不存在的 ffmpeg.exe")


def test_ffmpeg_missing_env_var_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """环境变量指向不存在的文件 → **明确抛错**（不回退到 PATH）。"""
    monkeypatch.setenv("DANCETOOL_FFMPEG", str(tmp_path / "missing.exe"))

    with pytest.raises(FfmpegNotFoundError):
        from pipeline.ingest import resolve_ffmpeg_path

        resolve_ffmpeg_path()


def test_transcode_to_proxy_raises_when_ffmpeg_missing(tmp_path: Path) -> None:
    """转码入口同样**不静默降级**。"""
    from pipeline.ingest import transcode_to_proxy

    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    workspace.ensure_job("job_001")
    source = workspace.job_file("job_001", "source.mp4")
    source.write_bytes(b"fake")

    with pytest.raises(FfmpegNotFoundError):
        transcode_to_proxy(
            workspace,
            "job_001",
            source,
            source_fps=30.0,
            ffmpeg=tmp_path / "missing-ffmpeg.exe",
        )


def test_run_ffmpeg_reports_failure_as_transcode_error() -> None:
    """ffmpeg 退出码非 0 → **TranscodeError**（含 stderr 尾部，便于定位）。"""
    argv = [
        sys.executable,
        "-c",
        "import sys; sys.stderr.write('boom: bad input'); sys.exit(3)",
    ]

    with pytest.raises(TranscodeError) as excinfo:
        run_ffmpeg(argv)

    assert "boom" in str(excinfo.value)


def test_run_ffmpeg_reports_missing_binary() -> None:
    """可执行文件不存在 → **FfmpegNotFoundError**。"""
    with pytest.raises(FfmpegNotFoundError):
        run_ffmpeg(["definitely-not-a-real-binary-xyz"])


# ------------------------------------------------------- 来源登记（不联网）


class _FakeResponse:
    """假下载响应（**不联网**）。"""

    def __init__(self, payload: bytes) -> None:
        self._payload = payload
        self.closed = False

    def read(self) -> bytes:
        """返回载荷。

        :returns: 字节
        """
        return self._payload

    def close(self) -> None:
        """关闭（与 `urlopen` 的行为对齐）。"""
        self.closed = True


def test_acquire_source_copies_local_file(tmp_path: Path) -> None:
    """本地来源 → **拷贝**到 `jobs/<job_id>/source.mp4`（原文件不动）。"""
    from pipeline.ingest import acquire_source

    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    origin = tmp_path / "原片.mp4"
    origin.write_bytes(b"fake-video")

    dest = acquire_source(workspace, "job_001", SourceSpec.local(origin))

    assert dest == workspace.job_file("job_001", "source.mp4")
    assert dest.read_bytes() == b"fake-video"
    assert origin.is_file()


def test_acquire_source_downloads_with_injected_opener(tmp_path: Path) -> None:
    """链接来源 → 走**注入的假下载器**（**本测试不联网**）。"""
    from pipeline.ingest import acquire_source

    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    requested: list[str] = []

    def opener(url: str) -> _FakeResponse:
        requested.append(url)
        return _FakeResponse(b"downloaded-bytes")

    dest = acquire_source(
        workspace,
        "job_001",
        SourceSpec.url("https://example.invalid/dance.mp4"),
        opener=opener,
    )

    assert requested == ["https://example.invalid/dance.mp4"]
    assert dest.read_bytes() == b"downloaded-bytes"


def test_acquire_source_missing_local_file_raises(tmp_path: Path) -> None:
    """本地来源不存在 → **明确抛错**。"""
    from pipeline.ingest import acquire_source

    workspace = Workspace(tmp_path)
    workspace.ensure_layout()

    with pytest.raises(SourceFetchError):
        acquire_source(workspace, "job_001", SourceSpec.local(tmp_path / "不存在.mp4"))


def test_acquire_source_rejects_copy_onto_itself(tmp_path: Path) -> None:
    """来源就是目标本身 → **明确抛错**（拷贝到自己身上会炸）。"""
    from pipeline.ingest import acquire_source

    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    same = workspace.ensure_job("job_001") / "source.mp4"
    same.write_bytes(b"fake-video")

    with pytest.raises(SourceFetchError):
        acquire_source(workspace, "job_001", SourceSpec.local(same))


def test_source_spec_rejects_unsupported_scheme() -> None:
    """只接受 http / https / file（不做搜索、不做批量抓取）。"""
    with pytest.raises(ValueError):
        SourceSpec.url("ftp://example.invalid/dance.mp4")
    with pytest.raises(ValueError):
        SourceSpec(kind="magnet", value="whatever")


# --------------------------------------------------------------- 端到端导入


def _fake_runner(calls: list[list[str]]) -> object:
    """构造一个假 ffmpeg 执行器（写出产物文件，不调用真 ffmpeg）。"""

    def runner(argv: list[str]) -> str:
        calls.append(list(argv))
        target = Path(argv[-1])
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"fake-proxy")
        return ""

    return runner


def test_ingest_end_to_end_without_real_ffmpeg(tmp_path: Path) -> None:
    """**端到端**（注入执行器）：拷贝 → 转码 → **原片用完即删** → 写导入元数据。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    workspace.ensure_material("song_slug__original__edit01")
    origin = tmp_path / "原片.mp4"
    origin.write_bytes(b"fake-video")
    fake_ffmpeg = tmp_path / "fake-ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"")
    calls: list[list[str]] = []

    result = ingest(
        workspace=workspace,
        job_id="job_001",
        source=SourceSpec.local(origin),
        source_fps=59.94,
        stage_rotation=resolve_stage_rotation("dancer_left"),
        stage_rotation_preset="dancer_left",
        material_id="song_slug__original__edit01",
        policy=OriginalRetentionPolicy.DELETE,
        ffmpeg=fake_ffmpeg,
        runner=_fake_runner(calls),
        now=FIXED_NOW,
    )

    # 转码产物在作业目录里
    assert result.proxy_path == workspace.job_file("job_001", "proxy.mp4")
    assert result.proxy_path.is_file()
    assert len(calls) == 1
    assert "scale=-2:720,fps=60" in calls[0]

    # 原片用完即删（作业目录里只剩代理）
    assert not workspace.job_file("job_001", "source.mp4").exists()
    assert result.disposal.result == "deleted"

    # 导入元数据
    metadata = json.loads(workspace.job_file("job_001", "ingest.json").read_text(encoding="utf-8"))
    assert metadata["source_kind"] == "local"
    assert metadata["source_fps"] == 59.94
    assert metadata["target_fps"] == 60.0
    assert metadata["stage_rotation"] == pytest.approx(math.pi / 2)
    assert metadata["stage_rotation_preset"] == "dancer_left"
    assert metadata["acquired_at"] == FIXED_NOW.isoformat(timespec="seconds")
    assert metadata["original_disposal"]["result"] == "deleted"

    # **源片不会出现在 materials/ 里**
    assert find_video_files(workspace.materials_root) == []


def test_ingest_keeps_original_when_transcode_fails(tmp_path: Path) -> None:
    """**转码失败 → 原片保留**（失败一次就回不到源片是最贵的洞）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    origin = tmp_path / "原片.mp4"
    origin.write_bytes(b"fake-video")
    fake_ffmpeg = tmp_path / "fake-ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"")

    def failing_runner(argv: list[str]) -> str:
        raise TranscodeError("假的转码失败")

    with pytest.raises(TranscodeError):
        ingest(
            workspace=workspace,
            job_id="job_001",
            source=SourceSpec.local(origin),
            source_fps=30.0,
            stage_rotation=0.0,
            ffmpeg=fake_ffmpeg,
            runner=failing_runner,
            now=FIXED_NOW,
        )

    assert workspace.job_file("job_001", "source.mp4").is_file()
    assert not workspace.job_file("job_001", "proxy.mp4").exists()


def test_ingest_quarantine_policy_keeps_source_out_of_materials(tmp_path: Path) -> None:
    """隔离口径下，原片也**只**落在 `quarantine/`（绝不进 `materials/`）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    workspace.ensure_material("song_slug__original__edit01")
    origin = tmp_path / "原片.mp4"
    origin.write_bytes(b"fake-video")
    fake_ffmpeg = tmp_path / "fake-ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"")

    result = ingest(
        workspace=workspace,
        job_id="job_001",
        source=SourceSpec.local(origin),
        source_fps=30.0,
        stage_rotation=0.0,
        policy=OriginalRetentionPolicy.QUARANTINE,
        ffmpeg=fake_ffmpeg,
        runner=_fake_runner([]),
        now=FIXED_NOW,
    )

    assert result.disposal.result == "quarantined"
    assert find_video_files(workspace.materials_root) == []
    assert find_video_files(workspace.quarantine_root) != []
