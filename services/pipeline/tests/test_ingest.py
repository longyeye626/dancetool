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
from pipeline.store import (
    LicensePlacementError,
    OriginalRetentionPolicy,
    SourceLeakError,
    UnrecognizedArtifactError,
    Workspace,
    find_video_files,
)

FIXED_NOW = datetime(2026, 12, 27, 8, 0, 0, tzinfo=UTC)

#: 一个**最小**的 MP4 文件头（ISO-BMFF 的 ftyp 盒）——
#: 用来造「**内容是视频、后缀却不是视频后缀**」的文件（审计 AN1 的核心场景）。
_MP4_HEADER: bytes = b"\x00\x00\x00\x18ftypisom"


# ------------------------------------------------------------ §5.5.0 帧率表


@pytest.mark.parametrize(
    ("source_fps", "expected"),
    [
        (24.0, 24),  # < 25 → 最近整数（原样，不插帧）
        (24.5, 25),  # 四舍五入（**0.5 向上**，不是银行家舍入）
        (24.9, 25),
        (23.976, 24),
        (15.0, 15),
        (25.0, 25),  # 25 → 原样
        (25.5, 26),
        (29.97, 30),  # 25 ~ 50 的空档 → 最近整数
        (30.0, 30),  # 30 → 原样
        (40.0, 40),  # 空档（整数源仍然原样）
        (48.0, 48),  # 空档（整数源仍然原样）
        (49.9, 50),
        (49.99, 50),
        (50.0, 60),  # ≥ 50 → 60
        (50.0001, 60),
        (59.94, 60),
        (60.0, 60),
        (120.0, 60),
    ],
)
def test_target_fps_table(source_fps: float, expected: int) -> None:
    """**§5.5.0 的帧率映射表**（边界逐条打表；**目标帧率全是整数** —— 审计 AM2）。"""
    result = resolve_target_fps(source_fps)
    assert result == expected
    assert isinstance(result, int)


@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf")])
def test_target_fps_rejects_invalid(bad: float) -> None:
    """非法帧率 → **报错**（不是静默取 0）。"""
    with pytest.raises(ValueError):
        resolve_target_fps(bad)


def test_target_fps_is_always_an_integer_in_schema_range() -> None:
    """**契约断言**（审计 AM2 · P2）：任何合法源帧率 → **整数**且落在 schema 的 `1 ~ 240` 内。

    ⚠️ 这是**跨层契约的地基**：`choreo.fps` 在 schema 里是
    `{"type": "integer", "minimum": 1, "maximum": 240}` → 产出非整数 = **整包被拒**。
    """
    samples = [
        1.0,
        1.4,
        12.5,
        23.976,
        24.0,
        24.9,
        25.0,
        29.97,
        30.0,
        40.0,
        48.0,
        49.9,
        50.0,
        50.0001,
        59.94,
        60.0,
        120.0,
        240.0,
    ]
    for source_fps in samples:
        target = resolve_target_fps(source_fps)
        assert isinstance(target, int), f"源 {source_fps} → 目标不是整数：{target!r}"
        assert 1 <= target <= 240, f"源 {source_fps} → 目标越界：{target}"


def test_target_fps_rounding_is_half_up_not_bankers() -> None:
    """**取整口径写死**：0.5 **向上**（不是 Python 的银行家舍入）。

    ⚠️ 银行家舍入（`round(0.5) == 0`）会让「源 24.5 → 24」——
    与另一处实现不一致 → **跨机器不可复现**。
    """
    assert resolve_target_fps(24.5) == 25
    assert resolve_target_fps(25.5) == 26
    assert resolve_target_fps(0.5) == 1


