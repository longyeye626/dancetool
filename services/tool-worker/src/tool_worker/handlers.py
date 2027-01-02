"""**阶段处理器**（真管线那套）—— 每个阶段**做什么**都在这里。

⚠️ **这一层只做「产物」**：把上一阶段的产物读进来 → 跑管线 → 把产物写出去
→ **状态回写是 worker 循环的活**（`runner.py`）→ 两者**不混**。

⚠️ **红线守卫全部在管线里**（`pipeline.ingest` / `pipeline.store`）：
本模块**不另写一套**（例如「原片用完即删」「凭证不进 `jobs/`」都由管线守）。

**产物落点**（方案 §5.3）：

| 阶段 | 产物 |
|---|---|
| 导入 | `jobs/<job_id>/proxy.mp4` + `jobs/<job_id>/ingest.json` |
| 音频 + 节拍 | `jobs/<job_id>/audio.wav` + `jobs/<job_id>/beats.json` |
| 姿态 | `jobs/<job_id>/pose.json` |
| 候选 | `jobs/<job_id>/candidates.json` |
| **导出**（**T27**） | `staging/<material_id>/`（双版本 mp4 + `formation.png` + `cover.jpg`） |

⚠️ **中间产物只在 `jobs/`**（**不进包**、**不进 CDN** · R7）。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

import av
from pipeline.assemble import (
    FullFrame,
    MemberSpec,
    PackageSpec,
    assemble_package,
    assert_material_artifacts,
    rollback_assembly_report,
)
from pipeline.audio import extract_audio
from pipeline.beats import build_beat_grid, read_beat_job, write_beat_job
from pipeline.candidates import build_candidates
from pipeline.confidence import run_self_consistency_checks
from pipeline.export import (
    EXPORT_ARTIFACTS,
    delete_export_artifacts,
    export_artifact_paths,
    export_staging_dir,
    find_stale_export_artifacts,
    touch_export_run_stamp,
)
from pipeline.facing import resolve_facing
from pipeline.formation import (
    PIXEL_PROXY_SOURCE,
    RootSample,
    build_root_track,
    root_from_hips,
)
from pipeline.ingest import SourceSpec, download_file, ingest
from pipeline.joints import JOINT_NAMES, JointFrame, JointReading, hold_missing_frames
from pipeline.pose import extract_pose, write_pose_job
from pipeline.stage_rotation import apply_stage_rotation
from pipeline.store import Workspace, atomic_write_bytes
from pipeline.transform import compute_hip_height, compute_scale, to_world
from tool_api import db, repository
from tool_api.stages import CONTENT_KINDS, assert_material_status_transition

from .contracts import (
    JobContext,
    StageConflictError,
    StageHandler,
    StageInputMissingError,
)
from .export_runner import run_export

__all__ = [
    "DEFAULT_MEMBER_ID",
    "artifact_base_dir",
    "build_default_handlers",
    "handle_assemble",
    "handle_beats",
    "handle_candidates",
    "handle_export",
    "handle_ingest",
    "handle_pose",
    "load_joint_frames",
    "probe_source_fps",
]

#: **单人素材**的成员 id（v1 的走位只有单人像素代理一条路 · 方案 §5.5.4）。
DEFAULT_MEMBER_ID: str = "center"

#: **代理视频**的文件名（`pipeline.ingest` 的转码产物 · 方案 §5.3）。
PROXY_FILENAME: str = "proxy.mp4"

#: **导入元数据**的文件名。
INGEST_FILENAME: str = "ingest.json"

#: **音频**的文件名（`pipeline.audio` 的产物）。
AUDIO_FILENAME: str = "audio.wav"

#: **节拍网格**的文件名。
BEATS_FILENAME: str = "beats.json"

#: **姿态记录**的文件名。
POSE_FILENAME: str = "pose.json"

#: **候选标注**的文件名。
CANDIDATES_FILENAME: str = "candidates.json"

#: **URL 源**时 worker 自己下的那一份（抽完音频就删 · 不留第二份原片）。
DOWNLOAD_FILENAME: str = "source_download.mp4"

#: **每一格产出哪些文件**（处理器键 → 产物清单）。
#:
#: ⚠️ **为什么要有这一份**（计划 §5.2 · **T20-B1**）：断点续跑的判据是
#: 「`jobs.stage` **加上** `job_files` 登记的产物是否齐全；缺一即从那一格重跑」
#: → 「那一格产出什么」必须**有一份能查的清单** → 这里就是那一份（**代码里的真相源**）。
_STAGE_ARTIFACTS: Final[dict[str, tuple[tuple[str, str], ...]]] = {
    "ingest": (
        ("proxy", PROXY_FILENAME),
        ("ingest", INGEST_FILENAME),
        ("audio", AUDIO_FILENAME),
    ),
    "beats": (("beats", BEATS_FILENAME),),
    "pose": (("pose", POSE_FILENAME),),
    "candidates": (("candidates", CANDIDATES_FILENAME),),
    # ⚠️ **导出那一格**（**T27** · 实施计划 §11）：产物落 **`staging/<material_id>/`**
    #   （**不是** `jobs/`、**不是** `materials/`）→ 那一格的产物目录由
    #   `handlers.artifact_base_dir` **唯一**判定（不许各算各的）。
    "export": EXPORT_ARTIFACTS,
}

#: **产物类别 → 产出它的那一格**（断点续跑判据的**反查表**）。
ARTIFACT_HANDLERS: Final[dict[str, str]] = {
    kind: handler for handler, items in _STAGE_ARTIFACTS.items() for kind, _filename in items
}


def stage_artifacts(handler: str, base: Path) -> tuple[tuple[str, Path], ...]:
    """**某一格产出哪些文件**（**产物清单** · 断点续跑判据用）。

    ⚠️ **`base` = 这一格的产物目录**（**由调用方按 `artifact_base_dir` 给**）
    → 绝大多数格子落 `jobs/<job_id>/`；**导出那一格**落 `staging/<material_id>/`
    → **不许**在这里假定目录（假定 = 两处各说各话）。

    :param handler: 处理器键（`ingest` / `beats` / `pose` / `candidates` / `export`）
    :param base: 这一格的产物目录
    :returns: （产物类别 · 路径）元组
    """
    return tuple((kind, base / filename) for kind, filename in _STAGE_ARTIFACTS.get(handler, ()))


def artifact_base_dir(
    *,
    handler: str,
    workspace: Workspace,
    material_id: str | None,
    job_dir: Path,
) -> Path:
    """**这一格的产物目录**（**唯一**判定点）。

    ⚠️ **导出那一格**落 `staging/<material_id>/`（计划 §5.3 + §11.5）→ **不碰** `materials/`
    → **不许**把它当作业目录处理（`jobs/` 用完即删 → 登记的路径会指向已删的文件）。

    :param handler: 处理器键
    :param workspace: 工作区
    :param material_id: 关联的素材 id（可空）
    :param job_dir: 作业目录
    :returns: 产物目录
    """
    if handler == "export":
        if material_id is None or material_id == "":
            return job_dir
        return export_staging_dir(workspace, material_id)
    return job_dir


def build_default_handlers() -> dict[str, StageHandler]:
    """**默认的处理器映射**（阶段计划里的键 → 处理器）。

    :returns: 处理器映射
    """
    return {
        "ingest": handle_ingest,
        "beats": handle_beats,
        "pose": handle_pose,
        "candidates": handle_candidates,
        "assemble": handle_assemble,
        "export": handle_export,
    }


def probe_source_fps(target: Path | str) -> float:
    """**探测源帧率**（PyAV · 不依赖外部二进制）。

    ⚠️ **为什么需要它**：`pipeline.ingest.ingest()` 要的是**源**帧率
    → 包内帧率由 `resolve_target_fps` 按 §5.5.0 映射 → **调用方必须先知道源帧率**。

    ⚠️ **为什么用 PyAV 而不是 ffprobe**：PyAV **本来就是管线的依赖**
    （`services/pipeline` 的 `av`）→ **不新增依赖**（`uv.lock` 不动）
    → 也不依赖「本机装了 ffprobe」（**很多机器只装了 ffmpeg**）。

    ⚠️ **本地文件与 URL 都行**：PyAV 走的是 ffmpeg 的协议层 → 对 URL 只读头
    → 「① 导入」按用户给的地址取源片这条**例外**仍然成立（阶段 ② 其余步骤零网络）。

    :param target: 源片路径或 URL
    :returns: 源帧率（fps · 浮点）
    :raises StageInputMissingError: 探测失败 / 帧率非法时
    """
    try:
        with av.open(str(target)) as container:
            streams = container.streams.video
            if not streams:
                raise StageInputMissingError(f"源片里没有视频轨：{target}")
            stream = streams[0]
            rate = stream.average_rate or stream.base_rate or stream.guessed_rate
    except StageInputMissingError:
        raise
    except (OSError, ValueError, av.error.FFmpegError) as exc:
        raise StageInputMissingError(f"探测源帧率失败（{target}）：{exc}") from exc
    if rate is None:
        raise StageInputMissingError(f"源帧率读不出来：{target}")
    value = float(rate)
    if value <= 0:
        raise StageInputMissingError(f"源帧率非法：{value!r}")
    return value


def handle_ingest(context: JobContext) -> None:
    """**导入**（方案 §5.5 ① ②）：取源片 → **抽音频** → 统一转码 → **原片用完即删**。

    ⚠️ **音频必须在这一格抽**（**管线设计的必然结果**，不是随手放的）：
    · 代理视频是**无声**的（转码 argv 里的 `-an` · 计划 §5.3「统一转码（无声）」）
      → **音频不能从代理视频抽**；
    · 原片在**转码之后立刻被处置**（**用完即删** · `AGENTS.md` §5 规则 6）
      → **原片也不能留到下一格再抽**；
    → **唯一能抽到音频的时刻 = 源片还在手上的时候** → 所以抽音频**排在处置之前**。

    ⚠️ **原片处置由管线守**（`pipeline.store.dispose_original` · 审计 **AM3**）：
    「**先写日志再删**」→ 删除动作**留痕**。

    ⚠️ **机位角**：`stage_rotation` 是**素材级**字段（落在 `materials` 表 · 方案 §5.4）
    → 它由**作业关联的素材行**带来（`context.stage_rotation` · **T21** 落地）
    → 导入时选的那一档**真的被用上**（不再拿 0 顶替）。
    ⚠️ **没有关联素材** → **0**（镜头正对舞台前方）→ **不许猜**。

    :param context: 阶段上下文
    :raises StageInputMissingError: 源片探测不到帧率 / 音频抽不出来时
    """
    source_kind = str(context.job["source_kind"])
    source_value = str(context.job["source"])
    downloaded: Path | None = None
    if source_kind == "local":
        source = SourceSpec.local(source_value)
        audio_source: Path | str = Path(source_value)
    else:
        # ⚠️ **URL 源**：先把源片**下载一份**到作业目录（音频要从**源片**抽）
        # → 音频抽完后**这一份也要删**（原片用完即删 · 不留第二份）。
        downloaded = context.workspace.job_file(context.job_id, DOWNLOAD_FILENAME)
        download_file(source_value, downloaded)
        source = SourceSpec.local(str(downloaded))
        audio_source = downloaded
    try:
        source_fps = probe_source_fps(audio_source)
        extract_audio(
            workspace=context.workspace,
            job_id=context.job_id,
            source_path=Path(str(audio_source)),
        )
        ingest(
            workspace=context.workspace,
            job_id=context.job_id,
            source=source,
            source_fps=source_fps,
            stage_rotation=context.stage_rotation,
            # ⚠️ **素材 id 也记进导入元数据**（**素材级字段** · 方案 §5.4）
            # → 组包那一格可以**核对**「这份作业目录属于哪条素材」
            # → 作业目录被复用 / 串了 → **当场拒**（不把别的素材的数据装进包里）。
            material_id=(
                str(context.job["material_id"]) if context.job.get("material_id") else None
            ),
            # ⚠️ **处置口径不传** → 走 `ingest()` 的默认（`DELETE` = **原片用完即删**，
            # `AGENTS.md` §5 规则 6）→ **显式传 `None` 会把处置记录写成空的**。
        )
    finally:
        if downloaded is not None:
            downloaded.unlink(missing_ok=True)


def handle_beats(context: JobContext) -> None:
    """**节拍**（方案 §5.5 ③）：从**已抽好的音频**出 8 拍网格。

    ⚠️ **音频在导入那一格就抽好了**（见 `handle_ingest` 的说明：代理视频无声、
    原片用完即删 → **只有源片还在手上时**能抽）→ 这一格只**做节拍**。

    :param context: 阶段上下文
    :raises StageInputMissingError: 音频不在时
    """
    audio = context.job_dir / AUDIO_FILENAME
    if not audio.is_file():
        raise StageInputMissingError(f"缺少音频：{audio}（导入阶段没跑过？）")
    grid = build_beat_grid(audio)
    write_beat_job(workspace=context.workspace, job_id=context.job_id, grid=grid)


def handle_pose(context: JobContext) -> None:
    """**姿态**（方案 §5.5 ④）：MediaPipe VIDEO 模式 → 逐帧 19 关节。

    ⚠️ **权重缺失 → 明确失败**（不静默跳过）：`pipeline.pose` 会抛
    `ModelNotFoundError` / `ModelDownloadError` → worker 把它**原样**写进 `error`
    → 用户看得见「为什么没跑」。

    :param context: 阶段上下文
    :raises StageInputMissingError: 代理视频 / 导入元数据不在时
    """
    proxy = context.job_dir / PROXY_FILENAME
    if not proxy.is_file():
        raise StageInputMissingError(f"缺少代理视频：{proxy}（导入阶段没跑过？）")
    metadata = _read_json(context.job_dir / INGEST_FILENAME)
    source_fps = float(metadata["source_fps"])
    track = extract_pose(
        proxy,
        source_fps=source_fps,
        workspace=context.workspace,
    )
    write_pose_job(workspace=context.workspace, job_id=context.job_id, track=track)


def handle_candidates(context: JobContext) -> None:
    """**坐标转换 + 朝向 + 走位 + 舞台对齐 + 候选标注**（方案 §5.5 ⑤ ~ ⑪）。

    ⚠️ **root 的口径**（红线 §3.1）：`root` = 髋部在地面上的**水平投影**
    → 用 `formation.root_from_hips` 从**世界帧**取 → **不回灌**给 `to_world`
    （审计 **AT6** 的回灌禁令）。

    :param context: 阶段上下文
    :raises StageInputMissingError: 姿态 / 音频产物不在时
    """
    frames, fps = load_frames_with_hold(context)
    audio = context.job_dir / AUDIO_FILENAME
    if not audio.is_file():
        raise StageInputMissingError(f"缺少音频：{audio}（节拍阶段没跑过？）")
    grid = build_beat_grid(audio)
    metadata = _read_json(context.job_dir / INGEST_FILENAME)
    stage_rotation = float(metadata.get("stage_rotation") or 0.0)

    scale_result = compute_scale(frames)
    hip_result = compute_hip_height(frames, scale=scale_result.scale)
    world_frames = tuple(
        to_world(frame, root=(0.0, 0.0, 0.0), hip_height=hip, scale=scale_result.scale)
        for frame, hip in zip(frames, hip_result.heights, strict=True)
    )
    facing_track = resolve_facing(frames, member_id=DEFAULT_MEMBER_ID, fps=fps)
    facings = tuple(facing_track.facings)
    roots = tuple(root_from_hips(world_frame) for world_frame in world_frames)
    root_xy = [(root[0], root[2]) for root in roots]

    apply_stage_rotation(
        world_frames=world_frames,
        roots=roots,
        facings=facings,
        radians=stage_rotation,
    )
    build_root_track(
        member_id=DEFAULT_MEMBER_ID,
        roots=root_xy,
        facings=facings,
        source=PIXEL_PROXY_SOURCE,
    )
    report = run_self_consistency_checks(
        frames,
        hip_result.heights,
        fps=fps,
        height=scale_result.height,
    )
    candidates = build_candidates(
        beat_grid=grid,
        facings=facings,
        roots=root_xy,
        confidence_report=report,
        frames=frames,
        fps=fps,
    )
    path = context.job_dir / CANDIDATES_FILENAME
    path.write_text(
        json.dumps(candidates.to_job_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def handle_assemble(context: JobContext) -> None:
    """**组包**（方案 §5.5 ⑫ · **T21-B1**）：把管线产物**组装成素材包**并落盘。

    ⚠️ **产物落点** = `workspace/materials/<material_id>/`（**不进 `jobs/`**）
    → 与 **T22 / T23** 的读写端点**完全一致**（`GET /api/materials/{id}/package`、
    `PUT .../motion/...` 都按 `materials/<id>/` 定位）→ **一份包、一处落点**
    （「两份包」= 两处各说各话 = 本项目最贵的那类洞）。
    ⚠️ **视频绝不进 `materials/`**（`AGENTS.md` §5 规则 2 / §6）：作业目录里只留
    **中间产物与代理视频**。

    ⚠️ **spec 的来源 = 作业目录里的中间产物**（**不编数据、不用默认值糊**）：
    `pose.json`（姿态）· `beats.json`（节拍）· `materials` 行（来源与机位）
    → 转换 / 朝向 / 走位 / 舞台对齐**用管线里已有的那几件**
    （与 `handle_candidates` **同一套**）→ **同一个输入 → 同一个包**。

    ⚠️ **写入侧保证**（审计 **BM1 / BM7 / BM8**）：产物落盘**必须经由**
    `pipeline.assemble.assert_material_artifacts`（包过 schema 校验 + 包内 `id` 对得上
    + 它声明的 `derived.*` 都真的在位）→ **不许**在接线处另写一份校验。

    ⚠️ **状态位**（审计 **BM1**）：组包**成功** → `materials.status` 由 `draft` → `reviewed`
    （走**既有状态机** `MATERIAL_STATUS_TRANSITIONS`；跳级 / 回退 / 复活**一律被拒**）；
    组包**失败** → 状态位**不变**（**不许**先改状态再组装）。

    :param context: 阶段上下文
    :raises StageInputMissingError: 作业没关联素材 / 素材不在 / 中间产物不在时
    :raises AssembleError: 组包不满足硬约束时
    """
    material_id = context.job.get("material_id")
    if not isinstance(material_id, str) or material_id == "":
        raise StageInputMissingError("这条作业没有关联素材 → 无从组包（素材 id 由作业行带）")
    with db.session(context.db_path) as conn:
        material = repository.get_material(conn, material_id)
    if material is None:
        raise StageInputMissingError(f"素材不存在：{material_id}")

    frames, fps = load_frames_with_hold(context)
    grid = read_beat_job(workspace=context.workspace, job_id=context.job_id)
    metadata = _read_json(context.job_dir / INGEST_FILENAME)
    # ⚠️ **核对作业目录属于哪条素材**（导入元数据里记着素材 id · 方案 §5.4）
    # → 作业目录被复用 / 串了 → **当场拒**（不把别的素材的数据装进包里）。
    ingest_material_id = metadata.get("material_id")
    if isinstance(ingest_material_id, str) and ingest_material_id != material_id:
        raise StageInputMissingError(
            f"作业目录属于素材 {ingest_material_id}，但这条作业关联的是 {material_id}"
            "（作业目录串了 → 当场拒，不组装）"
        )
    stage_rotation = context.stage_rotation

    scale_result = compute_scale(frames)
    hip_result = compute_hip_height(frames, scale=scale_result.scale)
    world_frames = tuple(
        to_world(frame, root=(0.0, 0.0, 0.0), hip_height=hip, scale=scale_result.scale)
        for frame, hip in zip(frames, hip_result.heights, strict=True)
    )
    facing_track = resolve_facing(frames, member_id=DEFAULT_MEMBER_ID, fps=fps)
    facings = tuple(facing_track.facings)
    roots = tuple(root_from_hips(world_frame) for world_frame in world_frames)
    # ⚠️ **舞台对齐取返回值**（`apply_stage_rotation` 返回**新的**一段）：
    # 关节 + root + facing **整帧**一起旋（红线 §3.1）。
    aligned = apply_stage_rotation(
        world_frames=world_frames,
        roots=roots,
        facings=facings,
        radians=stage_rotation,
    )

    member = MemberSpec(
        member_id=DEFAULT_MEMBER_ID,
        kind="full",
        start_index=0,
        roots=tuple(
            RootSample(x=root[0], z=root[2], facing=facing)
            for root, facing in zip(aligned.roots, aligned.facings, strict=True)
        ),
        frames=tuple(
            FullFrame(
                joints=world_frame,
                confidences=tuple(reading.confidence for reading in frame.joints),
                facing=facing,
            )
            for world_frame, frame, facing in zip(
                aligned.world_frames, frames, aligned.facings, strict=True
            )
        ),
    )

    spec = PackageSpec(
        material_id=material_id,
        song=_song_block(material),
        source=_source_block(material),
        beats_grid=grid,
        fps=fps,
        frame_count=len(frames),
        members=(member,),
        stage_rotation=stage_rotation,
        # ⚠️ **朝向登记**（绝对秒 · **全局帧基准** · 消歧那一格的结论）
        facing_overrides=tuple(facing_track.to_overrides()),
    )
    # ⚠️ **先校验状态位可迁移 → 再落盘**（审计 **BV4** · **P3**）。
    # → 旧写法「先落盘、后推进状态位」→ 状态位不可迁移时**包已经写好了**
    # → **包被改写、状态未动、作业报失败**（三者各说各话）。
    # → 现在**不可迁移 → 明确失败、且一个字节都不写**。
    #
    # ⚠️ **这条校验只负责「给一句好懂的报错」**（审计 **BW4** · **P3**）：
    #   **权威守卫是下面的条件更新（CAS）** → 「读完再写」中间隔着整段落盘 = **TOCTOU**。
    with db.session(context.db_path) as conn:
        current_before = repository.get_material(conn, material_id)
    if current_before is None:
        raise StageInputMissingError(f"素材不存在：{material_id}")
    current_status = str(current_before["status"])
    if current_status != "reviewed":
        assert_material_status_transition(current_status, "reviewed")

    result = assemble_package(spec, workspace=context.workspace)
    # ⚠️ **写入侧保证**（审计 BM1 / BM7 / BM8）：**经由**它落盘 → 不另写一份校验。
    assert_material_artifacts(context.workspace, material_id)

    # ⚠️ **候选复制到素材目录**（实施计划 **T26** · 阶段 ⑦）：
    #   `jobs/<job_id>/candidates.json` **用完即删** → 不复制的话素材审完后候选就没了
    #   → 抽屉**恒空**（那正是本棒要消灭的那个洞）。
    #   · **不进包**（`package.json` 里没有这个键 · schema 是 `additionalProperties: false`）
    #     → **契约零变化**（`schema_version` 仍为 1）；
    #   · **不进 CDN 上传清单**（发布清单是固定的那几项 · 它不在其中）；
    #   · **不含任何媒体**（R7）。
    # ⚠️ **进回滚账本**：CAS 失败时**一并回滚** → 目录回到失败前的状态
    #   （否则会留下一个「组包失败却多了候选文件」的目录 → 回滚报告**如实**报出来）。
    touched = result.touched
    candidates_source = context.job_dir / CANDIDATES_FILENAME
    if candidates_source.is_file():
        candidates_target = result.material_dir / CANDIDATES_FILENAME
        previous_candidates = (
            candidates_target.read_bytes() if candidates_target.is_file() else None
        )
        atomic_write_bytes(
            candidates_target,
            candidates_source.read_bytes(),
            tmp_dir=context.workspace.tmp_root,
        )
        touched = (*touched, (candidates_target, previous_candidates))

    # ⚠️ **告警如实留痕**（缺失关节 / 缺失朝向 → 二进制里写 0.0）→ 写进作业日志。
    with db.session(context.db_path) as conn:
        for warning in result.warnings:
            repository.write_job_log(
                conn,
                job_id=context.job_id,
                stage=context.stage,
                level="warn",
                message=warning,
                now=context.now,
            )

    # ⚠️ **状态推进 = 条件更新（CAS）**（审计 **BW4** · **P3**）：
    # → 旧写法「落盘后**另读一次**状态再写」= **TOCTOU** → 并发窗口内状态被别人改掉
    #   → **BV4 的原病灶仍可复现**（包已写 · 状态未动 · 作业报失败）。
    # → 现在写成**一条带条件的 UPDATE**（`WHERE id = ? AND status = <期望值>`）
    # → **受影响行数为 0** = 状态**已被别人改过** → **明确失败**
    #   + **回滚本次写过的文件**（**复用组包那套回滚机制** → 不留新旧混合的目录）。
    with db.session(context.db_path) as conn:
        advanced = repository.compare_and_set_material_status(
            conn,
            material_id,
            expected_status=current_status,
            new_status="reviewed",
            now=context.now,
        )
    if not advanced:
        # ⚠️ **失败正文要写明目录现状**（审计 **BX3 · P2**）：
        #   「已回滚」这句话必须**是真的** → 回滚之后**逐文件核对**目录
        #   → 有残留 / 有丢失 / 恢复失败 → **如实写出来**（不许让「已回滚」变成假话）。
        report = rollback_assembly_report(
            touched,
            tmp_dir=context.workspace.tmp_root,
            material_dir=result.material_dir,
            expected_files=result.pre_existing_files,
            # ⚠️ **内容基线**（审计 **BY3 · P3**）：只比文件集合的话，
            #   「失败前就存在、但被覆盖成新内容」的文件**既不残留也不丢失**
            #   → 报告会自认「干净」→ 下面那句「已逐文件核对」**就是假的**。
            expected_digests=result.pre_existing_digests,
        )
        note = (
            "组包写完，但素材状态位已被别人改过"
            f"（期望 {current_status!r}）→ 已回滚本次写过的文件"
            "（目录回到失败前的状态：新旧混合的不一致目录不会留下 · 审计 BW4 / BX3）"
        )
        if report.problems:
            note += f"；⚠️ 回滚不完整 → {list(report.problems)}（需要人工核对）"
        if report.content_mismatch:
            note += (
                "；⚠️ 目录里有文件的内容与失败前不一致（文件在、但内容变了）"
                f"→ {list(report.content_mismatch)}（需要人工核对）"
            )
        if report.leftover:
            # ⚠️ **内容不一致的那几个单独报**（上一条已点名）→ 这里只列**纯残留**。
            pure_leftover = [
                item for item in report.leftover if item not in report.content_mismatch
            ]
            if pure_leftover:
                note += (
                    "；⚠️ 目录里有残留（本次没写过、但失败前不存在）"
                    f"→ {pure_leftover}（需要人工核对）"
                )
        if report.missing:
            note += (
                "；⚠️ 目录里少了文件（失败前存在、回滚后不见了）"
                f"→ {list(report.missing)}（需要人工核对）"
            )
        if report.is_clean:
            note += "；目录现状已逐文件核对 = 失败前的状态（无残留 · 无丢失 · 内容逐字节一致）"
        raise StageConflictError(note)


def _song_block(material: Mapping[str, Any]) -> dict[str, Any]:
    """素材包 `song` 块（**从素材行取** · 只有 `version_type` 必填）。

    :param material: 素材行
    :returns: `song` 块
    """
    block: dict[str, Any] = {
        "title": str(material["song"]),
        "version_type": str(material["version_type"]),
    }
    artist = material.get("artist")
    if isinstance(artist, str) and artist != "":
        block["artist"] = artist
    return block


def _source_block(material: Mapping[str, Any]) -> dict[str, Any]:
    """素材包 `source` 块（**权属记录** · `AGENTS.md` §5 规则 4）。

    ⚠️ **`source.kind`（editorial / ugc）是【登记真值】**（审计 **BV1** · **P2**）
    → 取 `materials.content_kind`（**由人登记**）→ **原样使用**
    → **缺真值 → 明确报错**（**不许推导** · **不许默认值** · **不许静默写 `editorial`**）
    → 旧写法按 `version_type` 推导（`fancam` → `ugc`，其余 → `editorial`）
    = **编造的权属记录**（`AGENTS.md` §5 规则 4「每条素材必须记录来源」）。

    ⚠️ **`reviewed_at` / `captured_at` 是日期**（schema 的 pattern 是 `YYYY-MM-DD`）
    → 素材行里存的是**时间戳** → 取**日期部分**（不合形状 → schema 校验当场拒）。

    :param material: 素材行
    :returns: `source` 块
    :raises StageInputMissingError: 素材**没有登记**内容类型时（**不许推导**）
    """
    content_kind = material.get("content_kind")
    if not isinstance(content_kind, str) or content_kind == "":
        raise StageInputMissingError(
            "素材没有登记内容类型（`source.kind`）→ 无从组包"
            "（审计 BV1：`source.kind` 是登记真值（`AGENTS.md` §5 规则 4）"
            "→ 不许按 `version_type` 推导、不许写默认值）"
        )
    if content_kind not in CONTENT_KINDS:
        raise StageInputMissingError(
            f"素材登记的内容类型不合法：{content_kind!r}（取值机 = {CONTENT_KINDS}）"
            "（审计 BV1：内容类型必须落在取值机里 → 不许推导、不许写默认值）"
        )
    block: dict[str, Any] = {
        "kind": content_kind,
        "url": str(material["source_url"]),
        "license": str(material["license"]),
        "reviewer": str(material["reviewer"]),
        "reviewed_at": _date_part(material.get("reviewed_at")),
        "captured_at": _date_part(material.get("source_captured_at")),
    }
    evidence = material.get("license_evidence")
    if isinstance(evidence, str) and evidence != "":
        block["license_evidence"] = evidence
    return block


def _date_part(value: Any) -> str | None:
    """取一个时间戳的**日期部分**（`YYYY-MM-DD`）。

    ⚠️ **不合形状就原样交出去** → 由 **schema 校验**当场拒（**不许**这里悄悄改写）。

    :param value: 时间戳（字符串）或 `None`
    :returns: 日期部分（`None` = 没有值）
    """
    if not isinstance(value, str) or value == "":
        return None
    if len(value) >= 10 and value[4] == "-" and value[7] == "-":
        return value[:10]
    return value


def handle_export(context: JobContext) -> None:
    """**导出**（实施计划 **§11** · 阶段 ⑧ · **T27**）。

    ⚠️ **产物落点 = `workspace/staging/<material_id>/`**（计划 §5.3 + §11.5）
    → **不碰** `materials/<id>/`（那是**发布后**的形态）→ 发布属 **T28**（本棒**不碰**）。

    ⚠️ **画面必须走共享渲染器**（`AGENTS.md` §7.2 · R10）
    → 本处理器**只**起**导出驱动**（Node + Playwright + `@material/player`）→ **不另写**离屏渲染。

    ⚠️ **状态位**（既有状态机）：`reviewed → exported`
    → 跳级 / 回退**一律被拒**（`assert_material_status_transition`）；
    → 推进走**条件更新（CAS）**（`repository.compare_and_set_material_status_to_exported`
    → **一条带 `AND status` 的 UPDATE** → **受影响行数为 0** = 状态**已被别人改过**
    → **明确失败** · **不许覆盖别人的决定**（审计 **CC3 · P3** · TOCTOU 窗口）。

    ⚠️ **产物新鲜度**（审计 **CC1 · P1**）：「四件产物齐全」这条判据**抓不到重导出**
    → 旧产物**照样在** → 状态位被推进到 `exported` 而内容根本没重导（**不报错**）
    → 判据改成「产物**是不是本次导出的**」（导出前的戳 vs 产物的 mtime）。

    ⚠️ **失败不许静默**：驱动跑不起来 / 产物不齐 / 产物不是本次导出的
    → **明确失败**（作业 `failed` + 留痕）→ 绝不把「没导出」标成「导出完成」。

    :param context: 阶段上下文
    :raises StageInputMissingError: 作业没关联素材 / 素材不在 / 包不在位 / 产物不齐时
    :raises StageConflictError: 状态位被别人改过时
    """
    material_id = context.job.get("material_id")
    if not isinstance(material_id, str) or material_id == "":
        raise StageInputMissingError("这条作业没有关联素材 → 无从导出（素材 id 由作业行带）")
    with db.session(context.db_path) as conn:
        material = repository.get_material(conn, material_id)
    if material is None:
        raise StageInputMissingError(f"素材不存在：{material_id}")
    current_status = str(material["status"])
    # ⚠️ **状态位先判**（既有状态机）：`draft → exported` 是**跳级** → **当场拒**。
    #   `exported → exported` = **幂等重导出** → 合法（状态位不变）。
    assert_material_status_transition(current_status, "exported")

    material_dir = context.workspace.materials_root / material_id
    if not (material_dir / "package.json").is_file():
        raise StageInputMissingError(f"素材包里没有 package.json：{material_dir}")

    # ⚠️ **导出前先删上一轮的四件产物**（审计 **CF1 · P3**）：
    #   新鲜度判据原来靠「产物的 mtime **早于**『导出开始』的戳」
    #   → **漏过窗口 = 一个 mtime 粒度**（本机实测 ≈ **1 ms**）
    #   → 旧产物与戳**落在同一粒度**时**判成新鲜** → **旧产物冒充新产物**
    #   （素材状态位说谎 · **不报错**）。
    #   → 现在**先删** → 导出后「**在不在**」=「**是不是本轮的**」（**不看时间**）。
    #   ⚠️ **删不掉就当场失败**（不许「删失败但继续导出」→ 旧产物原地不动 → 又被骗过）。
    try:
        delete_export_artifacts(context.workspace, material_id)
    except OSError as error:
        raise StageInputMissingError(
            f"删不掉上一轮的导出产物 → 明确失败（不跑导出 · 审计 CF1）：{error}"
        ) from error
    # ⚠️ **产物新鲜度**（审计 **CC1 · P1** · **CF1 · P3** 之后是「第二道」）：
    #   导出前先落一个「本次导出开始」的戳（**文件系统时间戳** · 落在 `.tmp/` · **不进产物目录**）
    #   → 导出后逐件核对「**是不是本次导出的**」
    #   → 「旧产物冒充新产物」（状态位说谎 · **不报错**）这条路**被堵死**。
    stamp = touch_export_run_stamp(context.workspace, context.job_id)
    reference_mtime_ns = stamp.stat().st_mtime_ns
    try:
        # ⚠️ **跑导出**（驱动 → 共享渲染器 → ffmpeg · 产物落 staging）。
        run_export(workspace=context.workspace, material_id=material_id)
        stale = find_stale_export_artifacts(
            context.workspace,
            material_id,
            reference_mtime_ns=reference_mtime_ns,
        )
    finally:
        # ⚠️ **戳用完即删**（不许留在工作区里当残骸）。
        stamp.unlink(missing_ok=True)

    # ⚠️ **产物齐全吗**（**四件**：双版本视频 + 队形图 + 封面）
    # → 缺一即**明确失败**（不谎报完成 · 也不让「产物缺失」静默溜过去）。
    missing = [
        kind
        for kind, path in export_artifact_paths(context.workspace, material_id)
        if not path.is_file()
    ]
    if missing:
        raise StageInputMissingError(f"导出产物不齐（缺 {missing}）→ 明确失败（不谎报完成）")
    if stale:
        raise StageInputMissingError(
            f"导出产物不是本次导出的（{list(stale)}）→ 旧产物冒充新产物"
            " → 明确失败（不谎报完成 · 审计 CC1）"
        )

    if current_status == "exported":
        # ⚠️ **幂等重导出**：状态位**已经是** `exported` → **不许**再迁移（也不回退）。
        return
    # ⚠️ **状态推进 = 条件更新（CAS）**（审计 **CC3 · P3**）：
    #   旧写法「跑完导出再**无条件** UPDATE」= **TOCTOU** → 导出那几分钟里
    #   状态被别人改掉（如 `taken_down`）→ 我们的写**把别人的决定盖回去**（**不报错**）。
    # → 现在写成**一条带条件的 UPDATE**（`WHERE id = ? AND status = <期望值>`）
    #   → **受影响行数为 0** = 状态**已被别人改过** → **明确失败**（不覆盖别人的决定）。
    with db.session(context.db_path) as conn:
        advanced = repository.compare_and_set_material_status_to_exported(
            conn,
            material_id,
            expected_status=current_status,
            now=context.now,
        )
    if not advanced:
        raise StageConflictError(
            "导出跑完了，但素材状态位已被别人改过"
            f"（期望 {current_status!r}）→ 不许覆盖别人的状态（审计 CC3）"
            "→ 产物留在 staging 里（人工确认后再决定用哪一份）"
        )


def _frame_ranges(frames: Sequence[int]) -> str:
    """把帧号清单压成一行人话（**前 10 个** + 省略号）。

    :param frames: 帧号清单
    :returns: 文本
    """
    shown = "、".join(str(frame) for frame in frames[:10])
    if len(frames) > 10:
        shown += "…"
    return shown


def load_frames_with_hold(context: JobContext) -> tuple[tuple[JointFrame, ...], int]:
    """**读回逐帧关节 + 缺帧沿用**（没检出人的帧沿用相邻有效帧 · 置信度写 0）。

    ⚠️ **两个阶段必须用同一份输入**（候选阶段与组包阶段）→ 沿用逻辑**只在这里**做一次
      （两处各写一遍 → 两边对不上 → 候选标注与包对不上，且**不报错**）。

    ⚠️ **整段都没有有效帧 → 明确失败**（不编数据）：源视频里没有人 / 画面太糊 → 无从组包。

    :param context: 阶段上下文
    :returns: （逐帧关节 · 包内帧率）
    :raises StageInputMissingError: 整段没有检出人时
    """
    frames, fps = load_joint_frames(context.job_dir / POSE_FILENAME)
    if not any(reading.position is not None for frame in frames for reading in frame.joints):
        raise StageInputMissingError(
            "整段视频一帧都没检出人（MediaPipe 全部解不出来）→ 无从组包"
            "（源视频里有人吗？画面是不是太糊 / 人太小 / 只有片头？）"
        )
    frames, held = hold_missing_frames(frames)
    if held:
        with db.session(context.db_path) as conn:
            repository.write_job_log(
                conn,
                job_id=context.job_id,
                stage=context.stage,
                level="warn",
                message=(
                    f"缺帧 {len(held)} 帧（第 {_frame_ranges(held)} 帧）没检出人 → "
                    "沿用相邻有效帧的姿态、置信度写 0（数据自身标记「非新鲜读数」）"
                ),
                now=context.now,
            )
    return frames, fps


def load_joint_frames(pose_path: Path) -> tuple[tuple[JointFrame, ...], int]:
    """**从 `pose.json` 读回逐帧关节**（断点续跑要靠**盘上的产物**，不靠内存）。

    ⚠️ **为什么要有这个读取口**：worker **可能重启**（崩溃恢复）→ 阶段之间的中间状态
    **必须落在盘上** → 否则「从上次继续」只是同一进程内的事。

    :param pose_path: `jobs/<job_id>/pose.json`
    :returns: （逐帧关节 · 包内帧率）
    :raises StageInputMissingError: 文件不在 / 关节顺序不对时
    """
    data = _read_json(pose_path)
    names = tuple(str(name) for name in (data.get("joint_names") or ()))
    if names != tuple(JOINT_NAMES):
        raise StageInputMissingError(f"{pose_path} 的关节顺序与规范 19 名不一致（{len(names)} 项）")
    fps = int(data["fps"])
    frames: list[JointFrame] = []
    for record in data.get("frames") or ():
        entries = {str(entry["name"]): entry for entry in record.get("joints") or ()}
        readings: list[JointReading] = []
        for name in JOINT_NAMES:
            entry = entries.get(name) or {}
            position = entry.get("position")
            readings.append(
                JointReading(
                    position=(
                        None
                        if position is None
                        else (float(position[0]), float(position[1]), float(position[2]))
                    ),
                    confidence=_optional_float(entry.get("confidence")),
                    visibility=_optional_float(entry.get("visibility")),
                    presence=_optional_float(entry.get("presence")),
                )
            )
        frames.append(JointFrame(joints=tuple(readings)))
    return tuple(frames), fps


def _read_json(path: Path) -> dict[str, Any]:
    """读一个 JSON 文件。

    :param path: 文件路径
    :returns: 字典
    :raises StageInputMissingError: 文件不在 / 读不出来时
    """
    if not path.is_file():
        raise StageInputMissingError(f"缺少产物：{path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StageInputMissingError(f"产物读不出来：{path}（{exc}）") from exc
    if not isinstance(data, dict):
        raise StageInputMissingError(f"产物格式不对（要对象）：{path}")
    return data


def _optional_float(value: Any) -> float | None:
    """把一个值转成 `float | None`（**缺失用 None 表达，绝不用 0 冒充**）。

    :param value: 原值
    :returns: 浮点数或 `None`
    """
    if value is None:
        return None
    return float(value)
