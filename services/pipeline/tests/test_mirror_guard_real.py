"""**镜像守门 ② 的真实素材层**（门禁 ⑫ · **层 2** · 集成测试 · **默认不跑**）。

**这一层是什么**：**真片叠加** —— 真实源视频 → **真实推理**（MediaPipe）
→ **组好的 package**（`pipeline/assemble`）→ **共享渲染器**出画 → 与
**源视频里那个人的水平布局**做**左右叠加比对**（允许 **±1 帧**时移、
**不允许水平翻转**）→ 判红的含义 = **渲染出来的左右与源视频反了**。

⚠️ **默认不跑**（与 `test_pose.py` / `test_ingest_ffmpeg_integration.py` 同口径）：
  需要 **①** 显式设置 `DANCETOOL_RUN_MIRROR_GUARD_TESTS=1`
  **②** 真实源视频（`DANCETOOL_MIRROR_GUARD_VIDEO` 指向它）
  **③** MediaPipe 权重（本机缓存里）
  → 任一不可得 → **skip 并打印原因**（**不许静默通过**）。

⚠️ **素材与许可**：**仓内不存任何真实视频 / 真人画面**
  （`AGENTS.md` §5 规则 2 · R7）→ 源视频**由使用者自备**（自己的素材 / 已获授权的素材）
  → 这一层只在**本机**读它 → **不入库、不进包、不分发**。

⚠️ **前提（这一层的适用范围，不是代码能补的）**：源视频里的人**正对镜头**
  → 否则 `front` 机位渲染出来的是**背面** → 左右**天然**对不上 → **必然假红**
  → 素材选择的责任在使用者（本文件把这条写进**失败信息**里）。

⚠️ **层 1 ≠ 层 2**：门禁默认常开的那一层（`tool-web/scripts/visual/mirror-guard-real.ts`）
  验的是「**机制有牙 + 端到端接线正确**」（参照 = **关节数据**摊出的曲线，**不是**源视频）
  → **层 1 绿了不等于「手性已用真实视频验证过」** → 这一层才是那件事的本体。
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
from mirror_guard_fixture import horizontal_profile
from pipeline import pose
from pipeline.assemble import (
    AssembleError,
    FullFrame,
    MemberSpec,
    PackageSpec,
    assemble_package,
)
from pipeline.beats import BeatGrid
from pipeline.facing import geometric_facing
from pipeline.formation import RootSample
from pipeline.store import Workspace
from pipeline.transform import transform_frames
from probes.probe_args import run_probe_result

#: 仓库根。
REPO_ROOT: Path = Path(__file__).resolve().parents[3]

#: **跑这一层的开关**。
RUN_ENV: str = "DANCETOOL_RUN_MIRROR_GUARD_TESTS"

#: **真实源视频**的环境变量（使用者自备 → **不入库**）。
VIDEO_ENV: str = "DANCETOOL_MIRROR_GUARD_VIDEO"

#: 素材 id（测试产物 · **不入库**）。
MATERIAL_ID: str = "mirror_guard_real__fancam__edit01"

#: 守门用的素材 id（`packages/material/fixtures/` 里的那个）。
FIXTURE_MATERIAL_ID: str = "mirror_guard__fancam__edit01"

pytestmark = pytest.mark.skipif(
    os.environ.get(RUN_ENV) != "1",
    reason=(
        f"可选集成测试：需显式设置 {RUN_ENV}=1"
        "（默认不跑 —— 需要**真实源视频** + **MediaPipe 权重**；本仓两者皆无）"
    ),
)


def _thresholds_file(target: Path) -> Path:
    """把**唯一那份**阈值导成 JSON 文件（**不抄一份**）。

    ⚠️ **阈值住在 `scripts/gate-thresholds.mjs`**（门禁脚本自己也是读它）
      → 这里**读同一个模块** → 不会漂移。

    :param target: 目标文件
    :returns: 目标文件
    """
    script = (
        "import('./scripts/gate-thresholds.mjs')"
        ".then((m) => console.log(JSON.stringify(m.VISUAL_THRESHOLDS)))"
    )
    # ⚠️ **走共用入口**（入口级守卫：node 调用点**必须**走 `probes/probe_args.py`）。
    completed = run_probe_result(["-e", script])
    if completed.exit_code != 0:
        pytest.skip(f"读不出门禁阈值（node 跑不起来）：{completed.stderr.strip()}")
    payload = completed.stdout.strip().splitlines()
    if not payload:
        pytest.skip("读不出门禁阈值（脚本没有输出）")
    target.write_text(payload[-1] if payload else "", encoding="utf-8")
    return target


def _beat_grid() -> BeatGrid:
    """最小的节拍网格（**只为把 `beats` 块填齐**）。

    :returns: 节拍网格
    """
    return BeatGrid(
        bpm=120.0,
        offset=0.0,
        beats=(0.0, 0.5),
        downbeats=(0.0,),
        eight_counts=(),
        cues=(),
    )


def test_the_real_source_video_overlay_needs_no_horizontal_flip(tmp_path: Path) -> None:
    """**真片叠加**：渲染帧与源视频里那个人的左右布局**不许反**。

    ⚠️ **判据分型**：**拒绝型**（水平翻转后与源更吻合 = 判红）。
    """
    video_env = os.environ.get(VIDEO_ENV, "")
    if video_env.strip() == "":
        pytest.skip(f"未提供真实源视频（环境变量 {VIDEO_ENV}）→ 真实素材层跑不了")
    video_path = Path(video_env)
    if not video_path.is_file():
        pytest.skip(f"真实源视频不存在：{video_path}")

    model_path = pose.resolve_model_path(pose.DEFAULT_MODEL_NAME)
    if model_path is None:
        pytest.skip(f"MediaPipe 权重不可得（{pose.DEFAULT_MODEL_NAME}）→ 真实素材层跑不了")

    if shutil.which("node") is None:
        pytest.skip("本机没有 node → 共享渲染器跑不了 → 真实素材层跑不了")

    # ── 真推理 ──────────────────────────────────────────────────────────
    track = pose.extract_pose(video_path, source_fps=30.0, allow_download=False)
    detected = [
        record.joints for record in track.frames if record.detected and record.joints is not None
    ]
    if len(detected) < 3:
        pytest.skip(f"真实源视频里检出人体的帧太少（{len(detected)} 帧）→ 真实素材层跑不了")

    # ── 世界化（归一化 + 接地 + 走位锚点）────────────────────────────────
    transformed = transform_frames(detected, [(0.0, 0.0, 0.0)] * len(detected))

    # ── 组包（`pipeline/assemble` 的真实产物）────────────────────────────
    frames: list[FullFrame] = []
    facings: list[float] = []
    for index, world in enumerate(transformed.world_frames):
        local = detected[index]
        facing = geometric_facing(local)
        if facing is None:
            pytest.skip(f"第 {index} 帧的朝向解算不出来 → 真实素材层跑不了")
        facings.append(facing)
        frames.append(
            FullFrame(
                joints=tuple(world),
                confidences=tuple(
                    reading.confidence if reading.confidence is not None else 0.0
                    for reading in local.joints
                ),
                facing=facing,
            )
        )

    workspace = Workspace(root=tmp_path / "workspace")
    spec = PackageSpec(
        material_id=MATERIAL_ID,
        song={"version_type": "fancam"},
        source={
            "kind": "editorial",
            # ⚠️ **占位**：真实源是**本机文件**（不入库、不进包）→ 这里只登记一个
            # **可登记的**出处（§5 规则 4 要求「来源可查」）。
            "url": "https://example.com/mirror-guard/real-source",
            "license": "owned",
        },
        beats_grid=_beat_grid(),
        fps=track.fps,
        frame_count=len(frames),
        members=(
            MemberSpec(
                member_id="solo",
                kind="full",
                start_index=0,
                roots=tuple(
                    RootSample(x=0.0, z=0.0, facing=facings[index]) for index in range(len(frames))
                ),
                frames=tuple(frames),
                name="真实素材层夹具",
                role="lead",
            ),
        ),
    )
    try:
        assembled = assemble_package(spec, workspace=workspace)
    except AssembleError as exc:
        pytest.skip(f"组包的前置不成立（{exc}）→ 真实素材层跑不了")

    # ── 源侧的「水平布局」：**局部** x（= 源视频画面里的左右）──────────────
    spreads: list[float] = []
    for local in detected:
        xs = [reading.position[0] for reading in local.joints if reading.position is not None]
        spreads.append(max(xs) - min(xs) if xs else 0.0)
    guard_frame = max(range(len(spreads)), key=lambda index: spreads[index])
    if spreads[guard_frame] <= 0.0:
        pytest.skip("源视频里那个人的左右布局是**对称**的 → 判据没有牙 → 真实素材层跑不了")

    guard_local = detected[guard_frame]
    guard_xs = [reading.position for reading in guard_local.joints if reading.position is not None]
    profile = {
        "material_id": MATERIAL_ID,
        "guard_frame": guard_frame,
        "frames": [
            {
                "frame": guard_frame,
                "samples": horizontal_profile([tuple(point) for point in guard_xs]),
            }
        ],
    }
    profile_path = tmp_path / "source-profile.json"
    profile_path.write_text(
        json.dumps(profile, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    # ── 共享渲染器出画 + 叠加比对 ─────────────────────────────────────────
    thresholds = _thresholds_file(tmp_path / "thresholds.json")
    completed = run_probe_result(
        [
            "tool-web/scripts/visual/main.ts",
            "mirror-guard-real",
            f"--thresholds-file={thresholds}",
            f"--fixtures-dir={assembled.material_dir.parent}",
            f"--fixture={MATERIAL_ID}",
            f"--profile={profile_path}",
            f"--guard-frame={guard_frame}",
        ]
    )
    print(completed.stdout)
    print(completed.stderr)
    assert completed.exit_code == 0, (
        "**镜像守门 ②（真实素材层）判红** —— 渲染帧与源视频的左右布局对不上"
        "（见上方数字）。⚠️ 先排除**素材前提**：源视频里的人若**没有正对镜头**"
        "（渲染出来的是背面），左右天然对不上 → 这时要换素材，不是改判据。"
    )