def test_ingest_metadata_target_fps_is_an_integer(tmp_path: Path) -> None:
    """`ingest.json` 的 `target_fps` **必须是整数**（审计 **AM2 · P2**）。

    ⚠️ 非整数的 `choreo.fps` → **ajv 与 Pydantic 都会当场拒包** → 包根本进不了库。
    """
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    workspace.ensure_job("job_001")
    origin = tmp_path / "外部原片.mp4"
    origin.write_bytes(b"fake-video")
    fake_ffmpeg = tmp_path / "fake-ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"")
    calls: list[list[str]] = []

    result = ingest(
        workspace=workspace,
        job_id="job_001",
        source=SourceSpec.local(origin),
        source_fps=29.97,
        stage_rotation=0.0,
        ffmpeg=fake_ffmpeg,
        runner=_fake_runner(calls),
        now=FIXED_NOW,
    )

    assert result.metadata.target_fps == 30
    assert isinstance(result.metadata.target_fps, int)
    raw = json.loads(workspace.job_file("job_001", "ingest.json").read_text(encoding="utf-8"))
    assert raw["target_fps"] == 30
    assert isinstance(raw["target_fps"], int)
    # 源帧率**原样记录**（它是元数据，不是包内契约字段）
    assert raw["source_fps"] == 29.97
    # 视频也按 30 fps 重采样 → 包与视频同源
    assert "fps=30" in calls[0][calls[0].index("-vf") + 1]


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
    """自定义角度按 2π 规约（旋转等价；**规约函数本身不判取值域**）。"""
    assert normalize_angle(math.pi * 3) == pytest.approx(math.pi)
    assert normalize_angle(-math.pi) == pytest.approx(math.pi)
    assert normalize_angle(math.pi * 2 + 0.5) == pytest.approx(0.5)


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


def test_stage_rotation_custom_angle_outside_domain_is_rejected() -> None:
    """**越界**（|角| > 2π）→ **报错**（多半是把毫秒 / 度当成了弧度）。

    ⚠️ 规约（`normalize_angle`）与**取值域检查**（`validate_stage_rotation`）是**两件事**：
    规约负责「旋转等价」，取值域负责「上游没传错量纲」→ 两者不能混成一个。
    """
    with pytest.raises(ValueError):
        resolve_stage_rotation(custom_radians=math.pi * 2 + 0.5)
    with pytest.raises(ValueError):
        resolve_stage_rotation(custom_radians=-math.pi * 3)


def test_stage_rotation_rejects_non_finite() -> None:
    """**非有限数**（NaN / ±inf）→ **报错**（审计 AM6：`NaN` 不能直达 `ingest.json`）。

    ⚠️ 这里走**公开入口** `resolve_stage_rotation`（它内部委托 `validate_stage_rotation`）
    → 单测不依赖模块内部结构。
    """
    with pytest.raises(ValueError):
        resolve_stage_rotation(custom_radians=float("nan"))
    with pytest.raises(ValueError):
        resolve_stage_rotation(custom_radians=float("inf"))
    with pytest.raises(ValueError):
        resolve_stage_rotation(custom_radians=float("-inf"))


def test_stage_rotation_normalizes_inside_domain() -> None:
    """取值域内 → **规约**到 `(-π, π]`（同样走公开入口）。"""
    assert resolve_stage_rotation(custom_radians=math.pi) == pytest.approx(math.pi)
    assert resolve_stage_rotation(custom_radians=-math.pi) == pytest.approx(math.pi)
    assert resolve_stage_rotation(custom_radians=0.3) == pytest.approx(0.3)


def test_ingest_rejects_non_finite_stage_rotation(tmp_path: Path) -> None:
    """`stage_rotation = NaN` → **报错**，且**不写** `ingest.json`（审计 **AM6 · P3**）。

    ⚠️ `NaN` 写进 JSON → Python 的 `json.loads` 接受（宽松）而 **JS 的 `JSON.parse` 直接崩**
    → 几层各说各话。
    """
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    workspace.ensure_job("job_001")
    origin = tmp_path / "外部原片.mp4"
    origin.write_bytes(b"fake-video")
    fake_ffmpeg = tmp_path / "fake-ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"")

    with pytest.raises(ValueError):
        ingest(
            workspace=workspace,
            job_id="job_001",
            source=SourceSpec.local(origin),
            source_fps=30.0,
            stage_rotation=float("nan"),
            ffmpeg=fake_ffmpeg,
            runner=_fake_runner([]),
            now=FIXED_NOW,
        )

    assert not workspace.job_file("job_001", "ingest.json").exists()


def test_ingest_rejects_out_of_domain_stage_rotation(tmp_path: Path) -> None:
    """`stage_rotation` **越界**（|角| > 2π）→ **报错**（多半是把毫秒 / 度当成了弧度）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    workspace.ensure_job("job_001")
    origin = tmp_path / "外部原片.mp4"
    origin.write_bytes(b"fake-video")
    fake_ffmpeg = tmp_path / "fake-ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"")

    with pytest.raises(ValueError):
        ingest(
            workspace=workspace,
            job_id="job_001",
            source=SourceSpec.local(origin),
            source_fps=30.0,
            stage_rotation=1000.0,
            ffmpeg=fake_ffmpeg,
            runner=_fake_runner([]),
            now=FIXED_NOW,
        )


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


def test_transcode_argv_always_carries_an_integer_fps(tmp_path: Path) -> None:
    """argv 里的 `fps=` **一定是整数**（审计 AM2：视频由 ffmpeg **重采样**到该帧率）。

    ⚠️ 旧口径（「29.97 原样写进 `fps=`」）会让**代理视频与包内 `choreo.fps` 对不上**
    （29.97 的视频 + 整数 fps 的包 = 时间基漂移）→ 现在两边**同源**。
    """
    argv = build_transcode_argv(
        ffmpeg="ffmpeg",
        source=tmp_path / "source.mp4",
        target=tmp_path / "proxy.mp4",
        target_fps=resolve_target_fps(29.97),
    )

    assert "scale=-2:720,fps=30" in argv
    assert "fps=29.97" not in " ".join(argv)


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


# ----------------------------------------- 红线守卫（AM1）：守卫接在**导入编排**上


def _fake_workspace_with_job(tmp_path: Path) -> Workspace:
    """准备一个带作业目录的工作区（**纯本地**，不联网）。

    :param tmp_path: pytest 的临时目录
    :returns: 工作区
    """
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    workspace.ensure_job("job_001")
    return workspace


def test_ingest_rejects_video_file_already_in_materials(tmp_path: Path) -> None:
    """**走导入编排**（不是直接调守卫）：`materials/` 里已有视频 → **必须抛 `SourceLeakError`**。

    ⚠️ 审计 **AM1 · P2**：四个守卫此前**只有测试在调** → 红线在**生产路径上没有牙**。
    → 本用例证明守卫**接在编排上**（把守卫那行调用删掉 → 这里当场变红）。
    """
    workspace = _fake_workspace_with_job(tmp_path)
    material_path = workspace.ensure_material("song_slug__original__edit01")
    (material_path / "source.mp4").write_bytes(b"leaked-video")
    origin = tmp_path / "外部原片.mp4"
    origin.write_bytes(b"fake-video")
    fake_ffmpeg = tmp_path / "fake-ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"")

    with pytest.raises(SourceLeakError):
        ingest(
            workspace=workspace,
            job_id="job_001",
            source=SourceSpec.local(origin),
            source_fps=30.0,
            stage_rotation=0.0,
            ffmpeg=fake_ffmpeg,
            runner=_fake_runner([]),
            now=FIXED_NOW,
        )


def test_ingest_rejects_source_that_lives_inside_materials(tmp_path: Path) -> None:
    """**源片本身就在 `materials/` 里** → **必须抛 `SourceLeakError`**（编排路径上的守卫）。"""
    workspace = _fake_workspace_with_job(tmp_path)
    material_path = workspace.ensure_material("song_slug__original__edit01")
    leaked = material_path / "source.mp4"
    leaked.write_bytes(b"leaked-video")
    fake_ffmpeg = tmp_path / "fake-ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"")

    with pytest.raises(SourceLeakError):
        ingest(
            workspace=workspace,
            job_id="job_001",
            source=SourceSpec.local(leaked),
            source_fps=30.0,
            stage_rotation=0.0,
            ffmpeg=fake_ffmpeg,
            runner=_fake_runner([]),
            now=FIXED_NOW,
        )


def test_ingest_rejects_license_dir_inside_jobs(tmp_path: Path) -> None:
    """`jobs/` 里出现 `license/` → **必须抛 `LicensePlacementError`**（编排路径上的守卫）。"""
    workspace = _fake_workspace_with_job(tmp_path)
    (workspace.ensure_job("job_001") / "license").mkdir()
    origin = tmp_path / "外部原片.mp4"
    origin.write_bytes(b"fake-video")
    fake_ffmpeg = tmp_path / "fake-ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"")

    with pytest.raises(LicensePlacementError):
        ingest(
            workspace=workspace,
            job_id="job_001",
            source=SourceSpec.local(origin),
            source_fps=30.0,
            stage_rotation=0.0,
            ffmpeg=fake_ffmpeg,
            runner=_fake_runner([]),
            now=FIXED_NOW,
        )


def test_ingest_actually_calls_the_guards(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**spy 计数**：导入编排**真的调用**了守卫（登记 ≠ 会被做）。

    ⚠️ 审计 **AM1 · P2**：守卫此前**只有测试在调** → 「登记了」不等于「会被做」。
    → 本用例断言**编排路径上确实调用了守卫**（把调用删掉 → 这里当场变红）。
    """
    import pipeline.ingest as ingest_module

    calls: list[str] = []
    real_invariants = ingest_module.assert_workspace_invariants
    real_source_guard = ingest_module.assert_source_not_in_materials

    def spy_invariants(workspace: Workspace) -> None:
        calls.append("assert_workspace_invariants")
        real_invariants(workspace)

    def spy_source_guard(path: Path, materials_root: Path) -> None:
        calls.append("assert_source_not_in_materials")
        real_source_guard(path, materials_root)

    monkeypatch.setattr(ingest_module, "assert_workspace_invariants", spy_invariants)
    monkeypatch.setattr(ingest_module, "assert_source_not_in_materials", spy_source_guard)

    workspace = _fake_workspace_with_job(tmp_path)
    origin = tmp_path / "外部原片.mp4"
    origin.write_bytes(b"fake-video")
    fake_ffmpeg = tmp_path / "fake-ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"")

    ingest(
        workspace=workspace,
        job_id="job_001",
        source=SourceSpec.local(origin),
        source_fps=30.0,
        stage_rotation=0.0,
        ffmpeg=fake_ffmpeg,
        runner=_fake_runner([]),
        now=FIXED_NOW,
    )

    # 开工前 + 收工时 各一次；源片原始路径 + 拷贝落点 + 代理视频 各一次
    assert calls.count("assert_workspace_invariants") == 2
    assert calls.count("assert_source_not_in_materials") == 3


# ----------------------------------------- AN1 · P2：守卫②检**原始路径** + 内容判据


def test_ingest_rejects_renamed_source_video_in_materials(tmp_path: Path) -> None:
    """**改名过的源片躺在 `materials/` 里 → 导入编排必须抛错**（审计 **AN1 · P2**）。

    ⚠️ **旧行为**：`materials/` 的污染判据**只认后缀白名单** → `.dat` / `.bin` 之类的
    改名源片**静默通过** → `ingest()` **全程无异常**、还会把它**复制**进 `jobs/`
    → **原片仍留长期库** → §5 规则 6 的运行期执行**有缺口**且**不报错**。
    """
    workspace = _fake_workspace_with_job(tmp_path)
    material_path = workspace.ensure_material("song_slug__original__edit01")
    renamed = material_path / "raw_source.dat"
    renamed.write_bytes(_MP4_HEADER + b"\x00" * 64)
    origin = tmp_path / "外部原片.mp4"
    origin.write_bytes(b"fake-video")
    fake_ffmpeg = tmp_path / "fake-ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"")

    with pytest.raises(SourceLeakError):
        ingest(
            workspace=workspace,
            job_id="job_001",
            source=SourceSpec.local(origin),
            source_fps=30.0,
            stage_rotation=0.0,
            ffmpeg=fake_ffmpeg,
            runner=_fake_runner([]),
            now=FIXED_NOW,
        )


def test_ingest_rejects_source_whose_origin_lives_in_materials(tmp_path: Path) -> None:
    """**源片的原始路径**就在 `materials/` 里 → **必须在拷贝之前**抛错（审计 **AN1 · P2**）。

    ⚠️ 旧行为：守卫②检的是「拷贝后的落点」（由 `job_file()` 构造 → 必然在 `jobs/` 下）
    → **恒真** → 源片被**复制**进 `jobs/`，**原片仍留在长期库**。
    """
    workspace = _fake_workspace_with_job(tmp_path)
    material_path = workspace.ensure_material("song_slug__original__edit01")
    # ⚠️ 这个文件**看不出**是视频（后缀在允许集里、内容也认不出）→
    #   守卫①（materials/ 污染扫描）**不会**拦它 → 正是守卫②该管的情形：
    #   **「源片的路径在长期库里」这件事本身就要拦**（§5 规则 6 / §6）。
    motion = material_path / "motion"
    motion.mkdir()
    origin = motion / "clip.bin"
    origin.write_bytes(b"\x00\x00\x80\x3f" * 64)
    fake_ffmpeg = tmp_path / "fake-ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"")

    with pytest.raises(SourceLeakError):
        ingest(
            workspace=workspace,
            job_id="job_001",
            source=SourceSpec.local(origin),
            source_fps=30.0,
            stage_rotation=0.0,
            ffmpeg=fake_ffmpeg,
            runner=_fake_runner([]),
            now=FIXED_NOW,
        )

    # ⚠️ **没有被复制进 `jobs/`**（守卫在拷贝之前就拦下了）
    assert not workspace.job_file("job_001", "source.mp4").exists()


def test_ingest_rejects_unrecognizable_file_in_materials(tmp_path: Path) -> None:
    """**无法判定的文件**在 `materials/` 里 → **拒绝放行**（审计 **AN1 · P2** 的兜底）。

    ⚠️ 「无法判定 ⇒ 拒绝」而不是「猜它大概不是源片」——
    放行的代价是「原片留在长期库」且**不报错**。
    """
    workspace = _fake_workspace_with_job(tmp_path)
    material_path = workspace.ensure_material("song_slug__original__edit01")
    (material_path / "mystery.dat").write_bytes(b"\x11\x22\x33\x44" * 16)
    origin = tmp_path / "外部原片.mp4"
    origin.write_bytes(b"fake-video")
    fake_ffmpeg = tmp_path / "fake-ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"")

    with pytest.raises(UnrecognizedArtifactError):
        ingest(
            workspace=workspace,
            job_id="job_001",
            source=SourceSpec.local(origin),
            source_fps=30.0,
            stage_rotation=0.0,
            ffmpeg=fake_ffmpeg,
            runner=_fake_runner([]),
            now=FIXED_NOW,
        )


def test_ingest_accepts_known_material_artifacts(tmp_path: Path) -> None:
    """**已知制品**（package.json / motion 的 .bin / 封面图 / 凭证）→ **放行**。

    ⚠️ 守卫不能变成「什么都拦」—— 正常素材库必须能通过导入编排。
    """
    workspace = _fake_workspace_with_job(tmp_path)
    material_path = workspace.ensure_material("song_slug__original__edit01")
    (material_path / "package.json").write_text("{}", encoding="utf-8")
    (material_path / "motion").mkdir()
    (material_path / "motion" / "member01.bin").write_bytes(b"\x00\x00\x80\x3f" * 64)
    (material_path / "cover.jpg").write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 32)
    license_dir = workspace.ensure_license_dir("song_slug__original__edit01")
    (license_dir / "authorization.pdf").write_bytes(b"%PDF-1.4")
    origin = tmp_path / "外部原片.mp4"
    origin.write_bytes(b"fake-video")
    fake_ffmpeg = tmp_path / "fake-ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"")

    result = ingest(
        workspace=workspace,
        job_id="job_001",
        source=SourceSpec.local(origin),
        source_fps=30.0,
        stage_rotation=0.0,
        ffmpeg=fake_ffmpeg,
        runner=_fake_runner([]),
        now=FIXED_NOW,
    )

    assert result.proxy_path.is_file()
